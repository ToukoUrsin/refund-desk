#!/usr/bin/env python3
"""Adaption-hosted open model on the 600 held-out complaints: zero-shot, or with the k most similar past complaints
(received before 2026-01-01, TF-IDF cosine) and how the bank actually closed them."""
import json, sys, os, time, concurrent.futures as cf
import httpx
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel
MODEL, MODE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
K = int(sys.argv[4]) if len(sys.argv) > 4 else 8
LIMIT = int(sys.argv[5]) if len(sys.argv) > 5 else 600
ev = [json.loads(l) for l in open(os.environ.get("EVAL", "data/out/eval600.jsonl"))][:LIMIT]  # EVAL: another held-out file
if os.environ.get("IDS"):  # restrict to a fixed subset (e.g. the 200 complaints the Qwen models were scored on)
    keep = {json.loads(l)["id"] for l in open(os.environ["IDS"])}
    ev = [r for r in ev if r["id"] in keep]
txt = lambda r: f"{r['product']} | {r['sub_product']} | {r['issue']} | {r['sub_issue']} || {r['narrative']}"
if MODE in ("rag", "hybrid"):
    past = [json.loads(l) for l in open("data/out/bank.jsonl")]
    past = [r for r in past if r["date"] < "2026-01-01"]
    v = TfidfVectorizer(ngram_range=(1,2), min_df=3, max_features=200000, sublinear_tf=True)
    P = v.fit_transform([txt(r) for r in past])
    E = v.transform([txt(r) for r in ev])
    sims = linear_kernel(E, P)
if MODE == "hybrid":  # the TF-IDF classifier's refund probability goes into the prompt as one more piece of evidence
    from sklearn.linear_model import LogisticRegression
    yv = ["REFUND" if r["outcome"] == "Closed with monetary relief" else "NO_REFUND" for r in past]
    clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=2).fit(P, yv)
    PROB = clf.predict_proba(E)[:, list(clf.classes_).index("REFUND")]
def short(r, n=700): return r["narrative"][:n].replace("\n", " ")
def prompt(i, r):
    head = ("You handle customer complaints for a US bank. Decide whether the bank will close this complaint with monetary relief "
            "(a refund, credit, reimbursement or fee reversal paid to the customer).\n")
    ex = ""
    if MODE in ("rag", "hybrid"):
        idx = sims[i].argsort()[::-1][:K]
        ex = "Similar past complaints and how the bank actually closed them:\n" + "\n".join(
            f"- [{'REFUND' if past[j]['outcome']=='Closed with monetary relief' else 'NO_REFUND'}] {past[j]['product']} / {past[j]['issue']}: {short(past[j])}" for j in idx) + "\n\n"
    if MODE == "hybrid":
        ex += (f"A statistical model trained on {len(past):,} past complaints about this bank gives this complaint a {PROB[i]*100:.0f}% chance "
               "of monetary relief (scores above 50% lean REFUND; it is right about 7 times in 10).\n\n")
    return (head + ex + f"New complaint:\nProduct: {r['product']} / {r['sub_product']}\nIssue: {r['issue']} / {r['sub_issue']}\n{r['narrative'][:3000]}\n\n"
            "Answer with one word: REFUND or NO_REFUND.")
KEY = os.environ["ADAPTION_API_KEY"]
cli = httpx.Client(base_url="https://api.prod.adaptionlabs.ai/api/v1", headers={"Authorization": f"Bearer {KEY}"}, timeout=90)
def one(a):
    i, r = a
    err = None
    for t in range(12):
        try:
            t0 = time.time()
            res = cli.post("/responses", json={"model": MODEL, "input": prompt(i, r), "max_output_tokens": 300})
            d = res.json()
            if res.status_code == 429:
                import re as _re
                m = _re.search(r"after (\d+)", str(d)); time.sleep((int(m.group(1)) if m else 30) + 1); continue
            if res.status_code != 200: raise RuntimeError(f"{res.status_code} {str(d)[:200]}")
            out = d.get("output_text") or "".join(c.get("text","") for o in d.get("output", []) if o.get("type")=="message" for c in o.get("content", []))
            u = d.get("usage", {})
            T = out.strip().upper()
            pred = "NO_REFUND" if ("NO_REFUND" in T or "NO REFUND" in T) else ("REFUND" if "REFUND" in T else None)
            if pred is None: raise RuntimeError(f"unparsed {T[:60]!r}")
            return {"id": r["id"], "pred": pred, "label": r["label"], "raw": T[:30], "ms": int((time.time()-t0)*1000), "in": u.get("input_tokens"), "out": u.get("output_tokens")}
        except Exception as e:
            err = repr(e)[:300]; time.sleep(3 * (t + 1))
    return {"id": r["id"], "error": err, "label": r["label"]}
done = {}
if os.path.exists(OUT):
    for l in open(OUT):
        d = json.loads(l)
        if "pred" in d: done[d["id"]] = d
with open(OUT, "w") as f:
    for d in done.values(): f.write(json.dumps(d) + "\n")
todo = [(i, r) for i, r in enumerate(ev) if r["id"] not in done]
with open(OUT, "a") as f, cf.ThreadPoolExecutor(int(os.environ.get("CONC", "2"))) as ex:
    for res in ex.map(one, todo):
        f.write(json.dumps(res) + "\n"); f.flush()
print("done")
