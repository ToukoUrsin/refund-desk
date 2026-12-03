#!/usr/bin/env python3
"""Score the exact classifier the app ships (app/index/clf.joblib, built by data/scripts/build_index.py) on a held-out file.
  python eval/live_classifier.py data/out/eval600.jsonl eval/preds_classifier.jsonl"""
import json, sys, os
sys.path.insert(0, "app")
import decide as D
D.load()
with open(sys.argv[2], "w") as f:
    for l in open(sys.argv[1]):
        r = json.loads(l)
        p = D.classify(r)
        f.write(json.dumps({"id": r["id"], "pred": "REFUND" if p > 0.5 else "NO_REFUND", "p_refund": round(p, 4), "label": r["label"]}) + "\n")
print("ok")
