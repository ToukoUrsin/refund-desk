"""Refund Desk web app: static UI + three API calls (decide, execute, retry)."""
import hashlib, json, os, threading, time, collections
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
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
executed = {}  # complaint id -> (payment_intent, cents) of the refund this machine executed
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
        counters["llm"] += 2
        d = D.decide(c)
        dr = D.draft(c, d["decision"])
        out = {"id": c["id"], "decision": d["decision"], "classifier": d["classifier"], "llm": d["llm"], "model": d["model"], "ms": d["ms"], "neighbours": d["neighbours"],
               "amount_usd": dr["amount_usd"], "reply": dr["reply"], "cached": False}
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
        return JSONResponse({"error": "No refund amount."}, 400)
    cents = max(50, min(cents, 99999900))
    if not allow(req, "execute") or counters["swy"] + 2 > GLOBAL_SWY_CAP:
        return JSONResponse({"error": "Live refund limit for this demo reached; the recorded run is in the results table."}, 429)
    counters["swy"] += 2
    ch = swy.charge(cid, cents); note(ch, "stand-in payment")
    if ch.get("status") != "ok":
        return {"charge": ch}
    rf = swy.refund(cid, ch["id"], cents); note(rf, "refund")
    executed[cid] = (ch["id"], cents)
    return {"charge": ch, "refund": rf}


@app.post("/api/retry")
async def api_retry(req: Request):
    body = await req.json()
    cid = str(body.get("id") or "")[:40]
    if cid not in executed:
        return JSONResponse({"error": "Execute the refund first."}, 400)
    pi, cents = executed[cid]
    n = 5
    if not allow(req, "retry") or counters["swy"] + n > GLOBAL_SWY_CAP:
        return JSONResponse({"error": "Retry limit for this demo reached; the recorded 50-retry run is in the results table."}, 429)
    counters["swy"] += n
    with ThreadPoolExecutor(n) as ex:
        res = list(ex.map(lambda _: swy.refund(cid, pi, cents), range(n)))
    for r in res:
        note(r, "agent retry")
    return {"results": res, "distinct_refunds": len({r.get("id") for r in res if r.get("id")})}


@app.get("/api/audit")
def api_audit():
    return {"calls": list(audit), "live_commands_used": counters["swy"], "cap": GLOBAL_SWY_CAP}


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=STATIC), name="static")
