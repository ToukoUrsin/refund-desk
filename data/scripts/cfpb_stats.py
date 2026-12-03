#!/usr/bin/env python3
"""Stream the official CFPB complaints CSV and report, per company, narratives and outcome mix since a date."""
import csv, io, json, sys, zipfile, collections, urllib.request, os
URL = "https://files.consumerfinance.gov/ccdb/complaints.csv.zip"
SINCE = sys.argv[1] if len(sys.argv) > 1 else "2024-01-01"
path = "complaints.csv.zip"
if not os.path.exists(path):
    urllib.request.urlretrieve(URL, path)
csv.field_size_limit(10**9)
z = zipfile.ZipFile(path)
name = z.namelist()[0]
stats = collections.defaultdict(lambda: collections.Counter())
months = collections.Counter()
total = 0
with z.open(name) as f:
    r = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", newline=""))
    cols = r.fieldnames
    for row in r:
        if row["Date received"] < SINCE or not row["Consumer complaint narrative"].strip():
            continue
        total += 1
        c = row["Company"]
        stats[c]["n"] += 1
        stats[c]["resp:" + row["Company response to consumer"]] += 1
        stats[c]["prod:" + row["Product"]] += 1
        months[row["Date received"][:7]] += 1
top = sorted(stats.items(), key=lambda kv: -kv[1]["n"])[:120]
out = {"since": SINCE, "columns": cols, "total_with_narrative": total, "months": dict(sorted(months.items())),
       "companies": [{"company": c, **dict(s)} for c, s in top]}
json.dump(out, open("cfpb_stats.json", "w"), indent=1)
print("total", total, "latest month", max(months))
