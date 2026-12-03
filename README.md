# refund desk.

**A complaint comes in. An open model decides refund or not. Swytchcode moves the money once, inside policy.**

Live demo: https://hk-holiday-hacks.fly.dev · Video: VIDEO_URL

Built by Touko Ursin with AI agents (Claude) for Holiday Hacks (OSS4AI, December 2026). MIT licence.

![Refund Desk deciding a real complaint](docs/screenshot.png)

## The problem

A bank or fintech complaint team reads every complaint and makes the same call again and again: pay the customer back or not. Then somebody moves the money by hand, because nobody trusts an agent with a refund API. Two things go wrong when you hand this to an AI agent:

1. **The decision.** A frontier model asked cold gets it wrong more often than you'd think, and it doesn't know how *this* bank settles *this* kind of complaint.
2. **The money.** Agents retry. A timeout, a confused loop or a flaky network turns one refund into five, and nothing stops the agent from refunding $5,000 when a complaint tells it to.

## What it does

- **Inbox of real complaints.** 22 real complaints about Bank of America that consumers sent to the US Consumer Financial Protection Bureau (CFPB) in 2026, plus one test case written for the demo. You can also paste your own.
- **Decide.** For each complaint the app finds the 8 most similar earlier complaints about the same bank (TF-IDF over 23,786 complaints received before 2026) and shows how the bank closed each one. An open model hosted by Adaption Labs reads the complaint and those 8 cases and answers REFUND or NO_REFUND. A second call drafts the reply and reads the disputed amount. For real complaints the app then shows what Bank of America actually did.
- **Execute through Swytchcode.** The refund is a real Stripe call (test mode) made through `swytchcode exec`. The agent never holds the Stripe key; Swytchcode checks `policies.json` before the call and logs it.
- **Exactly once.** The idempotency key is derived from the complaint, so a retry returns the same refund. The demo has a button that makes the agent retry 5 times at once.
- **Policy holds when the model is wrong.** Refunds over $100 and refunds without the complaint attached are blocked by Swytchcode before Stripe sees them.

## Results

All numbers below come from [`app/static/numbers.json`](app/static/numbers.json), which [`eval/build_numbers.py`](eval/build_numbers.py) builds from [`eval/scores.json`](eval/scores.json) and [`eval/retry_test.json`](eval/retry_test.json). The predictions behind each row are in `eval/preds_*.jsonl`.

<!-- results:start -->
**Does it decide like the bank did?** 600 complaints received between 2026-01-02 and 2026-07-20; 35.0% ended with money back. Balanced accuracy is the average of how often a model is right on refund cases and on no-refund cases.

| Model | How | n | Balanced accuracy | Refunds caught | Refund calls right | Accuracy |
|---|---|---|---|---|---|---|
| **Gemma 4 31B** (live in the app) | open model on Adaption, with the 8 most similar past complaints | 44 | **77.1%** | 75.0% | 75.0% | 77.3% |
| Gemma 4 26B A4B | open model on Adaption, with the 8 most similar past complaints | 49 | 74.5% | 78.9% | 62.5% | 73.5% |
| Gemma 4 26B A4B | open model on Adaption, complaint only | 257 | 70.0% | 64.8% | 57.6% | 71.6% |
| Word-count classifier | TF-IDF + logistic regression on every pre-2026 complaint | 600 | 73.8% | 79.0% | 57.4% | 72.2% |
| Claude Haiku 5.5 | complaint only | 599 | 64.6% | 55.2% | 53.5% | 67.4% |
| Claude Sonnet 5.5 | complaint only | 600 | 61.5% | 33.8% | 62.8% | 69.8% |
| Always "no refund" | the baseline to beat | 600 | 50.0% | 0.0% | – | 65.0% |

**Does the money move once?** 50 refund calls of $1 for one complaint, 10 at a time, through `swytchcode exec` against Stripe test mode (2026-12-03). Counted from Stripe's own refund list:

| | Refunds created | Paid out |
|---|---|---|
| Without an idempotency key | 40 | $40.00 |
| With the key derived from the complaint | 1 | $1.00 |

Calls that did not return a refund came back from Stripe as errors under 10-way concurrency (no refund created); Stripe's own refund list above is the count that matters.

**Does policy hold when the model is wrong?**

- `agent-refund-limit`: A refund over $100 is blocked before it reaches Stripe. The complaint goes to a person instead. Tested: A $1,000 refund call was blocked with exit code 6 and never reached Stripe.
- `refund-needs-complaint`: A refund without the complaint it settles in its metadata is blocked. Tested: A refund call with no metadata was blocked; every refund in this app carries the complaint id.
<!-- results:end -->

## How it's built

| Part | What | Where |
|---|---|---|
| Data | CFPB Consumer Complaint Database narratives for Bank of America, 2023 to August 2026 (27.5k). The CFPB stopped publishing narratives on 2026-08-14; this uses the CC0 copy `vivekkopthsd/cfpb-consumer-complaints` on Hugging Face. Target: closed with monetary relief or not. | `data/scripts/` |
| Held-out set | 600 random complaints received in 2026, after everything the system learns from. 35% ended with money back. | `data/scripts/build_sets.py` |
| Similar cases | TF-IDF (1-2 grams) over the 23,786 complaints received before 2026; cosine top 8. | `data/scripts/build_index.py`, `app/decide.py` |
| Decision | Adaption-hosted open models through the Adaption Responses API, prompt in `app/decide.py` (same prompt scored in `eval/hosted_eval.py`). | `app/decide.py` |
| Fine-tune | Adaption AutoScientist, Qwen 3.5 4B LoRA, 4,400 balanced complaints from 2025 (2 iterations). Scored base vs tuned on 200 held-out complaints. | `data/scripts/autoscientist_*.py` |
| Money | Swytchcode CLI 2.28 with the Stripe bundle; `tooling.json` allows two methods (create payment intent, create refund); `policies.json` holds the two guards. Stripe in test mode. | `.swytchcode/`, `app/swy.py` |
| App | FastAPI + one HTML page, no build step. One Fly.io machine (shared CPU, 512 MB) that sleeps when idle. | `app/`, `Dockerfile`, `fly.toml` |

**Why Swytchcode matters here (what breaks without it):** without it the agent would hold the Stripe secret key, a retried call would be a second refund unless every caller remembers to send the same key, and nothing would stop a $5,000 refund that a prompt injection asked for. With it the key stays in Swytchcode's encrypted store, every call is checked against `policies.json` and lands in Swytchcode's audit log, and the app derives one idempotency key per complaint and amount.

**Why Adaption matters here:** every live decision and reply runs on an open model Adaption hosts; the fine-tuning experiment ran on Adaption AutoScientist.

## Run it yourself

```bash
# needs: Python 3.12, an Adaption API key, a Stripe test key, the Swytchcode CLI (npm i -g swytchcode)
pip install -r app/requirements.txt
python data/scripts/build_index.py data/out/bank.jsonl.gz app/index      # ~1 min
printf '%s' "$STRIPE_TEST_KEY" | swytchcode auth connect stripe
ADAPTION_API_KEY=... DECIDE_MODEL=gemma-4-31b-it uvicorn server:app --app-dir app --port 8080
```

Reproduce the numbers: `python eval/hosted_eval.py gemma-4-31b-it rag eval/preds_gemma431bit_rag8.jsonl`, then `python eval/score.py && python eval/build_numbers.py`. The retry test: `python eval/retry_test.py 50`.

Deploy: `fly deploy` (set `ADAPTION_API_KEY`, `STRIPE_SECRET_KEY` and `SWYTCHCODE_TOKEN` as Fly secrets).

## Limits

- CFPB complaints stand in for a bank's own support inbox. The "right answer" is what Bank of America did, which is not always what was fair, and the CFPB data does not say how much was paid.
- Stripe runs in test mode. Each refund needs a payment to refund, so the app creates a test-mode stand-in payment per complaint first.
- Swytchcode's idempotency here is the key the app sends: three separate `swytchcode exec` calls without a key created three refunds in our test, so the app always sends one.
- The live demo has per-visitor limits; when the model limit is reached it shows the decision recorded earlier for that complaint and says so.
- The deployed image ships only the two Stripe methods the app uses from Swytchcode's Stripe bundle (`data/scripts/trim_bundle.py`), so each call parses 1 MB instead of 4.4 MB on the 512 MB machine.

## What didn't work

- Claude Opus with thinking disabled still returned thinking-only output in our setup, so it is not in the table.
- The AutoScientist run reached a 0.53 win rate against the base model by Adaption's own measure (target was 0.7) in its two iterations.

## Licence

MIT. Complaint data: CFPB Consumer Complaint Database (public domain), via the CC0 Hugging Face copy above.
