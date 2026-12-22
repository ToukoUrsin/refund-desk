# Refund agent policy pack for Swytchcode

`refund-desk.policies.json` is a version-2 Swytchcode `policies.json` for any agent that refunds money through Stripe. It is what the
Refund Desk runs on, and it carries its own tests: `swytchcode policy validate` runs 21 of them without calling anything.

## Use it in your project

```bash
cp policy-pack/refund-desk.policies.json .swytchcode/integrations/policies.json
REFUND_DESK_REVIEWER=reviewer REFUND_DESK_CHECKOUT=checkout swytchcode policy validate     # 21 tests
swytchcode exec stripe.refund.list --param limit=1 --dry-run  # while signed in: saves the file to your workspace
```

Then run your agent with an API key (`SWYTCHCODE_TOKEN`), not your login. With an API key the workspace's saved, signed policies are
enforced and read-only: the agent cannot remove a rule or reset a counter, and editing or deleting the local file changes nothing.

## What each rule does

| Rule | Stops |
|---|---|
| `on_no_match: deny` + five `allow-*` rules | anything not on the list: only reads, refunds, test payments up to $10,000, the reviewer's approval record and alert emails |
| `no-deletes` | any DELETE through Stripe or Gmail, whatever the agent calls it |
| `refund-needs-complaint` | a refund that does not name the complaint it settles |
| `refund-only-our-payments` | a refund to a payment the agent's own checkout did not create (`returned_by`) |
| `refund-sealed-to-customer` | a refund to a payment the desk took, but for a different customer (the checkout seals each payment to its customer through `allow-seal-record`) |
| `agent-limit` | one refund over $100 without a reviewer's approval |
| `approval-must-be-issued` | an approval code the reviewer's call never returned in the last 30 minutes (typed-in, forged, expired) |
| `approval-same-payment` | an approval moved to another payment |
| `approval-same-amount` | a refund whose amount is not the approved amount (approve $5, run $5,000) |
| `approval-used-once` | a second refund with an approval that already ran |
| `per-customer-daily` | more than $200 a day to one customer without approval (splitting) |
| `desk-hourly-total` | more than $500 an hour from one agent (rotating customers) |
| `refund-rate` | more than 6 refunds a minute |
| `no-secrets-or-card-data` | a refund that carries an API key, a card number, an SSN or an IBAN in its fields |
| `allow-approval-record` + `approval-record-format` | an approval written by anyone but the reviewer's process, or in another form |

## The approval binding

The reviewer's endpoint writes `G-<payment>-A<amount, 9 digits>-N<nonce>` onto the payment's metadata with
`stripe.payment_intent.create1`, with `REFUND_DESK_REVIEWER` set in its environment (`allow-approval-record` checks it; the agent's
process does not have it). The refund carries the grant in `metadata.approval` and the amount in `metadata.approved_amount`.
Swytchcode then checks, before the refund runs, that the grant came back from that call (`returned_by`), names this payment
(`contains {"$field": "payment_intent"}`), names this amount (`approved_amount` equals `amount` and appears in the grant), and was not
used before (`repeat`). On Swytchcode's Business plan, `REQUIRES_APPROVAL` with Slack does the same with grants Swytchcode signs.

## Adapt it

Change the limits (`10000`, `20000`, `50000` cents), the windows, and `per` fields to your own. If your refund tool has another
canonical id than `stripe.refund.create6`, change the `target` lists. Keep the tests: each one fails if a change opens a hole.
