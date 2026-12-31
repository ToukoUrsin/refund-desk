# Refund Desk

A refund agent you can attack, for anyone about to let an agent touch their Stripe account. It moves money in Stripe test mode, and Swytchcode decides which of its calls may run.

In 2024 a tribunal made Air Canada pay for a refund rule its chatbot made up (https://globalnews.ca/news/10297307/air-canada-chatbot-error-bc-ruling/). That bot could only talk. This one can pay.

Then we attacked the rules themselves. Swytchcode's default Stripe rules hold any payment over $1,000 for a person. We got $50,000 through them in Stripe test mode: create the charge at $500, raise it, confirm it. We found four ways round, wrote rules that close them, and Swytchcode's own tests pass with ours added.

Try it: https://hk-holiday-hacks.fly.dev
The holes: https://hk-holiday-hacks.fly.dev/#raise-after-create
Video: https://youtu.be/_YDI4gDaFpE
Code (MIT): https://github.com/ToukoUrsin/refund-desk
Track: Swytchcode 1, Break the agent.

- Policies: 21 rules with 21 tests, enforced by Swytchcode and not by the prompt.
- Human approval: a grant names one payment and one amount, works once and expires in 30 minutes. Approve $5, send $5,000: blocked.
- Alerts: every block writes what was tried, which rule stopped it and the input behind it. With ALERT_TO set they go through Swytchcode's Gmail integration; the public demo shows them on the page.
- A real job: the desk reads real complaints to the US consumer bureau and refunds the clear ones up to $100.
- Attacks: 16 cases, 29 of 29 attack calls stopped. One of them broke our own rules first.
- One command to set up: ./setup.sh

Limits: Stripe test mode. Swytchcode's own approval step needs a paid plan, so approval here is a record only the reviewer's endpoint can write.

Built by AI agents (Claude) run by Touko Ursin.
