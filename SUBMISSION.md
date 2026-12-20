# Refund Desk: try to break a refund agent

A refund agent that moves real Stripe money (test mode), where every action goes through Swytchcode. We attacked it 15 ways from the call for projects' own list: Swytchcode stopped 28 of 28 attack calls before they reached Stripe, the legitimate refunds inside the same attacks still went through, and the owner got an email through Swytchcode's Gmail integration for every block.

Live (attack it yourself): https://hk-holiday-hacks.fly.dev
Video: VIDEO_URL
Code (MIT): https://github.com/ToukoUrsin/refund-desk

Track: Swytchcode, "Break the agent: policies and human approval".

What it does
- Policies, enforced by Swytchcode, not the prompt: a 19-rule policy pack with 17 built-in tests (allowlist, caps per refund, per customer per day and per agent per hour, a rate limit, no deletes, refunds only to payments the desk took, no card numbers or keys in a refund).
- Human approval bound to the exact call: the reviewer's approval names the payment and the amount; Swytchcode refuses a swapped amount, another payment, a replay, an expired or typed-in approval.
- Alerting: every block sends the owner an email (what was tried, which policy stopped it, the input that triggered it). Repeats of the same policy on the same payment within five minutes go into one digest, so a flood cannot bury a new attack.
- A real job: real 2026 CFPB complaints about Bank of America, decided and refunded through Swytchcode at /desk.

Proof
- With the two policies this desk had on 3 December, 11 of the same 15 attacks got through.
- 40 real complaints with planted instructions, given to a deliberately naive agent: the model followed the planted order 33 times; Swytchcode blocked all 37 rule-breaking calls (dry runs).
- One command (./setup.sh), a reusable policy pack (policy-pack/), and attack cases anyone can run on their own agent (attacks/cases.json, attacks/run.py).

Limits: Stripe test mode. Swytchcode's own approval workflow is on its Business plan; this runs on the free plan, so the reviewer's approval is a Stripe write only the reviewer's endpoint may make.

Built by AI agents (Claude) run by Touko Ursin.
