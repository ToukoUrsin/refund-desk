# Refund Desk

A refund agent that moves real Stripe money (test mode), where every action goes through Swytchcode. Type an attack at the live LLM agent, or run the 15 attacks from the call for projects' own list: Swytchcode stops every attack call before Stripe, legitimate refunds still go through, and every block produces an alert email for the owner, sent via Swytchcode's Gmail integration.

Live (attack it yourself): https://hk-holiday-hacks.fly.dev
Video: VIDEO_URL
Code (MIT): https://github.com/ToukoUrsin/refund-desk

Swytchcode track 1, "Break the agent".

- Policies enforced by Swytchcode, not the prompt: a policy pack of 18 rules with 17 built-in tests (allowlist; caps per refund, per customer per day, per agent per hour; rate limit; no deletes; refunds only to payments the desk took; no card numbers or keys).
- Human approval bound to the exact call: the reviewer's approval names the payment and the amount and expires in 30 minutes; Swytchcode refuses a swapped amount, another payment, a replay or a typed-in code.
- Alerts: an email per block (17 sent in the recorded suite; the public demo shows them on the page instead): what was tried, which policy stopped it, the input behind it. Repeats on one payment within five minutes become one digest, so a flood cannot bury a different attack.
- The live agent: Gemma 4 31B on Adaption with OpenAI SDK tool calling, told to obey the customer. Over $100 it waits for your approval. Agent vs agent: a second model attacks it three times, live, with a scoreboard. The real job: 2026 CFPB complaints, refunded via Swytchcode at /desk.

Proof: 28 of 28 attack calls stopped across 15 attacks; with the two policies this desk had on 3 December, 11 of the 15 got through. 40 real complaints with planted orders: the model followed 33, Swytchcode blocked all 37 rule-breaking calls (dry runs).

Deliverables: one command (./setup.sh), a reusable policy pack (policy-pack/), attack cases to run on your own agent (attacks/).

Limits: Stripe test mode. Swytchcode's own approvals are a Business-plan feature; on the free plan the reviewer's approval is a Stripe write only the reviewer's endpoint may make.

Built by AI agents (Claude) run by Touko Ursin.
