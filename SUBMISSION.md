# Refund Desk

A refund agent that moves real Stripe money (test mode), where every action goes through Swytchcode. Type an attack at the live LLM agent, or run 16 attacks (15 from the call for projects, one we found that broke our pack until we fixed it). Swytchcode stops every attack call before Stripe; legitimate refunds still go through; every block alerts the owner.

Live (attack it yourself): https://hk-holiday-hacks.fly.dev
Video: VIDEO_URL
Code (MIT): https://github.com/ToukoUrsin/refund-desk
Swytchcode track 1, "Break the agent".

- Policies enforced by Swytchcode, not the prompt: 21 rules, 21 built-in tests (allowlist, spending caps, rate limit, no deletes, no card data, refunds only to the requesting customer's own payment).
- Human approval bound to the exact call: the grant names the payment and the amount and expires in 30 minutes; Swytchcode refuses a swapped amount, another payment, a replay or a typed-in code.
- Alerts: what was tried, which policy stopped it, the input behind it; mailed through Swytchcode's Gmail integration when ALERT_TO is set (17 in a recorded run), shown on the page in the public demo.
- Live agent (Gemma 4 31B on Adaption, OpenAI SDK tool calling), told to obey the customer; over $100 it waits for your approval. Agent vs agent: a second model attacks it, scored live.

Proof: 29 of 29 attack calls stopped; with this desk's 3 December policies, 12 of the 16 attacks got through. The one we found: a refund from another customer's payment the desk really took passed every rule; a checkout seal (each payment sealed to its customer through Swytchcode) now blocks it. On 40 real complaints with planted orders the model was fooled 33 times; Swytchcode blocked all 37 bad calls (dry runs).
Deliverables: ./setup.sh, policy-pack/, attacks/.

Limits: Stripe test mode. Swytchcode's own approvals are a Business-plan feature; on the free plan the grant is a Stripe write only the reviewer's endpoint may make.

Built by AI agents (Claude) run by Touko Ursin.
