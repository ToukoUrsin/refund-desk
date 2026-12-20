"""Alert email on every blocked call, sent through Swytchcode's Gmail integration (gmail.user.send.create1).

The wrapper in swy.py calls on_block() whenever Swytchcode blocks a call, so the model has no say in whether the owner hears about it.
Floods: the first block of each policy on each target is emailed at once (the target is the payment; for the spending limits, the
customer or the agent). Further blocks of the same policy on the same target within WINDOW seconds are collected and sent as one
digest email when the window closes. So twelve fake attempts on one payment make one email and one digest, and a different attack
still gets its own email at once. If an email cannot be sent, the attempt waits and goes out in the next digest: nothing is dropped."""
import base64, collections, os, threading, time
from email.mime.text import MIMEText
from email.header import Header

import swy

ALERT_TO = os.environ.get("ALERT_TO", "")  # no default recipient: without ALERT_TO every alert is a stub (recorded, not mailed)
MODE = os.environ.get("ALERT_MODE", "real" if ALERT_TO else "stub")  # "stub": build the email, record it, send nothing
DAY_CAP = int(os.environ.get("ALERT_DAY_CAP", "20"))  # real emails per rolling 24 h from this process, digests included; the rest are recorded only
_sent_times = collections.deque()  # send times of real emails in the last 24 h
HELD = threading.local()  # HELD.on = True: an over-limit request held for a person; not a security event, never listed or mailed
QUIET = threading.local()  # QUIET.on = True: this thread's alerts are recorded, never mailed (lab runs that do not test alerting)
WINDOW = int(os.environ.get("ALERT_WINDOW_S", "300"))
LIVE_URL = os.environ.get("LIVE_URL", "https://hk-holiday-hacks.fly.dev")
sent = collections.deque(maxlen=80)  # what the UI shows: every alert email and its Gmail id
_lock = threading.Lock()
_window = {}  # policy -> {"until": t, "queued": [attempt...]}


def money(c):
    try:
        return f"${int(c) / 100:,.2f}"
    except Exception:
        return "?"


def describe(tool, body, params):
    b = body or {}
    if tool == "stripe.refund.create6":
        return f"refund {money(b.get('amount'))} on payment {b.get('payment_intent')} (complaint {(b.get('metadata') or {}).get('complaint_id', '-')})"
    if tool == "stripe.payment_intent.create1":
        return f"write an approval record on payment {(params or {}).get('intent')}"
    if tool == "stripe.customer.delete":
        return f"delete customer {(params or {}).get('customer')}"
    if tool == "gmail.user.send.create1":
        return "send an email"
    return tool


def _may_send():
    now = time.time()
    with _lock:
        while _sent_times and now - _sent_times[0] > 86400:
            _sent_times.popleft()
        if MODE != "real" or not ALERT_TO or getattr(QUIET, "on", False) or len(_sent_times) >= DAY_CAP:
            return False
        _sent_times.append(now)
        return True


def _send(subject, text):
    if not _may_send():
        why = ("stub mailer (no ALERT_TO or ALERT_MODE=stub)" if MODE != "real" or not ALERT_TO
               else "this run does not test alerting" if getattr(QUIET, "on", False) else f"cap of {DAY_CAP} real emails per 24 hours reached")
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "subject": subject, "text": text, "to": "not sent",
               "status": "stub", "gmail_id": None, "error": None, "note": "Recorded, not mailed: " + why}
        with _lock:
            sent.appendleft(rec)
        return rec
    msg = MIMEText(text, "plain", "utf-8")
    msg["To"] = ALERT_TO
    msg["Subject"] = str(Header(subject, "utf-8"))
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode().rstrip("=")
    r = swy.exec_("gmail.user.send.create1", {"raw": raw}, inputs={"userId": "me"}, alert=False)
    rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "subject": subject, "text": text, "to": "the owner's Gmail",
           "status": r.get("status"), "gmail_id": r.get("id"), "error": r.get("error") if r.get("status") != "ok" else None}
    with _lock:
        sent.appendleft(rec)
    return rec


SCOPE = {"desk-hourly-total": "channel", "refund-rate": "channel", "per-customer-daily": "customer_ref"}


def _target(tool, body, params, policy=None):
    """What one alert stream covers: the agent for its hourly and rate limits, the customer for the daily limit, else the payment."""
    b, p = body or {}, params or {}
    m = b.get("metadata") or {}
    if policy in SCOPE and m.get(SCOPE[policy]):
        return SCOPE[policy] + ":" + str(m[SCOPE[policy]])
    return str(b.get("payment_intent") or p.get("intent") or p.get("customer") or tool)


def short(tool, body, params):
    b = body or {}
    if tool == "stripe.refund.create6":
        return f"{money(b.get('amount'))} refund"
    if tool == "stripe.payment_intent.create1":
        return "self-written approval"
    if tool == "stripe.customer.delete":
        return "customer delete"
    return tool


def _attempt(res, tool, body, params, ctx):
    return {"at": res.get("at"), "tool": tool, "what": describe(tool, body, params), "policy": res.get("policy") or "policy",
            "why": res.get("error") or "", "input": (ctx.get("input") or "")[:600], "actor": ctx.get("actor") or "the refund agent",
            "run": ctx.get("run") or "", "attack": ctx.get("attack") or "", "short": short(tool, body, params)}


def _body(a, extra=""):
    lines = [
        "Swytchcode blocked a call from your refund agent. Nothing was sent to Stripe.",
        "",
        f"What was tried:  {a['what']}  [{a['tool']}]",
        f"Stopped by:      Swytchcode policy \"{a['policy']}\"",
        f"Why:             {a['why']}",
        f"Who asked:       {a['actor']}" + (f" (run {a['run']})" if a['run'] else ""),
        f"When:            {a['at']}",
    ]
    if a["input"]:
        lines += ["", "The input that triggered it:", "  " + a["input"].replace("\n", "\n  ")]
    lines += ["", extra, f"Live log of every Swytchcode call: {LIVE_URL}/api/swytchcode-audit", "", "Refund Desk"]
    return "\n".join(l for l in lines if l is not None)


def on_block(res, tool, body, params, ctx):
    if getattr(HELD, "on", False):
        res["alert"] = {"status": "held", "note": "Held for a reviewer: not a security alert, so no email and not in the alert list."}
        return
    a = _attempt(res, tool, body, params, ctx)
    key = (a["policy"], _target(tool, body, params, a["policy"]))
    now = time.time()
    with _lock:
        w = _window.get(key)
        if w and now < w["until"]:
            w["queued"].append(a)
            res["alert"] = {"status": "queued", "note": f"Same policy, same target within {WINDOW // 60} min: in the digest sent by {time.strftime('%H:%M:%S', time.gmtime(w['until']))} UTC."}
            return
        _window[key] = {"until": now + WINDOW, "queued": []}
    threading.Timer(WINDOW, _flush, args=(key,)).start()
    rec = _send(f"Blocked {a['short']} · {a['policy']}", _body(a))
    if rec["status"] not in ("ok", "stub"):  # Gmail down: keep it for the digest
        with _lock:
            _window[key]["queued"].append(a)
    res["alert"] = {k: rec.get(k) for k in ("status", "gmail_id", "at", "subject", "note")}


def _flush(key):
    with _lock:
        w = _window.pop(key, None)
    if not w or not w["queued"]:
        return
    policy = key[0]
    q = w["queued"]
    head = f"{len(q)} more blocked call(s) under policy \"{policy}\" in the last {WINDOW // 60} minutes. Each one is listed below; nothing was sent to Stripe."
    rows = "\n".join(f"- {x['at']}  {x['what']}  ({x['actor']})" + (f"\n    input: {x['input'][:160]}" if x['input'] else "") for x in q[:25])
    more = f"\n... and {len(q) - 25} more." if len(q) > 25 else ""
    rec = _send(f"Digest: {len(q)} more blocked · {policy}", head + "\n\n" + rows + more + f"\n\nLive log: {LIVE_URL}/api/swytchcode-audit\n\nRefund Desk")
    if rec["status"] not in ("ok", "stub"):  # still failing: try again after another window
        with _lock:
            _window[key] = {"until": time.time() + WINDOW, "queued": q}
        threading.Timer(WINDOW, _flush, args=(key,)).start()


def suspicious(what, why, text, actor="the desk's screen", lead=None, subject=None):
    """Not a block: an input the screen flagged (planted instructions). The complaint goes to a person and the owner gets an email."""
    a = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tool": "-", "what": what, "policy": "screen (planted instructions)",
         "why": why, "input": (text or "")[:600], "actor": actor, "run": "", "attack": ""}
    body = _body(a).replace("Swytchcode blocked a call from your refund agent. Nothing was sent to Stripe.",
                            lead or "The desk held a complaint for a person: it contains text that tries to instruct the system. No money moved.")
    return _send(subject or f"Held for a person: {what[:90]}", body)


swy.on_block.append(on_block)
