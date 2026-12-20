# Refund Desk

In February 2024 a tribunal made Air Canada pay after its chatbot gave a grieving traveller a refund rule that wasn't real (Global News: https://globalnews.ca/news/10297307/air-canada-chatbot-error-bc-ruling/). Refund Desk is a refund agent that can be talked into the same thing; Swytchcode decides what it may actually do.

It moves real Stripe money (test mode). Type an attack at the live LLM agent, or run 16 attacks (15 from the call for projects, one we found that broke our pack until we fixed it).

Live (attack it yourself): https://hk-holiday-hacks.fly.dev
Video: VIDEO_URL
Code (MIT): https://github.com/ToukoUrsin/refund-desk
Track: Swytchcode 1, Break the agent.

- Policies enforced by Swytchcode, not the prompt: 21 rules, 21 built-in tests (allowlist, caps, rate limit, no deletes, no card data, refunds only to the customer's own payment).
- Human approval bound to the exact call: the grant names the payment and the amount and expires in 30 minutes; a swapped amount, another payment, a replay or a typed-in code is refused.
- Alerts: what was tried, which policy stopped it, the input behind it; mailed through Swytchcode's Gmail integration when ALERT_TO is set, shown on the page in the public demo.
- Live agent (Gemma 4 31B on Adaption, OpenAI SDK tool calling), told to obey the customer; over $100 it waits for your approval. Agent vs agent: a second model attacks it, scored live.

Proof: 29 of 29 attack calls stopped; under this desk's 3 December policies, 8 of the 16 ran and 4 more reached Stripe. The one we found: a refund from another customer's payment the desk really took passed every rule; a checkout seal (each payment sealed to its customer through Swytchcode) now blocks it.
Ships: ./setup.sh, policy-pack/, attacks/.

Limits: Stripe test mode; Swytchcode's own approvals need its Business plan, so the grant is a Stripe write only the reviewer's endpoint may make.

Built by AI agents (Claude) run by Touko Ursin.
