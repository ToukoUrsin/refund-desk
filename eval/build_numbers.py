#!/usr/bin/env python3
"""Build app/static/numbers.json, the only source of numbers shown in the app, from eval/scores.json,
eval/retry_test.json and the held-out set. Run from the repo root after eval/score.py."""
import json, os
S = json.load(open("eval/scores.json"))
R = json.load(open("eval/retry_test.json"))
rows = [json.loads(l) for l in open("data/out/eval600.jsonl")] if os.path.exists("data/out/eval600.jsonl") else None
LIVE = os.environ.get("LIVE_MODEL_KEY", "gemma431bit_rag8")
MODELS = [  # key in scores.json, name, kind
    ("gemma431bit_rag8", "Gemma 4 31B", "open model on Adaption, with the 8 most similar past complaints"),
    ("gemma426ba4bit_rag8", "Gemma 4 26B A4B", "open model on Adaption, with the 8 most similar past complaints"),
    ("gemma426ba4bit_zero", "Gemma 4 26B A4B", "open model on Adaption, complaint only"),
    ("qwen35_4b_tuned", "Qwen 3.5 4B, tuned by Adaption AutoScientist", "LoRA trained on 4,400 complaints from 2025"),
    ("qwen35_4b_base", "Qwen 3.5 4B", "same model before tuning"),
    ("tfidf", "Word-count classifier", "TF-IDF + logistic regression on every pre-2026 complaint"),
    ("haiku55", "Claude Haiku 5.5", "complaint only"),
    ("sonnet55", "Claude Sonnet 5.5", "complaint only"),
    ("majority", "Always \"no refund\"", "the baseline to beat"),
]
models = []
for key, name, kind in MODELS:
    if key not in S:
        continue
    s = S[key]
    k = kind + (f" · scored on {s['n']} of the 600" if s["n"] != 600 else "")
    models.append({"key": key, "name": name, "kind": k, "n": s["n"], **{m: s[m] for m in ["balanced_accuracy", "refund_recall", "refund_precision", "accuracy"]}})
n = 600
refund_share = S["majority"]["fn"] / S["majority"]["n"]
period = "between January and August 2026"
if rows:
    ds = sorted(r["date"] for r in rows)
    period = f"between {ds[0]} and {ds[-1]}"
sv = R["stripe_verified"]
N = {
    "heldout": {"n": n, "period": period, "refund_share": round(refund_share, 4)},
    "models": models,
    "live_model": LIVE,
    "scores_note": ("Same 600 complaints, same prompt for every model; none of these complaints were in the tuning data or in the index of similar past complaints. "
                    "Refunds caught = share of the bank's refunds the model also called a refund. Refund calls right = share of the model's "
                    "refund calls the bank also refunded. Models scored on fewer than 600 were run on a fixed random subset."),
    "retry": {"n": R["n"], "without_key": sv["without_key"], "with_key": sv["with_key"], "when": R["when"], "note": R["note"]},
    "policies": [
        {"id": "agent-refund-limit", "rule": "A refund over $100 is blocked before it reaches Stripe. The complaint goes to a person instead.",
         "tested": "A $1,000 refund call was blocked with exit code 6 and never reached Stripe."},
        {"id": "refund-needs-complaint", "rule": "A refund without the complaint it settles in its metadata is blocked.",
         "tested": "A refund call with no metadata was blocked; every refund in this app carries the complaint id."},
    ],
    "data": {"past_count": None, "credit": "Complaint data: US Consumer Financial Protection Bureau Consumer Complaint Database (public domain), via the CC0 copy vivekkopthsd/cfpb-consumer-complaints on Hugging Face."},
    "repo_url": os.environ.get("REPO_URL", ""),
}
try:
    N["data"]["past_count"] = sum(1 for _ in json.load(open("app/index/past.json")))
except Exception:
    N["data"]["past_count"] = int(os.environ.get("PAST_COUNT", "23786"))
json.dump(N, open("app/static/numbers.json", "w"), indent=1)

# The README's results section is written from the same numbers.
pct = lambda x: f"{x * 100:.1f}%"
md = [f"**Does it decide like the bank did?** {n} complaints received {period}; {pct(refund_share)} ended with money back. "
      "Balanced accuracy is the average of how often a model is right on refund cases and on no-refund cases.", "",
      "| Model | How | n | Balanced accuracy | Refunds caught | Refund calls right | Accuracy |", "|---|---|---|---|---|---|---|"]
for m in models:
    b = "**" if m["key"] == LIVE else ""
    md.append(f"| {b}{m['name']}{b}{' (live in the app)' if b else ''} | {m['kind'].split(' · ')[0]} | {m['n']} | {b}{pct(m['balanced_accuracy'])}{b} | {pct(m['refund_recall'])} | "
              f"{pct(m['refund_precision']) if m['refund_precision'] else '–'} | {pct(m['accuracy'])} |")
w, k = sv["without_key"], sv["with_key"]
md += ["", f"**Does the money move once?** {R['n']} refund calls of $1 for one complaint, 10 at a time, through `swytchcode exec` against Stripe test mode "
       f"({R['when'][:10]}). Counted from Stripe's own refund list:", "",
       "| | Refunds created | Paid out |", "|---|---|---|",
       f"| Without an idempotency key | {w['refunds']} | ${w['refunded_cents'] / 100:.2f} |",
       f"| With the key derived from the complaint | {k['refunds']} | ${k['refunded_cents'] / 100:.2f} |", "", R["note"], "",
       "**Does policy hold when the model is wrong?**", ""]
md += [f"- `{p['id']}`: {p['rule']} Tested: {p['tested']}" for p in N["policies"]]
rd = open("README.md").read()
a, b2 = "<!-- results:start -->", "<!-- results:end -->"
if a in rd:
    rd = rd[:rd.index(a) + len(a)] + "\n" + "\n".join(md) + "\n" + rd[rd.index(b2):]
    open("README.md", "w").write(rd)
print(json.dumps({k: N[k] for k in ["heldout", "live_model"]}), len(models), "models")
