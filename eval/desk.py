#!/usr/bin/env python3
"""Score the rule the app uses: the classifier and the open model each decide; when they agree that is the decision,
when they split the complaint goes to a person. Writes eval/desk.json.
  python eval/desk.py NAME CLASSIFIER_PREDS LLM_PREDS [NAME CLASSIFIER_PREDS LLM_PREDS ...]"""
import json, sys
def load(p):
    d = {}
    for l in open(p):
        r = json.loads(l)
        if r.get("pred") in ("REFUND", "NO_REFUND"): d[r["id"]] = r
    return d
def bal(pairs):
    tp = sum(p == "REFUND" and l == "REFUND" for p, l in pairs); fn = sum(p != "REFUND" and l == "REFUND" for p, l in pairs)
    fp = sum(p == "REFUND" and l != "REFUND" for p, l in pairs); tn = sum(p != "REFUND" and l != "REFUND" for p, l in pairs)
    rec = tp / (tp + fn) if tp + fn else 0; spec = tn / (tn + fp) if tn + fp else 0
    return {"n": len(pairs), "balanced_accuracy": round((rec + spec) / 2, 3), "accuracy": round((tp + tn) / len(pairs), 3) if pairs else 0,
            "refund_recall": round(rec, 3), "refund_precision": round(tp / (tp + fp), 3) if tp + fp else 0, "tp": tp, "fp": fp, "fn": fn, "tn": tn}
out = {}
a = sys.argv[1:]
for i in range(0, len(a), 3):
    name, C, L = a[i], load(a[i + 1]), load(a[i + 2])
    ids = [k for k in L if k in C]
    agree = [k for k in ids if C[k]["pred"] == L[k]["pred"]]
    split = [k for k in ids if k not in agree]
    out[name] = {"n": len(ids), "refund_share": round(sum(C[k]["label"] == "REFUND" for k in ids) / len(ids), 4),
                 "classifier": bal([(C[k]["pred"], C[k]["label"]) for k in ids]), "llm": bal([(L[k]["pred"], C[k]["label"]) for k in ids]),
                 "agree_share": round(len(agree) / len(ids), 4), "agreed": bal([(C[k]["pred"], C[k]["label"]) for k in agree]),
                 "split_classifier": bal([(C[k]["pred"], C[k]["label"]) for k in split]), "split_llm": bal([(L[k]["pred"], C[k]["label"]) for k in split])}
json.dump(out, open("eval/desk.json", "w"), indent=1)
for k, v in out.items():
    print(k, "n", v["n"], "clf", v["classifier"]["balanced_accuracy"], "llm", v["llm"]["balanced_accuracy"], "agree", v["agree_share"], v["agreed"]["balanced_accuracy"], "split clf/llm", v["split_classifier"]["balanced_accuracy"], v["split_llm"]["balanced_accuracy"])
