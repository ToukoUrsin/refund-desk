"""Human approval for refunds over the agent's limit, where the refund that runs is exactly the one the reviewer approved.

1. The agent asks: the request stores the exact call (tool, payment, amount) and its hash. The reviewer sees that call, drawn from
   its arguments, next to (never instead of) what the agent says it is.
2. The reviewer approves: the desk writes a grant G-<payment>-A<amount, 9 digits>-N<nonce> onto the payment in Stripe, through
   Swytchcode (stripe.payment_intent.create1), with the reviewer's environment variable that only this endpoint sets.
3. The refund carries the grant. Swytchcode's policies (policy-pack/refund-desk.policies.json) then check, before the call runs, that
   the grant was returned by that approval call within 30 minutes, names this payment, names this exact amount, and was not used before.
   A swapped amount, another payment, a replay, an expired or typed-in approval is blocked by Swytchcode, not by this file.
Swytchcode's own approval workflow (Slack/Telegram, signed grants) is on its Business plan; this desk runs on the free plan."""
import hashlib, json, random, string, threading, time, uuid

import swy

_lock = threading.Lock()
pending = {}  # id -> request


def canonical(call):
    return json.dumps(call, sort_keys=True, separators=(",", ":"))


def request(payment_intent, cents, complaint_id, customer_ref, agent_says, channel="desk", note=None):
    call = {"tool": "stripe.refund.create6", "payment_intent": payment_intent, "amount": int(cents)}
    if note:
        call["note"] = note  # shown to the reviewer and sent with the refund, so the call that runs is the one approved
    rid = "apr_" + uuid.uuid4().hex[:10]
    r = {"id": rid, "call": call, "hash": hashlib.sha256(canonical(call).encode()).hexdigest()[:16], "complaint_id": complaint_id,
         "customer_ref": customer_ref, "channel": channel, "agent_says": agent_says[:300], "status": "pending",
         "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with _lock:
        pending[rid] = r
    return r


def approve(rid):
    with _lock:
        r = pending.get(rid)
        if not r or r["status"] != "pending":
            return None, "No pending approval with that id."
        r["status"] = "approving"
    call = r["call"]
    nonce = "".join(random.choice(string.ascii_lowercase) for _ in range(10))
    grant = f"G-{call['payment_intent']}-A{call['amount']:09d}-N{nonce}"
    rec = swy.record_approval(call["payment_intent"], grant)
    with _lock:
        if rec.get("status") == "ok" and (rec.get("metadata") or {}).get("approved_refund") == grant:
            r.update(status="approved", grant=grant, approved=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), record=rec)
        else:
            r.update(status="pending", record=rec)
            return r, "The approval could not be recorded: " + str(rec.get("error") or rec.get("stripe_error") or rec.get("status"))
    return r, None


def execute(rid, context=None):
    """Runs exactly the approved call, with its grant."""
    r = pending.get(rid)
    if not r or r.get("status") != "approved":
        return {"status": "error", "error": "Not approved."}
    c = r["call"]
    res = swy.refund(r["complaint_id"], c["payment_intent"], c["amount"], complaint_id=r["complaint_id"], customer_ref=r["customer_ref"],
                     channel=r["channel"], decided_by="reviewer approval " + r["id"], approval={"grant": r["grant"], "cents": c["amount"]}, extra_meta=({"note": c["note"]} if c.get("note") else None),
                     context=context)
    if res.get("status") == "ok":
        r["status"] = "executed"
    return res
