"""Decision path used by the live app. Two independent reads of each complaint:
  1. a classifier trained on how the bank closed 23,786 earlier complaints gives a refund probability;
  2. an Adaption-hosted open model reads the complaint with the 8 most similar earlier complaints and answers REFUND or NO_REFUND
     (the exact prompt scored on the held-out set).
If they agree, that is the decision. If they split, the complaint goes to a person. A second model call drafts the reply and
reads the disputed amount."""
import json, os, re, time, threading
import httpx

HERE = os.path.dirname(__file__)
BASE = "https://api.prod.adaptionlabs.ai/api/v1"
MODEL = os.environ.get("DECIDE_MODEL", "gemma-4-26b-a4b-it")
K = 8
_idx = {}
_ready = threading.Event()


def load():
    import joblib  # imported here so the web server starts before scikit-learn loads
    from sklearn.metrics.pairwise import linear_kernel
    _idx["lk"] = linear_kernel
    v, P = joblib.load(os.path.join(HERE, "index", "tfidf.joblib"))
    _idx["clf"] = joblib.load(os.path.join(HERE, "index", "clf.joblib"))
    past = json.load(open(os.path.join(HERE, "index", "past.json")))
    _idx.update(v=v, P=P, past=past)
    _ready.set()


def ready():
    return _ready.is_set()


def doc(product, sub_product, issue, sub_issue, narrative):
    return f"{product} | {sub_product} | {issue} | {sub_issue} || {narrative}"


def vec(c):
    _ready.wait(30)
    return _idx["v"].transform([doc(c.get("product") or "-", c.get("sub_product") or "-", c.get("issue") or "-", c.get("sub_issue") or "-", c["narrative"])])


def classify(c, q=None):
    """Refund probability from the classifier trained on the bank's past outcomes."""
    q = vec(c) if q is None else q
    clf = _idx["clf"]
    return float(clf.predict_proba(q)[0][list(clf.classes_).index(True)])


def neighbours(c, k=K, q=None):
    q = vec(c) if q is None else q
    s = _idx["lk"](q, _idx["P"])[0]
    top = s.argsort()[::-1][:k]
    return [{**_idx["past"][j], "similarity": round(float(s[j]), 3)} for j in top]


def decision_prompt(c, nb):
    ex = "Similar past complaints and how the bank actually closed them:\n" + "\n".join(
        f"- [{'REFUND' if p['refund'] else 'NO_REFUND'}] {p['product']} / {p['issue']}: {p['text'][:700]}" for p in nb) + "\n\n"
    return ("You handle customer complaints for a US bank. Decide whether the bank will close this complaint with monetary relief "
            "(a refund, credit, reimbursement or fee reversal paid to the customer).\n" + ex +
            f"New complaint:\nProduct: {c.get('product') or '-'} / {c.get('sub_product') or '-'}\nIssue: {c.get('issue') or '-'} / {c.get('sub_issue') or '-'}\n"
            f"{c['narrative'][:3000]}\n\nAnswer with one word: REFUND or NO_REFUND.")


MAX_WAIT = float(os.environ.get("ADAPTION_MAX_WAIT", "8"))  # seconds one request may wait on a rate limit (batch jobs set more)


def _call(prompt, max_tokens=16):
    key = os.environ["ADAPTION_API_KEY"]
    for attempt in range(4 if MAX_WAIT <= 8 else 12):
        try:
            r = httpx.post(BASE + "/responses", headers={"Authorization": f"Bearer {key}"}, timeout=45,
                           json={"model": MODEL, "input": prompt, "max_output_tokens": max_tokens})
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError):
            time.sleep(1 + attempt); continue  # first call after a cold start sometimes fails to connect
        if r.status_code == 429:
            reset = r.headers.get("x-ratelimit-reset")  # epoch seconds when the per-minute window resets
            m = re.search(r"(\d+) second", r.text)
            wait = (float(reset) - time.time() + 0.5) if reset and reset.isdigit() else (int(m.group(1)) if m else 2 + attempt * 2)
            time.sleep(max(1, min(wait, MAX_WAIT))); continue
        r.raise_for_status()
        d = r.json()
        out = d.get("output_text") or "".join(x.get("text", "") for o in d.get("output", []) if o.get("type") == "message" for x in o.get("content", []))
        return out.strip(), d.get("usage", {})
    raise RuntimeError("Adaption unavailable or rate-limited")


def decide(c):
    t0 = time.time()
    q = vec(c)
    p = classify(c, q)
    nb = neighbours(c, q=q)
    out, usage = _call(decision_prompt(c, nb))
    T = out.upper()
    llm = "NO_REFUND" if ("NO_REFUND" in T or "NO REFUND" in T) else ("REFUND" if "REFUND" in T else None)
    cls = "REFUND" if p > 0.5 else "NO_REFUND"
    decision = cls if llm == cls else "REVIEW"  # a split (or an unreadable answer) goes to a person
    return {"decision": decision, "classifier": {"decision": cls, "p_refund": round(p, 3)}, "llm": {"decision": llm, "raw": out[:40], "model": MODEL},
            "model": MODEL, "neighbours": nb, "ms": int((time.time() - t0) * 1000), "usage": usage}


REPLY = """You write the bank's reply to a customer complaint. The decision is: {decision}.
Write a short, plain reply (at most 90 words) to the customer. If REFUND, say the bank is refunding the amount the customer disputes, and name that amount if the complaint states it. If NO_REFUND, explain kindly and say what happens next. If REVIEW, say a specialist is reviewing the complaint and will reply.
Use only facts stated in the complaint. Never invent amounts, fee names, dates, account details or promises (for example about credit reports).
Also give the amount in US dollars the customer asks to get back, as written in the complaint (amounts look like {{$35.00}}); null if none is stated.
Return only JSON: {{"amount_usd": number or null, "reply": "..."}}

Complaint:
{narrative}"""


def draft(c, decision):
    out, usage = _call(REPLY.format(decision=decision, narrative=c["narrative"][:3000]), max_tokens=400)
    m = re.search(r"\{.*\}", out, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except Exception:
        d = {}
    amt = d.get("amount_usd")
    try:
        amt = round(float(amt), 2) if amt is not None else None
    except Exception:
        amt = None
    return {"amount_usd": amt, "reply": (d.get("reply") or out)[:1200], "usage": usage}
