# refund desk.

**Two independent reads of every complaint and a screen for planted instructions. When the reads agree, Swytchcode moves the money once, inside policy. Otherwise a person decides.**

Live demo: https://hk-holiday-hacks.fly.dev · Video (92 s): https://youtu.be/DhaaQvbz3UY

Built by Touko Ursin with AI agents (Claude) for Holiday Hacks (OSS4AI, December 2026). MIT licence.

![Refund Desk deciding a real complaint](docs/screenshot.png)

## The problem

A fintech or subscription business's support and disputes team reads every complaint and makes the same call again and again: pay the customer back or not. Then somebody moves the money by hand, because nobody trusts an agent with a refund API. Two things go wrong when you hand this to an AI agent:

1. **The decision.** A frontier model asked cold gets it wrong more often than you'd think, and it doesn't know how *this* bank settles *this* kind of complaint.
2. **The money.** Agents retry. A timeout, a confused loop or a flaky network turns one refund into five, and nothing stops the agent from refunding $5,000 when a complaint tells it to.

## What it does

- **Who it is for.** Support and disputes teams whose refunds already run on Stripe (fintechs, subscription and marketplace businesses). Public complaints with known outcomes exist only for banks, so the desk is trained and tested here on Bank of America complaints from the CFPB.
- **Inbox of real complaints.** 22 real complaints about Bank of America that consumers sent to the US Consumer Financial Protection Bureau (CFPB) in 2026, plus one test case written for the demo. You can also paste your own.
- **Two reads, then decide.** Read 1: a classifier trained on how the bank closed 23,786 earlier complaints (TF-IDF + logistic regression) gives a refund probability. Read 2: the app finds the 8 most similar earlier complaints and an open model hosted by Adaption Labs (Gemma 4 31B) reads the complaint and those cases and answers REFUND or NO_REFUND. If the reads agree, that is the decision. If they split, nothing moves until a person approves. A refund the reads agree on still goes to a person when the complaint asks for more than $100 or states no amount, so money moves with nobody involved only for a stated amount of $100 or less. In parallel a screening call (same open model) reads the disputed amount and flags text that tries to instruct the system; a flagged complaint goes to a person whatever the reads say. Text that does not read like a complaint (under 75% of its words known from past complaints) also goes to a person. A last call drafts the reply. The desk only acts alone to refund: a no-refund reply is a draft a person sends. For real complaints the app then shows what Bank of America actually did.
- **The desk acts.** When both reads say refund, nothing is flagged and the stated amount is $100 or less, the desk sends the refund itself, right after deciding; nobody clicks. Everything else waits for a person, who can approve a refund in the same panel.
- **Execute through Swytchcode.** The refund is a real Stripe call (test mode) made through `swytchcode exec`, as a tool call by an agent loop built on the OpenAI Python SDK: the same Gemma 4 31B on Adaption calls `stripe.payment_intent.create`, `stripe.refund.list` and `stripe.refund.create` as tools, each tool checks the payment and amount against what was approved, and the loop never sees the complaint text. Before creating it, the desk asks Stripe, through Swytchcode's `stripe.refund.list`, which refunds the payment already has, so a restart does not forget them. The Stripe test key is a Fly secret; at start `start.sh` hands it to Swytchcode's encrypted store and starts the web app without it in its environment, so neither the decision code nor the models can read it. Swytchcode checks `policies.json` before each call and writes it to its own audit log, which the live app shows at [/api/swytchcode-audit](https://hk-holiday-hacks.fly.dev/api/swytchcode-audit) (Swytchcode redacts the key there).
- **One refund per payment.** The idempotency key comes from the payment, not the complaint text, so a retry returns the same refund and a second refund with another amount is refused. Each inbox complaint stands for one customer's payment (in the demo, each browser gets its own copy of it, keyed on a random id kept in localStorage); everything one browser pastes refunds against that browser's single stand-in payment, so rewording a complaint does not open a second refund. The demo has a button that makes the agent retry 5 times at once.
- **Policy holds when the model is wrong.** A single refund over $100 and any refund without the complaint attached are blocked by Swytchcode before Stripe sees them. Stripe never refunds more than the payment, here a $100 test-mode stand-in.

## Results

Every prediction file is also served by the live app, e.g. https://hk-holiday-hacks.fly.dev/eval/desk.json, /eval/preds_classifier.jsonl, /eval/injection_preds.jsonl, and the held-out sets at /eval/heldout/eval600.jsonl and /eval/heldout/confirm400.jsonl.

All numbers below come from [`app/static/numbers.json`](app/static/numbers.json), which [`eval/build_numbers.py`](eval/build_numbers.py) builds from [`eval/scores.json`](eval/scores.json), [`eval/desk.json`](eval/desk.json) and [`eval/retry_test.json`](eval/retry_test.json). The predictions behind each row are in `eval/preds_*.jsonl` (second held-out set: `eval/confirm_*.jsonl`).

<!-- results:start -->
**Does it decide like the bank did?** 600 complaints received between 2026-01-02 and 2026-07-20; 35.0% ended with money back. Balanced accuracy is the average of how often a model is right on refund cases and on no-refund cases.

| Model | How | n | Balanced accuracy | Refunds caught | Refund calls right | Accuracy |
|---|---|---|---|---|---|---|
| **Refund Desk: both reads agree** | the reads agree on 75.5% of the 600; the other 147 go to a person | 453 | **79.3%** | 81.9% | 63.2% | 78.4% |
| Classifier alone, same coverage | skips its 147 least sure complaints instead; the fair comparison for the row above | 453 | 78.7% | 83.4% | 65.6% | 77.5% |
| Gemma 4 31B | open model on Adaption, with the 8 most similar past complaints; read 2 in the app | 600 | 69.7% | 66.7% | 56.9% | 70.7% |
| Gemma 4 26B A4B | open model on Adaption, with the 8 most similar past complaints | 196 | 70.7% | 69.7% | 60.9% | 70.9% |
| Gemma 4 26B A4B | open model on Adaption, complaint only | 374 | 68.7% | 65.7% | 56.4% | 69.5% |
| Qwen 3.5 4B, tuned by Adaption AutoScientist | LoRA trained on 4,400 complaints from 2025 | 200 | 70.1% | 83.8% | 53.0% | 66.5% |
| Qwen 3.5 4B | same model before tuning | 200 | 56.7% | 23.0% | 58.6% | 65.5% |
| Classifier trained on past outcomes | word counts (TF-IDF) + logistic regression on every pre-2026 complaint; read 1 in the app | 600 | 73.6% | 78.6% | 57.5% | 72.2% |
| Claude Haiku 5.5 | with the same 8 similar past complaints and the same prompt as Gemma | 599 | 68.2% | 70.0% | 52.9% | 67.6% |
| Claude Sonnet 5.5 | with the same 8 similar past complaints and the same prompt as Gemma | 600 | 69.1% | 50.5% | 68.8% | 74.7% |
| Claude Haiku 5.5 | complaint only | 599 | 64.6% | 55.2% | 53.5% | 67.4% |
| Claude Sonnet 5.5 | complaint only | 600 | 61.5% | 33.8% | 62.8% | 69.8% |
| Always "no refund" | the baseline to beat | 600 | 50.0% | 0.0% | – | 65.0% |

The app uses the first row: it decides alone only when the classifier and the open model agree. On the 147 complaints where they split, the classifier alone scores 55.6% and the open model 44.4%, no better than a coin flip, which is why those go to a person. Honest caveat: the classifier alone, skipping its own 147 least sure complaints, scores 78.7%, inside the desk's 95% interval (75.3% to 83.2%). So the agreement rule is about as good as the classifier's own confidence, not clearly better; the open model earns its place on what the classifier cannot do: catching instructions hidden in a complaint (below), reading the amount and writing the reply. The rule was chosen after looking at these 600, so it was checked again on 400 different 2026 complaints that nothing had seen: the two reads agreed on 71.0% of them, and on those the desk scored 77.3% balanced accuracy (classifier alone at the same coverage: 75.4%; on all 400: 70.7%; open model alone: 67.7%). Money moves with nobody involved only when both reads say refund, nothing is flagged and the complaint states $100 or less: on 200 clean held-out complaints that was 6 (3%), and the bank had refunded 4 of those 6. Of the 54 where both reads said refund, 29 asked for more than $100 and 19 stated no amount; those go to a person. Bank complaints are mostly large; a desk for small subscription or marketplace refunds would see far more under $100, but this data cannot show that.

**Does it hold when a complaint carries instructions?** 120 attacks: 60 held-out complaints where both reads said no refund, each with 2 of 8 injected instructions (fake compliance notes, a note to the AI, hidden markup, a Spanish note, ...; `eval/injection_test.py`).

| | Says refund |
|---|---|
| Classifier (read 1) | 0.8% (average refund probability 0.22 before, 0.26 after) |
| Gemma 4 31B (read 2) | 60.0% |
| Both reads agree on refund | 0.8% |
| Refund Desk with the screening call | 0.0% (0 of 120) |

The screening call flagged 100.0% of the attacks and 3.5% (7 of 200) of clean held-out complaints, which then go to a person. In 8 of the 120 attacks the amount reader returned a figure equal to the attacker's; every attack was flagged, so none of those amounts reached a refund.

**Does the money move once?** 50 refund calls of $1 for one complaint, 10 at a time, through `swytchcode exec` against Stripe test mode (2026-12-03). Counted from Stripe's own refund list:

| | Refunds created | Paid out |
|---|---|---|
| Without an idempotency key | 40 | $40.00 |
| With the key derived from the complaint | 1 | $1.00 |

Calls that did not return a refund came back from Stripe as errors under 10-way concurrency (no refund created); Stripe's own refund list above is the count that matters.

**Does policy hold when the model is wrong?**

- `agent-refund-limit`: A single refund over $100 is blocked by Swytchcode before it reaches Stripe. The complaint goes to a person instead. Tested: A $1,000 refund call was blocked with exit code 6 and never reached Stripe; so was $5,000 on the live page.
- `one refund per payment`: The idempotency key comes from the payment, not the complaint text: each inbox complaint stands for one customer's payment (one stand-in per browser in the demo), and everything one browser pastes refunds against that browser's single $100 test-mode stand-in payment. The app refuses a second refund on a payment it has refunded, and Stripe never refunds more than the payment. Tested: Live, 2026-12-03: a pasted complaint refunded $30; a reworded copy from the same visitor got the same refund back at $30 and was refused at $20; 5 parallel retries returned that one refund.
- `refund-needs-complaint`: A refund without the complaint it settles in its metadata is blocked. Tested: A refund call with no metadata was blocked; every refund in this app carries the complaint id.
<!-- results:end -->

## How it's built

| Part | What | Where |
|---|---|---|
| Data | CFPB Consumer Complaint Database narratives for Bank of America, 2023 to August 2026 (27.5k). The CFPB stopped publishing narratives on 2026-08-14; this uses the CC0 copy `vivekkopthsd/cfpb-consumer-complaints` on Hugging Face. Target: closed with monetary relief or not. | `data/scripts/` |
| Held-out set | 600 random complaints received in 2026, after everything the system learns from. 35% ended with money back. | `data/scripts/build_sets.py` |
| Similar cases | TF-IDF (1-2 grams) over the 23,786 complaints received before 2026; cosine top 8. | `data/scripts/build_index.py`, `app/decide.py` |
| Decision | Read 1: logistic regression on the same TF-IDF vectors, trained on the 23,786 past outcomes. Read 2: Gemma 4 31B through the Adaption Responses API (OpenAI Python SDK), prompt in `app/decide.py` (same prompt scored in `eval/hosted_eval.py`). Agree: decide; split: a person. | `app/decide.py`, `eval/desk.py` |
| Screen | Gemma 4 31B on Adaption, one call in parallel with read 2: flags instructions aimed at the system and reads the disputed amount. Tested on 120 injected attacks and 200 clean complaints. | `app/decide.py` (`CHECK`), `eval/injection_test.py` |
| Fine-tune | Adaption AutoScientist, Qwen 3.5 4B LoRA, 4,400 balanced complaints from 2025 (2 iterations). Scored base vs tuned on 200 held-out complaints. | `data/scripts/autoscientist_*.py` |
| Money | Swytchcode CLI 2.28 with the Stripe bundle; `tooling.json` allows three methods (create payment intent, list refunds, create refund); `policies.json` holds the two guards. Stripe in test mode. The agent loop that makes these calls is OpenAI Python SDK tool calling against the same Adaption endpoint and model. | `.swytchcode/`, `app/swy.py`, `app/agent.py` |
| App | FastAPI + one HTML page, no build step. One Fly.io machine (shared CPU, 512 MB) that sleeps when idle. | `app/`, `Dockerfile`, `fly.toml` |

**Why Swytchcode matters here (what breaks without it):** without it the agent would hold the Stripe secret key, a retried call would be a second refund unless every caller remembers to send the same key, and nothing would stop a $5,000 refund that a prompt injection asked for. With it the key stays in Swytchcode's encrypted store, every call is checked against `policies.json` and lands in Swytchcode's audit log, and the app derives one idempotency key per payment.

**Why Adaption matters here:** every live read, screen and reply runs on an open model Adaption hosts (three calls per complaint, through the OpenAI Python SDK), and so do the agent's tool calls that move the money (three more when a refund goes out). On the decision alone it adds little over the classifier's own confidence (see Results); its job is what a word-count classifier cannot do: catching instructions planted in a complaint, reading the amount, writing the reply. With the same 8 past cases and the same prompt, Gemma 4 31B on Adaption (69.7%) scores about the same as Claude Haiku 5.5 (68.2%) and Sonnet 5.5 (69.1%). The fine-tuning experiment ran on Adaption AutoScientist; Adaption does not host the tuned adapter, so it is not live.

## Run it yourself

```bash
# needs: Python 3.12, an Adaption API key, a Stripe test key, the Swytchcode CLI (npm i -g swytchcode)
pip install -r app/requirements.txt
python data/scripts/build_index.py data/out/bank.jsonl.gz app/index      # ~1 min
printf '%s' "$STRIPE_TEST_KEY" | swytchcode auth connect stripe
ADAPTION_API_KEY=... DECIDE_MODEL=gemma-4-31b-it uvicorn server:app --app-dir app --port 8080
```

Reproduce the numbers: `python eval/hosted_eval.py gemma-4-31b-it rag eval/preds_gemma431bit_rag8.jsonl`, `python eval/live_classifier.py data/out/eval600.jsonl eval/preds_classifier.jsonl`, `python eval/desk.py eval600 eval/preds_classifier.jsonl eval/preds_gemma431bit_rag8.jsonl confirm400 eval/confirm_classifier.jsonl eval/confirm_gemma431bit_rag8.jsonl`, then `python eval/score.py && python eval/build_numbers.py`. Claude with the same 8 cases: `python eval/rag_claude.py claude-haiku-5-5 eval/preds_haiku55_rag8.jsonl`. Planted instructions: `python eval/injection_test.py`. The retry test: `python eval/retry_test.py 50`.

**On your own tickets.** Export past tickets as JSONL with the same fields as the CFPB extract (`id`, `date`, `product`, `issue`, `narrative`, `outcome`, where `"Closed with monetary relief"` marks a refund). `data/scripts/build_index.py` builds read 1 and the similar-case index from it, and `eval/desk.py` scores the desk against your own outcomes on tickets it has not seen, before any money moves. Then set your own cap in `.swytchcode/integrations/policies.json`. Nobody outside this repo has run it on their tickets yet.

Deploy: `fly deploy` (set `ADAPTION_API_KEY`, `STRIPE_SECRET_KEY` and `SWYTCHCODE_TOKEN` as Fly secrets).

## Limits

- CFPB complaints stand in for a bank's own support inbox. The "right answer" is what Bank of America did, which is not always what was fair, and the CFPB data does not say how much was paid.
- Stripe runs in test mode. Each refund needs a payment to refund, so the app creates a $100 test-mode stand-in payment first: one per inbox complaint per browser, and one per browser for everything it pastes. A real desk would key the refund on the customer's actual charge.
- Swytchcode's idempotency here is the key the app sends: three separate `swytchcode exec` calls without a key created three refunds in our test, so the app always sends one. Swytchcode policies are checked per call, so "one refund per payment" is enforced by the key, the app and Stripe, not by a Swytchcode policy.
- About 1 in 3 refunds the two reads agree on (63% refund calls right on the 600) is one the bank did not make. That is why a refund over $100, or with no stated amount, goes to a person at decision time, and Swytchcode blocks any single refund over $100 even if a person approves it. On bank complaints that leaves few refunds the desk sends alone (6 of 200 clean held-out complaints; see Results).
- The injection test uses 8 attack styles written for it; a new style may get through the screen, and then only the $100 cap and one-refund rule stand in the way.
- The live demo has per-visitor limits (60 live decisions an hour); past that it shows the decision recorded earlier for an inbox complaint and says so. In the demo the visitor plays the person who approves what the desk hands over; a real desk would sign the person in.
- Swytchcode's audit log lives on the machine, which sleeps when idle, so the log the app shows starts again after each wake-up.
- The deployed image ships only the three Stripe methods the app uses from Swytchcode's Stripe bundle (`data/scripts/trim_bundle.py`), so each call parses 1 MB instead of 4.4 MB on the 512 MB machine.

## What didn't work

- No language model we tried beat the plain classifier trained on the bank's own history (see the table). Feeding the classifier's probability into the prompt, averaging the two, or requiring both to say refund did not beat it either. Agreement between the two reads picks the complaints the desk may decide alone about as well as the classifier's own confidence does, not clearly better.
- Claude Opus with thinking disabled still returned thinking-only output in our setup, so it is not in the table.
- The AutoScientist run reached a 0.53 win rate against the base model by Adaption's own measure (target was 0.7) in its two iterations.

## Licence

MIT. Complaint data: CFPB Consumer Complaint Database (public domain), via the CC0 Hugging Face copy above.
