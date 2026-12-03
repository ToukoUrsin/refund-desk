#!/usr/bin/env python3
"""Majority and TF-IDF + logistic regression baselines, trained on every complaint received before 2026-01-01."""
import json
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
rows = [json.loads(l) for l in open("data/out/bank.jsonl")]
ev = [json.loads(l) for l in open("data/out/eval600.jsonl")]
tr = [r for r in rows if r["date"] < "2026-01-01"]
txt = lambda r: f"{r['product']} | {r['sub_product']} | {r['issue']} | {r['sub_issue']} || {r['narrative']}"
y = lambda r: "REFUND" if r["outcome"] == "Closed with monetary relief" else "NO_REFUND"
v = TfidfVectorizer(ngram_range=(1,2), min_df=3, max_features=200000, sublinear_tf=True)
clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=2).fit(v.fit_transform([txt(r) for r in tr]), [y(r) for r in tr])
pr = clf.predict(v.transform([txt(r) for r in ev]))
with open("eval/preds_tfidf.jsonl","w") as f:
    for r, p in zip(ev, pr): f.write(json.dumps({"id": r["id"], "pred": p, "label": r["label"]})+"\n")
with open("eval/preds_majority.jsonl","w") as f:
    for r in ev: f.write(json.dumps({"id": r["id"], "pred": "NO_REFUND", "label": r["label"]})+"\n")
print("ok")
