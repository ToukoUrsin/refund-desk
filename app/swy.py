"""Every Stripe call goes through the Swytchcode CLI: the web app's environment has no Stripe key (start.sh), policies.json is
checked before each call, and every call lands in Swytchcode's audit log."""
import hashlib, json, os, subprocess, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.environ.get("SWYTCHCODE_BIN", "swytchcode")
SLOTS = threading.BoundedSemaphore(int(os.environ.get("SWY_SLOTS", "3")))  # swytchcode processes alive at once (memory)


STANDIN_CENTS = 10000  # test-mode stand-in for the customer's original payment: one per complaint, so Stripe refuses refunds above it in total


def key_for(kind, ref):
    """One key per payment: a retry of the same refund returns the first one, and a second refund with another amount is refused.
    ref is the inbox complaint id (one customer's payment) or one visitor's ref for everything they paste."""
    return "refund-desk-v2-" + hashlib.sha256(f"{kind}:{ref}".encode()).hexdigest()[:32]


def exec_(canonical_id, body, idempotency_key=None):
    cmd = [BIN, "exec", canonical_id, "--json", "--body", json.dumps(body)]
    if idempotency_key:  # "" means: send no key at all (used only by the retry test)
        cmd += ["--header", f"Idempotency-Key={idempotency_key}"]
    t0 = time.time()
    try:
        with SLOTS:
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=45)
    except subprocess.TimeoutExpired:
        return {"canonical_id": canonical_id, "status": "error", "error": "swytchcode exec timed out after 45 s", "ms": 45000, "idempotency_key": idempotency_key}
    ms = int((time.time() - t0) * 1000)
    out = p.stdout.strip()
    j = None
    both = out + "\n" + p.stderr  # on a non-zero exit the CLI writes its JSON error to stderr
    start = both.find("{")
    if start >= 0:  # the CLI may print log lines after the JSON object
        try:
            j, _ = json.JSONDecoder().raw_decode(both[start:])
        except Exception:
            j = None
    res = {"canonical_id": canonical_id, "exit_code": p.returncode, "ms": ms, "idempotency_key": idempotency_key}
    if j and "error" in j and j.get("category") == "policy_denied":
        res.update(status="blocked_by_policy", error=j.get("error"), hint=j.get("hint"))
    elif j and "data" in j:
        d = j["data"] or {}
        res.update(status="ok" if (j.get("status_code") or 0) < 400 else "provider_error", http=j.get("status_code"),
                   id=d.get("id"), amount=d.get("amount"), object=d.get("object"), livemode=d.get("livemode"),
                   stripe_error=(d.get("error") or {}).get("message"))
    else:
        res.update(status="error", error=(out or p.stderr)[-400:])
    return res


def charge(ref):
    """Test-mode stand-in for the customer's original payment, so there is something real to refund."""
    complaint_id = ref
    return exec_("stripe.payment_intent.create", {
        "amount": STANDIN_CENTS, "currency": "usd", "payment_method": "pm_card_visa", "confirm": True,
        "automatic_payment_methods": {"enabled": True, "allow_redirects": "never"},
        "description": (f"Test-mode stand-in for one visitor's payment ({ref})" if ref.startswith("visitor-") else f"Test-mode stand-in for the payment in complaint {ref}"),
        "metadata": {"app": "refund-desk", "complaint_id": str(complaint_id)}},
        key_for("charge", complaint_id))


def refund(ref, payment_intent, amount_cents, key=None, complaint_id=None):
    return exec_("stripe.refund.create6", {
        "payment_intent": payment_intent, "amount": amount_cents, "reason": "requested_by_customer",
        "metadata": {"app": "refund-desk", "complaint_id": str(complaint_id or ref), "decided_by": "refund-desk agent"}},
        key if key is not None else key_for("refund", ref))
