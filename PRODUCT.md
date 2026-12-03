# Product: Refund Desk

(Inferred from the entry brief, not from an interview: no one was available to answer questions for this build. Assumptions are marked.)

- What it is: an open-source complaint desk for one bank's support team. For each incoming complaint it decides refund or no refund, drafts the reply, and executes the refund through Swytchcode so the money moves exactly once and never past policy.
- Who uses it: complaint handlers and the compliance lead at a US bank or fintech (assumption: mid-size team, high volume, regulator-facing).
- Who sees the demo: hackathon judges (Swytchcode, Adaption Labs, the host). They have about a minute; the first screen must show a real complaint, a decision and a real refund call.
- Truth rules: complaints are real public CFPB complaints about Bank of America (stand-in for the bank's own inbox). Stripe runs in test mode. Every number on screen comes from numbers.json.
- Tone: calm, exact, no hype. A tool that handles other people's money.
