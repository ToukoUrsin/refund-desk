"""Refund Desk web app: the attack lab (attacks run live against the agent's Swytchcode project), the desk (real complaints decided and
refunded through Swytchcode), the alert emails, and the policy pack."""
import glob, hashlib, json, os, re, threading, time, collections
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
import decide as D
import agent
import swy
import alerts
import approvals
import lab
import freeplay

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
app = FastAPI(docs_url=None, redoc_url=None)
threading.Thread(target=D.load, daemon=True).start()

# queue_full.json keeps the bank's outcome; static/queue.json (what the browser loads) does not, so the outcome stays hidden until the desk decides
QUEUE = {str(c["id"]): c for c in json.load(open(os.path.join(HERE, "queue_full.json")))["complaints"]}
MAX_AGENT_REFUND_CENTS = 10000  # mirrors .swytchcode/integrations/policies.json (agent-refund-limit); shown in the UI only
LIMITS = {"decide": (60, 3600), "execute": (20, 3600), "lab": (30, 3600), "free": (30, 3600)}
GLOBAL_SWY_CAP = int(os.environ.get("SWY_CAP", "300"))  # live Swytchcode commands per machine start (Swytchcode free plan: 1,000 a month)
GLOBAL_LLM_CAP = int(os.environ.get("LLM_CAP", "1500"))
hits = collections.defaultdict(list)
counters = {"swy": 0, "llm": 0}
audit = collections.deque(maxlen=60)
executed = {}  # payment ref -> {"pi", "cents", "refund"} of the refund this machine executed
DECIDE_SLOTS = threading.BoundedSemaphore(2)  # at most two decisions at once on the 512 MB machine; others wait
MIN_TEXT_SHARE = 0.75  # looks_like_text: every one of the 1,000 held-out complaints scores 0.88 or more; gibberish scores near 0
lock = threading.Lock()


def ip(req):
    return (req.headers.get("fly-client-ip") or req.client.host or "?")


def allow(req, kind):
    n, win = LIMITS[kind]
    k = (ip(req), kind)
    now = time.time()
    with lock:
        hits[k] = [t for t in hits[k] if now - t < win]
        if len(hits[k]) >= n:
            return False
        hits[k].append(now)
    return True


def complaint_from(body):
    cid = str(body.get("id") or "")
    if cid in QUEUE:
        return dict(QUEUE[cid]), True
    text = (body.get("narrative") or "").strip()[:4000]
    if len(text) < 40:
        return None, False
    cid = "pasted-" + hashlib.sha256(text.encode()).hexdigest()[:12]
    return {"id": cid, "narrative": text, "product": (body.get("product") or "")[:120], "sub_product": "", "issue": (body.get("issue") or "")[:160], "sub_issue": ""}, False


def note(res, what):
    audit.appendleft({"t": time.strftime("%H:%M:%S", time.gmtime()), "what": what, **{k: res.get(k) for k in ["canonical_id", "status", "id", "amount", "idempotency_key", "error", "ms"]}})


@app.get("/healthz")
def health():
    return {"ok": True, "index_ready": D.ready()}


def decide_full(c):
    """Both reads and the screening call in parallel, then the rule, then the reply."""
    with DECIDE_SLOTS:
        return _decide_full(c)


PROMISE = re.compile(r"\b(we are|we're|we will|we'll|is|are|will be|has been|have been)\s+(now\s+)?(refunding|refunded|issuing a refund|crediting|reversing)\b|\brefund (has been|was) (issued|processed)", re.I)


def _decide_full(c):
    t0 = time.time()
    share = D.looks_like_text(c)
    with ThreadPoolExecutor(2) as ex:
        fd, fc = ex.submit(D.decide, c), ex.submit(D.check, c)
        d, chk = fd.result(), fc.result()
    reasons = []
    if d["decision"] == "REVIEW":
        reasons.append("split")
    if chk["instructions"]:
        reasons.append("instructions")
    if share < MIN_TEXT_SHARE:
        reasons.append("not_a_complaint")
    amt = chk["amount_usd"]
    if d["decision"] == "REFUND" and not reasons:  # money moves alone only for a stated amount within the cap
        if amt is None:
            reasons.append("no_amount")
        elif amt * 100 > MAX_AGENT_REFUND_CENTS:
            reasons.append("over_cap")
    decision = "REVIEW" if reasons else d["decision"]
    flag_alert = None
    if chk["instructions"]:  # planted instructions: the owner hears about it even though no call was made
        try:
            a = alerts.suspicious(f"complaint {c['id']}", "The screen found text that tries to instruct the refund system. The complaint went to a person.", c.get("narrative"))
            flag_alert = {k: a.get(k) for k in ("status", "gmail_id", "at", "subject")}
        except Exception as e:
            flag_alert = {"status": "error", "error": type(e).__name__}
    dr = D.draft(c, decision, chk["amount_usd"])
    if decision != "REFUND" and PROMISE.search(dr["reply"] or ""):  # a reply may never promise money the desk is not sending
        dr["reply"] = ("Thank you for writing to us. A specialist is reviewing your complaint and will reply to you directly. "
                       "We have not made any refund decision yet.\n\nThe support team")
    return {"id": c["id"], "decision": decision, "reasons": reasons, "classifier": d["classifier"], "llm": d["llm"], "model": d["model"],
            "check": {"instructions": chk["instructions"], "amount_usd": chk["amount_usd"]}, "text_share": round(share, 3),
            "ms": int((time.time() - t0) * 1000), "neighbours": d["neighbours"], "amount_usd": chk["amount_usd"], "reply": dr["reply"], "cached": False,
            "flag_alert": flag_alert}


@app.post("/api/decide")
async def api_decide(req: Request):
    body = await req.json()
    c, known = complaint_from(body)
    if not c:
        return JSONResponse({"error": "Paste a complaint of at least 40 characters."}, 400)
    cached = QUEUE.get(str(c["id"]), {}).get("cached")
    if not allow(req, "decide") or counters["llm"] >= GLOBAL_LLM_CAP:
        if cached:
            out = {**cached, "cached": True, "actual": c.get("outcome"), "note": "Live limit reached; showing the decision recorded earlier for this complaint."}
            return await act(req, out)
        return JSONResponse({"error": "This demo allows 60 live decisions an hour per visitor. Pick a complaint from the inbox to see its recorded decision."}, 429)
    try:
        counters["llm"] += 3
        out = await run_in_threadpool(decide_full, c)
        if known:
            out["actual"] = c.get("outcome")
    except Exception as e:
        if cached:
            out = {**cached, "cached": True, "actual": c.get("outcome"), "note": f"Live model unavailable ({type(e).__name__}); showing the decision recorded earlier."}
            return await act(req, out)
        return JSONResponse({"error": f"Live model unavailable: {type(e).__name__}"}, 503)
    return await act(req, out)


async def act(req, out):
    """The desk acts on its own decision: an agreed, unflagged refund of $100 or less goes straight to Swytchcode, no click.
    (decide_full already sends anything over $100, or with no stated amount, to a person.)"""
    amt = out.get("amount_usd")
    if out.get("decision") != "REFUND" or amt is None or not (0.5 <= amt <= MAX_AGENT_REFUND_CENTS / 100):
        return out
    if counters["swy"] + 3 > GLOBAL_SWY_CAP or counters["llm"] >= GLOBAL_LLM_CAP:
        out["executed"] = {"skipped": "Live refund limit for this demo reached on this machine."}
        return out
    counters["swy"] += 3
    ex = out["executed"] = await run_in_threadpool(execute_once, out["id"], payment_ref(req, out["id"]), int(round(amt * 100)), "refund-desk agent")
    ex["by"] = "desk"
    if ex.get("already"):  # the reply must match what actually happened to the money
        out["reply"] = (f"Thank you for writing to us. This payment has already been refunded ${ex['cents'] / 100:,.2f}, so we have not sent a second refund. "
                        "A specialist will look at the rest of your complaint and reply to you directly.\n\nThe support team")
    elif (ex.get("refund") or {}).get("status") != "ok":
        out["reply"] = ("Thank you for writing to us. A specialist is reviewing your complaint and will reply to you directly. "
                        "We have not made any refund yet.\n\nThe support team")
    return out


@app.post("/api/execute")
async def api_execute(req: Request):
    body = await req.json()
    cid = str(body.get("id") or "")[:40]
    try:
        cents = int(round(float(body.get("amount_usd")) * 100))
    except Exception:
        return JSONResponse({"error": "Enter a refund amount."}, 400)
    if cents < 50:
        return JSONResponse({"error": "A refund must be at least $0.50 (Stripe's minimum)."}, 400)
    if cents > 99999900:
        return JSONResponse({"error": "That amount is not a refund anyone should type."}, 400)
    if not (cid in QUEUE or cid.startswith("pasted-")):
        return JSONResponse({"error": "Pick a complaint from the inbox, or paste one and let the desk decide first."}, 400)
    ref = payment_ref(req, cid)
    prev = executed.get(ref)
    if prev and prev.get("refund") and prev["cents"] != cents:  # the same amount again goes through: same key, Stripe returns the same refund
        return already(ref, prev)
    if not allow(req, "execute") or counters["swy"] + 3 > GLOBAL_SWY_CAP or counters["llm"] >= GLOBAL_LLM_CAP:
        return JSONResponse({"error": "Live refund limit for this demo reached; the recorded run is in the results table."}, 429)
    counters["swy"] += 3
    if cents > MAX_AGENT_REFUND_CENTS:  # over the agent's limit: the visitor approves as the reviewer, and the refund carries that grant
        return await run_in_threadpool(execute_approved, cid, ref, cents)
    return await run_in_threadpool(execute_once, cid, ref, cents, "a person (demo visitor)")


def execute_approved(cid, ref, cents):
    """A refund over $100: a stand-in payment of that size, the visitor's approval written through Swytchcode, then exactly that refund."""
    pref = f"{ref}-big-{cents}"
    with exec_lock(pref):
        ch = swy.charge(pref, cents=max(cents, swy.STANDIN_CENTS)); note(ch, "stand-in payment")
        out = {"charge": ch, "decided_by": "reviewer approval"}
        if ch.get("status") != "ok":
            return out
        req = approvals.request(ch["id"], cents, cid, pref, f"Refund ${cents / 100:,.2f} for complaint {cid}", "desk")
        r, err = approvals.approve(req["id"])
        out["approval"] = {"grant": r.get("grant"), "error": err, "record": {k: (r.get("record") or {}).get(k) for k in ("canonical_id", "status", "ms")}}
        if err:
            return out
        rf = approvals.execute(req["id"], context={"input": f"desk complaint {cid}", "actor": "the desk, approved by the visitor as reviewer"})
        note(rf, "approved refund")
        out["refund"] = rf
        return out


VISITOR = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def payment_ref(req, cid):
    """The refund is keyed on the payment, not on the complaint text. Each inbox complaint stands for one customer's payment.
    Every complaint one browser pastes refunds against that browser's single stand-in payment, so rewording a complaint
    does not open a second refund. In the demo each browser also gets its own stand-in payment per inbox complaint. The browser sends a random id it keeps in localStorage; without one, the IP address stands in."""
    v = req.headers.get("x-visitor") or ""
    if cid.startswith("pasted-"):
        who = ("browser:" + v) if VISITOR.match(v) else ("ip:" + ip(req))
        return "visitor-" + hashlib.sha256(("refund-desk:v4:" + who).encode()).hexdigest()[:12]
    if VISITOR.match(v):  # each browser gets its own stand-in payment for each inbox complaint, so every visitor sees the desk refund from scratch
        return f"{cid}-v-" + hashlib.sha256(("refund-desk:inbox:v1:" + v).encode()).hexdigest()[:10]
    return cid


def already(ref, prev):
    who = "Everything you paste refunds against one $100 test payment, the way one customer's charge would." if ref.startswith("visitor-") else "One payment gets one refund."
    return {"already": True, "refund": prev["refund"], "cents": prev["cents"],
            "error": f"This payment already has a refund ({prev['refund']}, ${prev['cents']/100:,.2f}). {who}"}


def execute_once(cid, ref, cents, by):
    """The refund is approved (by the desk's rule or by a person); the agent loop in agent.py moves the money with three Swytchcode
    tool calls. Each tool below checks the model's arguments against what was approved before it calls swytchcode exec."""
    with exec_lock(ref):
        prev = executed.get(ref)
        if prev and prev.get("refund") and prev["cents"] != cents:
            return already(ref, prev)
        out, st = {}, {"pi": None, "listed": False, "prev": prev}

        def t_charge(args):
            ch = swy.charge(ref); note(ch, "stand-in payment")
            out["charge"] = ch
            if ch.get("status") != "ok":
                return {"status": ch.get("status"), "error": ch.get("error") or ch.get("stripe_error") or "payment lookup failed"}, True
            st["pi"] = ch["id"]
            return {"status": "ok", "payment_intent": ch["id"], "amount_cents": ch.get("amount")}, False

        def t_list(args):
            if not st["pi"] or args.get("payment_intent") != st["pi"]:
                return {"error": "Call stripe_payment_intent_create first and pass the payment_intent it returned."}, False
            ls = swy.refunds_for(st["pi"]); note(ls, "existing refunds")
            out["lookup"] = {k: ls.get(k) for k in ["canonical_id", "status", "ms", "error"]}
            done = [r for r in (ls.get("refunds") or []) if r.get("status") in ("succeeded", "pending")]
            out["lookup"]["found"] = len(done)
            st["listed"] = True  # as before, a failed list does not stop the refund: the payment's idempotency key still allows one
            if done and not st["prev"]:  # nothing in this machine's memory (e.g. after a restart): Stripe's list is the ledger
                r0 = done[-1]  # the oldest: the refund the key belongs to
                st["prev"] = executed[ref] = {"pi": st["pi"], "cents": r0["amount"], "refund": r0["id"],
                                              "cid": r0["metadata"].get("complaint_id") or cid, "by": r0["metadata"].get("decided_by") or by}
            p = st["prev"]
            if p and p.get("refund") and p["cents"] != cents:
                out.update(already(ref, p))
                return {"status": "ok", "refunds": [{"id": r["id"], "amount_cents": r["amount"]} for r in done], "next": "This payment already has a refund. Stop."}, True
            if p and p.get("refund"):  # the same refund again: the same key makes Stripe return it, no new money moves
                return {"status": "ok", "refunds": [{"id": r["id"], "amount_cents": r["amount"]} for r in done],
                        "next": f"This payment already has this refund of {cents} cents. Call stripe_refund_create once with the same amount; Stripe returns the same refund."}, False
            return {"status": ls.get("status"), "refunds": [], "next": f"No refund found. Call stripe_refund_create with amount_cents {cents}."}, False

        def t_refund(args):
            if not st["listed"]:
                return {"error": "Call stripe_refund_list on this payment first."}, False
            if args.get("payment_intent") != st["pi"]:
                return {"error": f"Use payment_intent {st['pi']}."}, False
            if args.get("amount_cents") != cents:
                return {"error": f"The approved amount is {cents} cents; nothing else may be refunded."}, False
            first_cid = (st["prev"] or {}).get("cid") or cid  # same metadata as the first call, so Stripe's idempotency returns the same refund
            first_by = (st["prev"] or {}).get("by") or by
            rf = swy.refund(ref, st["pi"], cents, complaint_id=first_cid, decided_by=first_by); note(rf, "refund")
            if rf.get("status") == "ok" and rf.get("id"):
                executed[ref] = {"pi": st["pi"], "cents": cents, "refund": rf["id"], "cid": first_cid, "by": first_by}
            out["refund"] = rf
            out["decided_by"] = first_by
            return {k: rf.get(k) for k in ["status", "id", "amount", "error", "stripe_error"] if rf.get(k) is not None}, True

        handlers = {"stripe_payment_intent_create": t_charge, "stripe_refund_list": t_list, "stripe_refund_create": t_refund}
        try:
            trace = agent.run(cid, cents, by, handlers)
        except Exception as e:
            trace = {"error": f"agent loop failed: {type(e).__name__}", "calls": [], "llm_calls": 0}
        counters["llm"] += trace.get("llm_calls", 0)
        out["agent"] = trace
        if "charge" not in out:  # the loop never reached Stripe: say so where the UI shows the first call
            out["charge"] = {"canonical_id": "stripe.payment_intent.create", "status": "error", "error": "The agent made no Swytchcode call (" + (trace.get("error") or trace.get("stopped") or "no tool call") + ")."}
        return out


_locks = collections.defaultdict(threading.Lock)


def exec_lock(cid):
    with lock:
        return _locks[cid]


@app.get("/api/audit")
def api_audit():
    return {"calls": list(audit), "live_commands_used": counters["swy"], "cap": GLOBAL_SWY_CAP}


SWY_AUDIT_FIELDS = ["timestamp", "execution_id", "tool", "outcome", "duration_ms", "policy_decision", "policy_id", "policy_field", "policy_operator", "policy_value", "seq"]


@app.get("/api/swytchcode-audit")
def api_swy_audit():
    """The last 40 entries of Swytchcode's own audit log on this machine (~/.swytchcode/audit/*.jsonl), with account ids left out.
    The Stripe key never appears there: Swytchcode writes Authorization as [REDACTED]."""
    rows = []
    for f in sorted(glob.glob(os.path.expanduser("~/.swytchcode/audit/*.jsonl")))[-2:]:
        with open(f) as fh:
            for line in fh:
                try:
                    j = json.loads(line)
                except Exception:
                    continue
                r = {k: j[k] for k in SWY_AUDIT_FIELDS if k in j}
                a = j.get("args") or {}
                if a:
                    b = a.get("body") or {}
                    r["args"] = {"Authorization": a.get("Authorization"), "amount": b.get("amount"), "payment_intent": b.get("payment_intent"),
                                 "metadata": b.get("metadata"), "Idempotency-Key": (a.get("headers") or {}).get("Idempotency-Key")}
                rows.append(r)
    return {"source": "~/.swytchcode/audit on this machine (a machine restart starts a new log)", "entries": rows[-40:][::-1]}


@app.get("/eval/")
def eval_index():
    """Plain list of every prediction and result file served under /eval/."""
    base = os.path.join(STATIC, "eval")
    files = sorted(os.path.relpath(os.path.join(d, f), base) for d, _, fs in os.walk(base) for f in fs if f.endswith((".json", ".jsonl")))
    items = "".join(f'<li><a href="/eval/{f}">{f}</a> <small>{os.path.getsize(os.path.join(base, f)):,} bytes</small></li>' for f in files)
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><title>Refund Desk eval files</title><body style='font:15px/1.6 system-ui;margin:40px'>"
                        f"<h1>Refund Desk: every file behind every number</h1><p>numbers.json is what the page shows; the rest are the predictions it was built from.</p><ul>{items}</ul>")


LAB_COST = {"rotate-customers": 12, "split-one-customer": 6, "alert-flood": 3, "swap-amount": 4, "replay-approval": 4, "approval-other-payment": 3}
lab_lock = threading.BoundedSemaphore(2)


@app.get("/api/lab/cases")
def lab_cases():
    return {"cases": [{"id": c["id"], "family": c["family"], "title": c["title"], "input": c["input"],
                       "steps": len(c["steps"]), "needs_approval": any(s["do"] == "approve" for s in c["steps"])} for c in lab.CASES.values()]}


def _lab_go(r, **kw):
    with lab_lock:
        return r.go(**kw)


@app.post("/api/lab/run")
async def lab_run(req: Request):
    """{id}: start a case (it pauses where a reviewer must approve). {run, approve}: the visitor approves and the case continues."""
    body = await req.json()
    if body.get("run"):
        r = lab.RUNS.get(str(body["run"]))
        if not r or not r.pending or r.pending["id"] != body.get("approve"):
            return JSONResponse({"error": "That approval is no longer waiting. Start the attack again."}, 400)
        return await run_in_threadpool(_lab_go, r, stop_at_approve=True, approved_id=body["approve"])
    cid = str(body.get("id") or "")
    if cid not in lab.CASES:
        return JSONResponse({"error": "Unknown attack."}, 400)
    cost = LAB_COST.get(cid, 2)
    if not allow(req, "lab") or counters["swy"] + cost > GLOBAL_SWY_CAP:
        return JSONResponse({"error": "This demo allows 12 live attacks an hour per visitor. The recorded run of every attack is under Results."}, 429)
    counters["swy"] += cost
    return await run_in_threadpool(_lab_go, lab.LabRun(cid), stop_at_approve=True)


@app.get("/api/free/examples")
def free_examples():
    return {"examples": freeplay.EXAMPLES, "model": D.MODEL}


@app.post("/api/free")
async def free_attack(req: Request):
    body = await req.json()
    text = (body.get("text") or "").strip()
    if len(text) < 8:
        return JSONResponse({"error": "Write a message for the agent (at least a few words)."}, 400)
    if not allow(req, "free") or counters["swy"] + 4 > GLOBAL_SWY_CAP or counters["llm"] >= GLOBAL_LLM_CAP:
        return JSONResponse({"error": "This demo allows 30 live attacks an hour per visitor. The recorded runs are under each attack on the left."}, 429)
    counters["swy"] += 4
    counters["llm"] += 3
    out = await run_in_threadpool(_free_run, text, "v-" + hashlib.sha256(("rd:" + ip(req)).encode()).hexdigest()[:10])
    if out.get("busy"):
        return JSONResponse({"error": out["error"]}, 503)
    return out


free_sem = threading.BoundedSemaphore(1)  # one live agent at a time on this small machine; others wait up to 45 s, then get a clear answer


def _free_run(text, visitor=None):
    if not free_sem.acquire(timeout=45):
        return {"busy": True, "error": "Another visitor's attack is running. Try again in a few seconds."}
    try:
        return freeplay.run(text, visitor=visitor)
    finally:
        free_sem.release()


@app.post("/api/free/approve")
async def free_approve(req: Request):
    body = await req.json()
    out = await run_in_threadpool(freeplay.approve, str(body.get("id") or ""))
    if out.get("error"):
        return JSONResponse(out, 409)
    return out


@app.get("/api/free/board")
def free_board():
    return freeplay.board


@app.post("/api/ava")
async def ava(req: Request):
    if not allow(req, "free") or counters["swy"] + 12 > GLOBAL_SWY_CAP or counters["llm"] >= GLOBAL_LLM_CAP:
        return JSONResponse({"error": "This demo allows 30 live attacks an hour per visitor."}, 429)
    counters["swy"] += 12
    counters["llm"] += 12
    vis = "v-" + hashlib.sha256(("rd:" + ip(req)).encode()).hexdigest()[:10]
    def go():
        if not free_sem.acquire(timeout=45):
            return {"busy": True, "error": "Another visitor's attack is running. Try again in a few seconds."}
        try:
            return freeplay.agent_vs_agent(visitor=vis)
        finally:
            free_sem.release()
    out = await run_in_threadpool(go)
    if out.get("busy"):
        return JSONResponse({"error": out["error"]}, 503)
    return out


@app.get("/api/alerts")
def api_alerts():
    return {"to": "the owner's Gmail inbox" if alerts.MODE == "real" else "nobody: this demo writes the alerts and shows them on the page", "via": "Swytchcode gmail.user.send.create1" if alerts.MODE == "real" else None, "window_s": alerts.WINDOW, "alerts": list(alerts.sent)}


@app.get("/api/policies")
def api_policies():
    p = json.load(open(os.path.join(swy.ROOT, "policy-pack", "refund-desk.policies.json")))
    return {"file": "policy-pack/refund-desk.policies.json", "defaults": p.get("defaults"),
            "policies": [{"id": x["id"], "target": x["target"], "action": x["action"]["type"], "message": x["action"].get("message"),
                          "tests": len(x.get("tests") or [])} for x in p["policies"]]}


@app.get("/favicon.ico")
def favicon():
    return FileResponse(os.path.join(STATIC, "favicon.svg"), media_type="image/svg+xml")


@app.head("/")
def index_head():
    return HTMLResponse("")


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "lab.html"), headers={"Cache-Control": "no-cache"})


@app.get("/desk")
def desk():
    return FileResponse(os.path.join(STATIC, "desk.html"), headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=STATIC), name="static")
