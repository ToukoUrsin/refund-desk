"""Decision path used by the live app: retrieve the 8 most similar past complaints, ask an Adaption-hosted open model
REFUND or NO_REFUND with the exact prompt that was scored on the held-out set, then draft the reply and pull out the
disputed amount in a second call."""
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
    past = json.load(open(os.path.join(HERE, "index", "past.json")))
    _idx.update(v=v, P=P, past=past)
    _ready.set()


def ready():
    return _ready.is_set()


def doc(product, sub_product, issue, sub_issue, narrative):
    return f"{product} | {sub_product} | {issue} | {sub_issue} || {narrative}"


def neighbours(c, k=K):
    _ready.wait(30)
    q = _idx["v"].transform([doc(c.get("product") or "-", c.get("sub_product") or "-", c.get("issue") or "-", c.get("sub_issue") or "-", c["narrative"])])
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


def _call(prompt, max_tokens=16):
    key = os.environ["ADAPTION_API_KEY"]
    for attempt in range(4):
        r = httpx.post(BASE + "/responses", headers={"Authorization": f"Bearer {key}"}, timeout=45,
                       json={"model": MODEL, "input": prompt, "max_output_tokens": max_tokens})
        if r.status_code == 429:
            m = re.search(r"(\d+) second", r.text)
            time.sleep(min(int(m.group(1)) if m else 2 + attempt * 2, 8)); continue
        r.raise_for_status()
        d = r.json()
        out = d.get("output_text") or "".join(x.get("text", "") for o in d.get("output", []) if o.get("type") == "message" for x in o.get("content", []))
        return out.strip(), d.get("usage", {})
    raise RuntimeError("Adaption rate limit")


def decide(c):
    t0 = time.time()
    nb = neighbours(c)
    out, usage = _call(decision_prompt(c, nb))
    T = out.upper()
    decision = "NO_REFUND" if ("NO_REFUND" in T or "NO REFUND" in T) else ("REFUND" if "REFUND" in T else "NO_REFUND")
    return {"decision": decision, "raw": out[:40], "model": MODEL, "neighbours": nb, "ms": int((time.time() - t0) * 1000), "usage": usage}


REPLY = """You write the bank's reply to a customer complaint. The decision is already made: {decision}.
Write a short, plain reply (at most 90 words) to the customer. If REFUND, say the bank is refunding the amount the customer disputes. If NO_REFUND, explain kindly and say what happens next.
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
