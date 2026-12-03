#!/usr/bin/env python3
"""Build train (balanced, received before 2026-01-01) and held-out eval (2026, natural class mix) sets."""
import json, random
rows = [json.loads(l) for l in open("data/out/bank.jsonl")]
PROMPT = ("You handle customer complaints for a US bank. Read the complaint and decide whether the bank will close it "
          "with monetary relief (a refund, credit, reimbursement or fee reversal paid to the customer).\n"
          "Product: {product} / {sub_product}\nIssue: {issue} / {sub_issue}\nComplaint:\n{narrative}\n\n"
          "Answer with one word: REFUND or NO_REFUND.")
def prompt(r): return PROMPT.format(**{k: (r[k] or "-") for k in ["product","sub_product","issue","sub_issue"]}, narrative=r["narrative"][:3000])
lab = lambda r: "REFUND" if r["outcome"] == "Closed with monetary relief" else "NO_REFUND"
random.seed(7)
tr = [r for r in rows if "2025-01-01" <= r["date"] < "2026-01-01"]
te = [r for r in rows if r["date"] >= "2026-01-01"]
pos = [r for r in tr if lab(r)=="REFUND"]; neg = [r for r in tr if lab(r)!="REFUND"]
random.shuffle(pos); random.shuffle(neg)
train = pos[:2200] + neg[:2200]; random.shuffle(train)
with open("data/out/train.jsonl","w") as f:
    for r in train: f.write(json.dumps({"prompt": prompt(r), "completion": lab(r), "id": r["id"]})+"\n")
random.shuffle(te)
ev = te[:600]
with open("data/out/eval600.jsonl","w") as f:
    for r in ev: f.write(json.dumps({**r, "prompt": prompt(r), "label": lab(r)})+"\n")
with open("data/out/heldout_all.jsonl","w") as f:
    for r in te: f.write(json.dumps({**r, "label": lab(r)})+"\n")
print("train", len(train), "train pool pos/neg", len(pos), len(neg), "heldout", len(te), "eval600 pos", sum(lab(r)=="REFUND" for r in ev))
