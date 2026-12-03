#!/usr/bin/env python3
"""Pull one company's complaints with narratives from the CFPB mirror; write jsonl + a TF-IDF learnability check."""
import duckdb, json, sys, os, urllib.request
URL, COMPANY, SINCE = sys.argv[1], sys.argv[2], sys.argv[3]
p = "mirror.parquet"
if not os.path.exists(p): urllib.request.urlretrieve(URL, p)
con = duckdb.connect()
rows = con.execute(f"""select complaint_id, cast(date_received as date)::varchar d, product, sub_product, issue, sub_issue, narrative, company_response, state
  from '{p}' where company = ? and narrative is not null and length(narrative)>0 and cast(date_received as varchar) >= ?
  and company_response in ('Closed with explanation','Closed with non-monetary relief','Closed with monetary relief') order by d""", [COMPANY, SINCE]).fetchall()
keys = ["id","date","product","sub_product","issue","sub_issue","narrative","outcome","state"]
os.makedirs("../out", exist_ok=True)
slug = COMPANY.split()[0].lower()
with open(f"../out/{slug}.jsonl","w") as f:
    for r in rows: f.write(json.dumps(dict(zip(keys, r)))+"\n")
import collections
by = collections.Counter((r[1][:7], r[7]) for r in rows)
months = sorted({k[0] for k in by})
print("n", len(rows))
for m in months: print(m, {o[:22]: by[(m,o)] for o in ['Closed with explanation','Closed with non-monetary relief','Closed with monetary relief']})
print(collections.Counter(r[2] for r in rows).most_common(8))
# learnability: tfidf + logreg, train < CUT, test >= CUT
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, f1_score, classification_report
for CUT in ["2025-10-01", "2026-01-01"]:
    tr = [r for r in rows if r[1] < CUT]; te = [r for r in rows if r[1] >= CUT]
    txt = lambda r: f"{r[2]} | {r[3]} | {r[4]} | {r[5]} || {r[6]}"
    for target in ["3class", "monetary"]:
        y = lambda r: r[7] if target=="3class" else ("monetary" if r[7]=='Closed with monetary relief' else "other")
        v = TfidfVectorizer(ngram_range=(1,2), min_df=3, max_features=200000, sublinear_tf=True)
        Xtr = v.fit_transform([txt(r) for r in tr]); Xte = v.transform([txt(r) for r in te])
        clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=2).fit(Xtr, [y(r) for r in tr])
        pr = clf.predict(Xte); yt = [y(r) for r in te]
        print(f"CUT {CUT} {target} train {len(tr)} test {len(te)} bal_acc {balanced_accuracy_score(yt, pr):.3f} macroF1 {f1_score(yt, pr, average='macro'):.3f}")
        print(classification_report(yt, pr, digits=3))
