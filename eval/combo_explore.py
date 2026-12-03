#!/usr/bin/env python3
"""Exploratory: does combining the TF-IDF classifier's probability with an LLM call beat either alone? (held-out ids only)"""
import json, sys
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
rows = [json.loads(l) for l in open("data/out/bank.jsonl")]
ev = {json.loads(l)["id"]: json.loads(l) for l in open("data/out/eval600.jsonl")}
tr = [r for r in rows if r["date"] < "2026-01-01"]
txt = lambda r: f"{r['product']} | {r['sub_product']} | {r['issue']} | {r['sub_issue']} || {r['narrative']}"
v = TfidfVectorizer(ngram_range=(1,2), min_df=3, max_features=200000, sublinear_tf=True)
y = ["REFUND" if r["outcome"] == "Closed with monetary relief" else "NO_REFUND" for r in tr]
clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=2).fit(v.fit_transform([txt(r) for r in tr]), y)
ids = list(ev)
pr = dict(zip(ids, clf.predict_proba(v.transform([txt(ev[i]) for i in ids]))[:, list(clf.classes_).index("REFUND")]))
def score(pairs):
    tp = sum(p and l for p, l in pairs); fn = sum((not p) and l for p, l in pairs); fp = sum(p and not l for p, l in pairs); tn = sum((not p) and (not l) for p, l in pairs)
    rec = tp/(tp+fn) if tp+fn else 0; spec = tn/(tn+fp) if tn+fp else 0
    return round((rec+spec)/2, 3), len(pairs)
for f in sys.argv[1:]:
    L = {}
    for l in open(f):
        d = json.loads(l)
        if d.get("pred") in ("REFUND", "NO_REFUND"): L[d["id"]] = d["pred"] == "REFUND"
    lab = {i: ev[i]["label"] == "REFUND" for i in L}
    print(f, "llm", score([(L[i], lab[i]) for i in L]), "clf", score([(pr[i] > .5, lab[i]) for i in L]))
    for w in (0.3, 0.5, 0.7):
        print("  avg w_llm", w, score([((w * L[i] + (1 - w) * pr[i]) > .5, lab[i]) for i in L]))
    print("  AND", score([(L[i] and pr[i] > .5, lab[i]) for i in L]), "OR", score([(L[i] or pr[i] > .5, lab[i]) for i in L]))
