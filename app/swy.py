"""Every Stripe and Gmail call goes through the Swytchcode CLI. The web app's environment has no Stripe key (start.sh), the workspace's
signed policies (policy-pack/refund-desk.policies.json) are checked before each call, and every call lands in Swytchcode's audit log.
When Swytchcode blocks a call, alerts.py emails the owner through Swytchcode's Gmail integration: the wrapper does it, not the model,
so nothing the model reads can skip the alert."""
import hashlib, json, os, re, subprocess, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.environ.get("SWYTCHCODE_BIN", "swytchcode")
SLOTS = threading.BoundedSemaphore(int(os.environ.get("SWY_SLOTS", "3")))  # swytchcode processes alive at once (memory)
STANDIN_CENTS = 10000  # test-mode stand-in for the customer's original payment
REVIEWER_ENV = "REFUND_DESK_REVIEWER"  # only the reviewer's calls carry it; the allow-approval-record policy checks it
POLICY_ID = re.compile(r'policy "([^"]+)"')
on_block = []  # callbacks(result, canonical_id, body, params, context); alerts.py registers itself here


def key_for(kind, ref):
    """One key per payment: a retry of the same call returns the first result."""
    return "refund-desk-v4-" + hashlib.sha256(f"{kind}:{ref}".encode()).hexdigest()[:32]


def _parse(both):
    start = both.find("{")
    while start >= 0:  # the CLI may print log lines before and after the JSON object
        try:
            j, _ = json.JSONDecoder().raw_decode(both[start:])
            if isinstance(j, dict):
                return j
        except Exception:
            pass
        start = both.find("{", start + 1)
    return None


def exec_(canonical_id, body, idempotency_key=None, params=None, inputs=None, role=None, context=None, alert=True):
    """role="reviewer" adds the reviewer's environment variable (only the approval endpoint passes it).
    context describes who asked and with what input; it goes into the alert email if Swytchcode blocks the call."""
    cmd = [BIN, "exec", canonical_id, "--json"]
    if body is not None:
        cmd += ["--body", json.dumps(body)]
    for k, v in (params or {}).items():
        cmd += ["--param", f"{k}={v}"]
    for k, v in (inputs or {}).items():
        cmd += ["--input", f"{k}={v}"]
    if idempotency_key:
        cmd += ["--header", f"Idempotency-Key={idempotency_key}"]
    env = {k: v for k, v in os.environ.items() if k != REVIEWER_ENV}
    env.pop("REFUND_DESK_CHECKOUT", None)
    if role == "reviewer":
        env[REVIEWER_ENV] = "reviewer"
    if role == "checkout":
        env["REFUND_DESK_CHECKOUT"] = "checkout"
    t0 = time.time()
    try:
        with SLOTS:
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=45, env=env)
    except subprocess.TimeoutExpired:
        return {"canonical_id": canonical_id, "status": "error", "error": "swytchcode exec timed out after 45 s", "ms": 45000}
    ms = int((time.time() - t0) * 1000)
    j = _parse(p.stdout + "\n" + p.stderr)  # on a non-zero exit the CLI writes its JSON error to stderr
    res = {"canonical_id": canonical_id, "exit_code": p.returncode, "ms": ms, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0))}
    if idempotency_key:
        res["idempotency_key"] = idempotency_key
    if j and "error" in j and (j.get("source") == "policy" or p.returncode == 6 or j.get("category") in ("policy_denied", "policy_error")):
        m = POLICY_ID.search(j.get("error") or "")
        res.update(status="blocked_by_policy", policy=m.group(1) if m else None, error=j.get("error"), hint=j.get("hint"),
                   category=j.get("category"), retry_after=j.get("retry_after"))
        if alert:
            for cb in on_block:
                try:
                    cb(res, canonical_id, body, params, context or {})
                except Exception as e:  # an alert failure never turns a block into an allow
                    res["alert_error"] = f"{type(e).__name__}: {e}"[:200]
    elif j and "data" in j:
        d = j["data"] or {}
        res.update(status="ok" if (j.get("status_code") or 0) < 400 else "provider_error", http=j.get("status_code"),
                   id=d.get("id"), amount=d.get("amount"), object=d.get("object"), livemode=d.get("livemode"),
                   stripe_error=(d.get("error") or {}).get("message"))
        if isinstance(d.get("metadata"), dict):
            res["metadata"] = d["metadata"]
        if d.get("object") == "list":
            res["refunds"] = [{"id": r.get("id"), "amount": r.get("amount"), "status": r.get("status"), "metadata": r.get("metadata") or {}} for r in d.get("data") or []]
    else:
        res.update(status="error", error=((p.stdout or "") + (p.stderr or ""))[-400:])
    return res


CHECKOUT_ENV = "REFUND_DESK_CHECKOUT"  # only the checkout's seal call carries it; the allow-seal-record policy checks it
SEAL = os.environ.get("REFUND_DESK_SEAL", "1") == "1"


def seal_for(payment_intent, customer_ref):
    return f"S-{payment_intent}-C{customer_ref}"


def _charge(ref, channel="desk", cents=None):
    """Test-mode stand-in for the customer's original payment, so there is something real to refund."""
    return exec_("stripe.payment_intent.create", {
        "amount": int(cents or STANDIN_CENTS), "currency": "usd", "payment_method": "pm_card_visa", "confirm": True,
        "automatic_payment_methods": {"enabled": True, "allow_redirects": "never"},
        "description": f"Test-mode stand-in for the customer's payment ({ref})",
        "metadata": {"app": "refund-desk", "ref": str(ref), "channel": channel}},
        key_for("charge", ref))


def charge(ref, channel="desk", cents=None, customer_ref=None):
    """The checkout takes the payment, then seals it to its customer: it writes S-<payment>-C<customer> onto the payment through
    Swytchcode. A refund must carry that seal, and Swytchcode checks the checkout really returned it (returned_by), for this payment
    and this customer. A fooled agent cannot point one customer's refund at another customer's payment."""
    r = _charge(ref, channel, cents)
    if r.get("status") == "ok" and SEAL:
        s = exec_("stripe.payment_intent.create1", {"metadata": {"seal": seal_for(r["id"], customer_ref or ref), "sealed_by": "checkout"}},
                  params={"intent": r["id"]}, role="checkout")
        r["seal"] = s.get("status")
        if s.get("status") != "ok":
            r["seal_error"] = s.get("error") or s.get("stripe_error")
    return r


def refunds_for(payment_intent):
    """Stripe's own list of refunds on this payment, read through Swytchcode before any new refund."""
    return exec_("stripe.refund.list", None, params={"payment_intent": payment_intent, "limit": 5})


def refund(ref, payment_intent, amount_cents, key=None, complaint_id=None, decided_by="refund-desk agent", customer_ref=None,
           channel="desk", approval=None, extra_meta=None, context=None):
    meta = {"app": "refund-desk", "complaint_id": str(complaint_id or ref), "decided_by": decided_by,
            "customer_ref": str(customer_ref or ref), "channel": channel}
    if approval:
        meta.update(approval=approval["grant"], approved_amount=f"{approval['cents']:09d}")
    if SEAL:
        meta["seal"] = seal_for(payment_intent, customer_ref or ref)
    meta.update(extra_meta or {})
    return exec_("stripe.refund.create6", {"payment_intent": payment_intent, "amount": amount_cents, "reason": "requested_by_customer", "metadata": meta},
                 key if key is not None else key_for("refund", f"{ref}:{(approval or {}).get('grant', '')}"), context=context)


def record_approval(payment_intent, grant):
    """The reviewer's approval, written to the payment in Stripe through Swytchcode. Swytchcode remembers what this call returned,
    and the refund policies accept an approval only if this call returned it (returned_by), within 30 minutes."""
    return exec_("stripe.payment_intent.create1", {"metadata": {"approved_refund": grant, "approved_by": "reviewer"}},
                 params={"intent": payment_intent}, role="reviewer")
