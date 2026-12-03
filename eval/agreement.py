#!/usr/bin/env python3
"""When the trained classifier and an LLM agree, how often are they right, and on how many complaints? (python eval/agreement.py PREDS)"""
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
pc = dict(zip(ids, clf.predict(v.transform([txt(ev[i]) for i in ids]))))
def bal(pairs):
    tp = sum(p == "REFUND" and l == "REFUND" for p, l in pairs); fn = sum(p != "REFUND" and l == "REFUND" for p, l in pairs)
    fp = sum(p == "REFUND" and l != "REFUND" for p, l in pairs); tn = sum(p != "REFUND" and l != "REFUND" for p, l in pairs)
    rec = tp/(tp+fn) if tp+fn else 0; spec = tn/(tn+fp) if tn+fp else 0
    return {"n": len(pairs), "balanced_accuracy": round((rec+spec)/2, 3), "accuracy": round((tp+tn)/len(pairs), 3), "refund_recall": round(rec, 3), "refund_precision": round(tp/(tp+fp), 3) if tp+fp else 0}
out = {}
for f in sys.argv[1:]:
    L = {}
    for l in open(f):
        d = json.loads(l)
        if d.get("pred") in ("REFUND", "NO_REFUND"): L[d["id"]] = d["pred"]
    agree = [i for i in L if L[i] == pc[i]]
    out[f] = {"all_llm": bal([(L[i], ev[i]["label"]) for i in L]), "all_clf": bal([(pc[i], ev[i]["label"]) for i in L]),
              "agree": bal([(L[i], ev[i]["label"]) for i in agree]), "disagree_clf": bal([(pc[i], ev[i]["label"]) for i in L if i not in agree]),
              "coverage": round(len(agree) / len(L), 3)}
print(json.dumps(out, indent=1))
