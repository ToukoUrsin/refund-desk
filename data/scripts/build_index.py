#!/usr/bin/env python3
"""Build what the live app uses: TF-IDF over every complaint received before 2026-01-01 (for finding similar cases) and a
logistic-regression classifier on the same vectors that learns which of those complaints the bank closed with money back."""
import gzip, json, joblib, os, sys
from sklearn.feature_extraction.text import TfidfVectorizer
src = sys.argv[1] if len(sys.argv) > 1 else "data/out/bank.jsonl.gz"
rows = [json.loads(l) for l in (gzip.open(src, "rt") if src.endswith(".gz") else open(src))]
past = [r for r in rows if r["date"] < "2026-01-01"]
doc = lambda r: f"{r['product'] or '-'} | {r['sub_product'] or '-'} | {r['issue'] or '-'} | {r['sub_issue'] or '-'} || {r['narrative']}"
v = TfidfVectorizer(ngram_range=(1,2), min_df=3, max_features=200000, sublinear_tf=True)
P = v.fit_transform([doc(r) for r in past]).astype("float32")
v.stop_words_ = None
out = sys.argv[2] if len(sys.argv) > 2 else "app/index"
os.makedirs(out, exist_ok=True)
joblib.dump((v, P), f"{out}/tfidf.joblib")
from sklearn.linear_model import LogisticRegression
y = [r["outcome"] == "Closed with monetary relief" for r in past]
clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=2).fit(P, y)
joblib.dump(clf, f"{out}/clf.joblib")
meta = [{"id": r["id"], "date": r["date"], "product": r["product"], "issue": r["issue"], "outcome": r["outcome"],
         "refund": r["outcome"] == "Closed with monetary relief", "text": r["narrative"][:700]} for r in past]
json.dump(meta, open(f"{out}/past.json", "w"))
print(len(past), P.shape, P.nnz, os.path.getsize(f"{out}/tfidf.joblib")//1024, "KB")
