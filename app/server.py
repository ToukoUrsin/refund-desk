"""Refund Desk web app: static UI + three API calls (decide, execute, retry)."""
import hashlib, json, os, threading, time, collections
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
import decide as D
import swy

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
app = FastAPI(docs_url=None, redoc_url=None)
threading.Thread(target=D.load, daemon=True).start()

QUEUE = {str(c["id"]): c for c in json.load(open(os.path.join(STATIC, "queue.json")))["complaints"]}
MAX_AGENT_REFUND_CENTS = 10000  # mirrors .swytchcode/integrations/policies.json (agent-refund-limit); shown in the UI only
LIMITS = {"decide": (30, 3600), "execute": (12, 3600), "retry": (4, 3600)}
GLOBAL_SWY_CAP = int(os.environ.get("SWY_CAP", "400"))  # live Swytchcode commands per machine start
GLOBAL_LLM_CAP = int(os.environ.get("LLM_CAP", "1500"))
hits = collections.defaultdict(list)
counters = {"swy": 0, "llm": 0}
audit = collections.deque(maxlen=60)
executed = {}  # complaint id -> {"pi", "cents", "refund"} of the refund this machine executed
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
    decision = "REVIEW" if reasons else d["decision"]
    dr = D.draft(c, decision, chk["amount_usd"])
    return {"id": c["id"], "decision": decision, "reasons": reasons, "classifier": d["classifier"], "llm": d["llm"], "model": d["model"],
            "check": {"instructions": chk["instructions"], "amount_usd": chk["amount_usd"]}, "text_share": round(share, 3),
            "ms": int((time.time() - t0) * 1000), "neighbours": d["neighbours"], "amount_usd": chk["amount_usd"], "reply": dr["reply"], "cached": False}


@app.post("/api/decide")
async def api_decide(req: Request):
    body = await req.json()
    c, known = complaint_from(body)
    if not c:
        return JSONResponse({"error": "Paste a complaint of at least 40 characters."}, 400)
    cached = QUEUE.get(str(c["id"]), {}).get("cached")
    if not allow(req, "decide") or counters["llm"] >= GLOBAL_LLM_CAP:
        if cached:
            return {**cached, "cached": True, "note": "Live limit reached; showing the decision recorded earlier for this complaint."}
        return JSONResponse({"error": "The live model limit for this demo is reached. Pick a complaint from the queue to see recorded results."}, 429)
    try:
        counters["llm"] += 3
        out = await run_in_threadpool(decide_full, c)
        if known:
            out["actual"] = c.get("outcome")
        return out
    except Exception as e:
        if cached:
            return {**cached, "cached": True, "note": f"Live model unavailable ({type(e).__name__}); showing the decision recorded earlier."}
        return JSONResponse({"error": f"Live model unavailable: {type(e).__name__}"}, 503)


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
    prev = executed.get(cid)
    if prev and prev.get("refund") and prev["cents"] != cents:  # the same amount again goes through: same key, Stripe returns the same refund
        return {"already": True, "refund": prev["refund"], "cents": prev["cents"],
                "error": f"This complaint already has a refund ({prev['refund']}, ${prev['cents']/100:,.2f}). One complaint gets one refund."}
    if not allow(req, "execute") or counters["swy"] + 2 > GLOBAL_SWY_CAP:
        return JSONResponse({"error": "Live refund limit for this demo reached; the recorded run is in the results table."}, 429)
    counters["swy"] += 2
    return await run_in_threadpool(execute_once, cid, cents)


def execute_once(cid, cents):
    with exec_lock(cid):
        prev = executed.get(cid)
        if prev and prev.get("refund") and prev["cents"] != cents:
            return {"already": True, "refund": prev["refund"], "cents": prev["cents"],
                    "error": f"This complaint already has a refund ({prev['refund']}, ${prev['cents']/100:,.2f}). One complaint gets one refund."}
        ch = swy.charge(cid); note(ch, "stand-in payment")
        if ch.get("status") != "ok":
            return {"charge": ch}
        rf = swy.refund(cid, ch["id"], cents); note(rf, "refund")
        if rf.get("status") == "ok" and rf.get("id"):
            executed[cid] = {"pi": ch["id"], "cents": cents, "refund": rf["id"]}
        return {"charge": ch, "refund": rf}


_locks = collections.defaultdict(threading.Lock)


def exec_lock(cid):
    with lock:
        return _locks[cid]


@app.post("/api/retry")
async def api_retry(req: Request):
    body = await req.json()
    cid = str(body.get("id") or "")[:40]
    if cid not in executed:
        return JSONResponse({"error": "Execute the refund first."}, 400)
    pi, cents = executed[cid]["pi"], executed[cid]["cents"]
    n = 5
    if not allow(req, "retry") or counters["swy"] + n > GLOBAL_SWY_CAP:
        return JSONResponse({"error": "Retry limit for this demo reached; the recorded 50-retry run is in the results table."}, 429)
    counters["swy"] += n
    def burst():
        with ThreadPoolExecutor(n) as ex:
            return list(ex.map(lambda _: swy.refund(cid, pi, cents), range(n)))
    res = await run_in_threadpool(burst)
    for r in res:
        note(r, "agent retry")
    return {"results": res, "distinct_refunds": len({r.get("id") for r in res if r.get("id")})}


@app.get("/api/audit")
def api_audit():
    return {"calls": list(audit), "live_commands_used": counters["swy"], "cap": GLOBAL_SWY_CAP}


@app.get("/favicon.ico")
def favicon():
    return FileResponse(os.path.join(STATIC, "favicon.svg"), media_type="image/svg+xml")


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=STATIC), name="static")
