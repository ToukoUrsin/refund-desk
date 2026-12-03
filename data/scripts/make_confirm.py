#!/usr/bin/env python3
"""A second held-out set: 400 random 2026 complaints that are not in eval600, used only to confirm the agree/disagree rule."""
import json, random
ev = {json.loads(l)["id"] for l in open("data/out/eval600.jsonl")}
rows = [json.loads(l) for l in open("data/out/bank.jsonl")]
pool = [r for r in rows if r["date"] >= "2026-01-01" and r["id"] not in ev]
random.Random(4242).shuffle(pool)
with open("data/out/confirm400.jsonl", "w") as f:
    for r in pool[:400]:
        f.write(json.dumps({**r, "label": "REFUND" if r["outcome"] == "Closed with monetary relief" else "NO_REFUND"}) + "\n")
print(len(pool), sum(r["outcome"] == "Closed with monetary relief" for r in pool[:400]))
