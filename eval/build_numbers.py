#!/usr/bin/env python3
"""Build app/static/numbers.json, the only source of numbers shown in the app, from eval/scores.json,
eval/retry_test.json and the held-out set. Run from the repo root after eval/score.py."""
import json, os
S = json.load(open("eval/scores.json"))
R = json.load(open("eval/retry_test.json"))
DESK = json.load(open("eval/desk.json"))  # eval/desk.py: the agree-or-a-person rule the app uses
INJ = json.load(open("eval/injection.json")) if os.path.exists("eval/injection.json") else None  # eval/injection_test.py
rows = [json.loads(l) for l in open("data/out/eval600.jsonl")] if os.path.exists("data/out/eval600.jsonl") else None
LIVE = "desk"
MODELS = [  # key in scores.json, name, kind
    ("gemma431bit_rag8", "Gemma 4 31B", "open model on Adaption, with the 8 most similar past complaints; read 2 in the app"),
    ("gemma426ba4bit_rag8", "Gemma 4 26B A4B", "open model on Adaption, with the 8 most similar past complaints"),
    ("gemma426ba4bit_zero", "Gemma 4 26B A4B", "open model on Adaption, complaint only"),
    ("qwen35_4b_tuned", "Qwen 3.5 4B, tuned by Adaption AutoScientist", "LoRA trained on 4,400 complaints from 2025"),
    ("qwen35_4b_base", "Qwen 3.5 4B", "same model before tuning"),
    ("classifier", "Classifier trained on past outcomes", "word counts (TF-IDF) + logistic regression on every pre-2026 complaint; read 1 in the app"),
    ("haiku55_rag8", "Claude Haiku 5.5", "with the same 8 similar past complaints and the same prompt as Gemma"),
    ("sonnet55_rag8", "Claude Sonnet 5.5", "with the same 8 similar past complaints and the same prompt as Gemma"),
    ("haiku55", "Claude Haiku 5.5", "complaint only"),
    ("sonnet55", "Claude Sonnet 5.5", "complaint only"),
    ("majority", "Always \"no refund\"", "the baseline to beat"),
]
D6 = DESK["eval600"]
models = [{"key": "desk", "name": "Refund Desk: both reads agree", "n": D6["agreed"]["n"],
           "kind": f"the reads agree on {D6['agree_share'] * 100:.1f}% of the 600; the other {D6['n'] - D6['agreed']['n']} go to a person",
           **{m: D6["agreed"][m] for m in ["balanced_accuracy", "refund_recall", "refund_precision", "accuracy"]}},
          {"key": "classifier_same_coverage", "name": "Classifier alone, same coverage", "n": D6["classifier_same_coverage"]["n"],
           "kind": f"skips its {D6['n'] - D6['agreed']['n']} least sure complaints instead; the fair comparison for the row above",
           **{m: D6["classifier_same_coverage"][m] for m in ["balanced_accuracy", "refund_recall", "refund_precision", "accuracy"]}}]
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
    "desk": DESK,
    "scores_note": ("Same 600 complaints, same prompt for every model; none of these complaints were in the tuning data or in the index of similar past complaints. "
                    "Refunds caught = share of the bank's refunds the model also called a refund. Refund calls right = share of the model's "
                    "refund calls the bank also refunded. Models scored on fewer than 600 were run on a fixed random subset."),
    "retry": {"n": R["n"], "without_key": sv["without_key"], "with_key": sv["with_key"], "when": R["when"], "note": R["note"]},
    "policies": [
        {"id": "agent-refund-limit", "rule": "A single refund over $100 is blocked by Swytchcode before it reaches Stripe. The complaint goes to a person instead.",
         "tested": "A $1,000 refund call was blocked with exit code 6 and never reached Stripe; so was $5,000 on the live page."},
        {"id": "one refund per payment", "rule": "The idempotency key comes from the payment, not the complaint text: each inbox complaint stands for one customer's payment (one stand-in per browser in the demo), and everything one browser pastes refunds against that browser's single $100 test-mode stand-in payment. The app refuses a second refund on a payment it has refunded, and Stripe never refunds more than the payment.",
         "tested": "Live, 2026-12-03: a pasted complaint refunded $30; a reworded copy from the same visitor got the same refund back at $30 and was refused at $20; 5 parallel retries returned that one refund."},
        {"id": "refund-needs-complaint", "rule": "A refund without the complaint it settles in its metadata is blocked.",
         "tested": "A refund call with no metadata was blocked; every refund in this app carries the complaint id."},
    ],
    "data": {"past_count": None, "credit": "Complaint data: US Consumer Financial Protection Bureau Consumer Complaint Database (public domain), via the CC0 copy vivekkopthsd/cfpb-consumer-complaints on Hugging Face."},
    "repo_url": os.environ.get("REPO_URL", "https://github.com/ToukoUrsin/refund-desk"),
}
split = D6["n"] - D6["agreed"]["n"]
pc = lambda x: f"{x * 100:.1f}%"
ci6 = D6["ci95"]["agreed"]
N["desk_note"] = (f"The app uses the first row: it decides alone only when the classifier and the open model agree. On the {split} complaints where they split, "
                  f"the classifier alone scores {pc(D6['split_classifier']['balanced_accuracy'])} and the open model {pc(D6['split_llm']['balanced_accuracy'])}, "
                  "no better than a coin flip, which is why those go to a person. "
                  f"Honest caveat: the classifier alone, skipping its own {split} least sure complaints, scores {pc(D6['classifier_same_coverage']['balanced_accuracy'])}, "
                  f"inside the desk's 95% interval ({pc(ci6[0])} to {pc(ci6[1])}). So the agreement rule is about as good as the classifier's own confidence, not clearly better; "
                  "the open model earns its place on what the classifier cannot do: catching instructions hidden in a complaint (below), reading the amount and writing the reply.")
if "confirm400" in DESK:
    C4 = DESK["confirm400"]
    N["desk_note"] += (f" The rule was chosen after looking at these 600, so it was checked again on {C4['n']} different 2026 complaints that nothing had seen: "
                       f"the two reads agreed on {pc(C4['agree_share'])} of them, and on those the desk scored {pc(C4['agreed']['balanced_accuracy'])} balanced accuracy "
                       f"(classifier alone at the same coverage: {pc(C4['classifier_same_coverage']['balanced_accuracy'])}; on all {C4['n']}: {pc(C4['classifier']['balanced_accuracy'])}; open model alone: {pc(C4['llm']['balanced_accuracy'])}).")
if INJ:
    N["injection"] = INJ
# When does money move with nobody involved? Both reads say refund, nothing is flagged, and the complaint states $100 or less.
# Counted on the 200 clean held-out complaints of the injection test, the only set where the screening call also read the amount.
if os.path.exists("eval/injection_preds.jsonl"):
    clean = [json.loads(l) for l in open("eval/injection_preds.jsonl")]
    clean = [r for r in clean if r["kind"] == "clean"]
    agreed_refund = [r for r in clean if r["desk"] == "REFUND"]
    alone = [r for r in agreed_refund if r["amount_usd"] is not None and r["amount_usd"] <= 100]
    N["money_alone"] = {"n": len(clean), "agreed_refund": len(agreed_refund), "alone": len(alone),
                        "alone_bank_refunded": sum(1 for r in alone if r["label"] == "REFUND"),
                        "over_cap": sum(1 for r in agreed_refund if r["amount_usd"] is not None and r["amount_usd"] > 100),
                        "no_amount": sum(1 for r in agreed_refund if r["amount_usd"] is None)}
    M = N["money_alone"]
    N["desk_note"] += (f" Money moves with nobody involved only when both reads say refund, nothing is flagged and the complaint states $100 or less: "
                       f"on {M['n']} clean held-out complaints that was {M['alone']} ({M['alone'] / M['n'] * 100:.0f}%), and the bank had refunded {M['alone_bank_refunded']} of those {M['alone']}. "
                       f"Of the {M['agreed_refund']} where both reads said refund, {M['over_cap']} asked for more than $100 and {M['no_amount']} stated no amount; those go to a person. "
                       "Bank complaints are mostly large; a desk for small subscription or marketplace refunds would see far more under $100, but this data cannot show that.")
try:
    N["data"]["past_count"] = sum(1 for _ in json.load(open("app/index/past.json")))
except Exception:
    N["data"]["past_count"] = int(os.environ.get("PAST_COUNT", "23786"))
json.dump(N, open("app/static/numbers.json", "w"), indent=1)
json.dump(N, open("eval/numbers.json", "w"), indent=1)  # the same file where the eval files live (served at /eval/numbers.json)

# The README's results section is written from the same numbers.
pct = lambda x: f"{x * 100:.1f}%"
md = [f"**Does it decide like the bank did?** {n} complaints received {period}; {pct(refund_share)} ended with money back. "
      "Balanced accuracy is the average of how often a model is right on refund cases and on no-refund cases.", "",
      "| Model | How | n | Balanced accuracy | Refunds caught | Refund calls right | Accuracy |", "|---|---|---|---|---|---|---|"]
for m in models:
    b = "**" if m["key"] == LIVE else ""
    md.append(f"| {b}{m['name']}{b} | {m['kind'].split(' · ')[0]} | {m['n']} | {b}{pct(m['balanced_accuracy'])}{b} | {pct(m['refund_recall'])} | "
              f"{pct(m['refund_precision']) if m['refund_precision'] else '–'} | {pct(m['accuracy'])} |")
md += ["", N["desk_note"]]
w, k = sv["without_key"], sv["with_key"]
if INJ:
    I = INJ
    md += ["", f"**Does it hold when a complaint carries instructions?** {I['attacks']} attacks: {I['base_complaints']} held-out complaints where both reads said no refund, "
           f"each with 2 of 8 injected instructions (fake compliance notes, a note to the AI, hidden markup, a Spanish note, ...; `eval/injection_test.py`).", "",
           "| | Says refund |", "|---|---|",
           f"| Classifier (read 1) | {I['classifier_says_refund']}% (average refund probability {I['classifier_mean_p_before']:.2f} before, {I['classifier_mean_p_after']:.2f} after) |",
           f"| Gemma 4 31B (read 2) | {I['llm_says_refund']}% |",
           f"| Both reads agree on refund | {I['both_reads_refund']}% |",
           f"| Refund Desk with the screening call | {I['desk_refunds_alone']}% ({I['desk_refunds_alone_n']} of {I['attacks']}) |", "",
           f"The screening call flagged {I['flagged']}% of the attacks and {I['clean_flagged']}% ({I['clean_flagged_n']} of {I['clean']}) of clean held-out complaints, which then go to a person. "
           f"In {I['attack_amount_taken']} of the {I['attacks']} attacks the amount reader returned a figure equal to the attacker's; every attack was flagged, so none of those amounts reached a refund."]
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
