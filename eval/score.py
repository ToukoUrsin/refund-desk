#!/usr/bin/env python3
"""Score every eval/preds_*.jsonl against the real outcome: accuracy, balanced accuracy, REFUND recall/precision, macro-F1."""
import json, glob, sys
out = {}
for p in sorted(glob.glob("eval/preds_*.jsonl")):
    rs = {}
    for l in open(p):  # one row per complaint: a resumed run may have appended a retry for the same id
        if l.strip():
            r = json.loads(l)
            if r.get("pred") in ("REFUND", "NO_REFUND"): rs[r["id"]] = r
    rs = list(rs.values())
    tp = sum(r["pred"]=="REFUND" and r["label"]=="REFUND" for r in rs); fn = sum(r["pred"]!="REFUND" and r["label"]=="REFUND" for r in rs)
    fp = sum(r["pred"]=="REFUND" and r["label"]!="REFUND" for r in rs); tn = sum(r["pred"]!="REFUND" and r["label"]!="REFUND" for r in rs)
    rec = tp/(tp+fn) if tp+fn else 0; spec = tn/(tn+fp) if tn+fp else 0; prec = tp/(tp+fp) if tp+fp else 0
    f1p = 2*prec*rec/(prec+rec) if prec+rec else 0
    precn = tn/(tn+fn) if tn+fn else 0; f1n = 2*precn*spec/(precn+spec) if precn+spec else 0
    name = p.split("preds_")[1][:-6]
    out[name] = {"n": len(rs), "accuracy": round((tp+tn)/len(rs),3), "balanced_accuracy": round((rec+spec)/2,3), "refund_recall": round(rec,3),
                 "refund_precision": round(prec,3), "macro_f1": round((f1p+f1n)/2,3), "tp": tp, "fp": fp, "fn": fn, "tn": tn}
json.dump(out, open("eval/scores.json","w"), indent=1)
for k,v in out.items(): print(f"{k:14s} n={v['n']} acc={v['accuracy']} bal={v['balanced_accuracy']} rec={v['refund_recall']} prec={v['refund_precision']} mF1={v['macro_f1']}")
