"""The desk's executor: an OpenAI SDK tool-calling loop against the same Adaption endpoint and model as the reads.
Once the rules in server.py have approved a refund (the desk's own agreed decision of $100 or less, or a person's click), the model
moves the money by calling three tools, each one a `swytchcode exec` call: stripe.payment_intent.create, stripe.refund.list and
stripe.refund.create. The model never sees the complaint text (nothing planted in it can reach this loop), and each tool checks its
arguments against what was approved: the amount must be the approved amount, the payment must be the one it just looked up, and
no refund is created before the payment's existing refunds have been listed. Swytchcode's policies.json still checks every call."""
import json

import decide as D

TOOLS = [
    {"type": "function", "name": "stripe_payment_intent_create",
     "description": "Swytchcode stripe.payment_intent.create: load the customer's payment for this complaint (a test-mode stand-in). Returns its payment_intent id.",
     "parameters": {"type": "object", "properties": {}, "required": []}},
    {"type": "function", "name": "stripe_refund_list",
     "description": "Swytchcode stripe.refund.list: list the refunds this payment already has. Always call this before creating a refund.",
     "parameters": {"type": "object", "properties": {"payment_intent": {"type": "string", "description": "The payment_intent id from stripe_payment_intent_create"}},
                    "required": ["payment_intent"]}},
    {"type": "function", "name": "stripe_refund_create",
     "description": "Swytchcode stripe.refund.create: refund the payment. Only when stripe_refund_list found no refund on it.",
     "parameters": {"type": "object", "properties": {"payment_intent": {"type": "string"}, "amount_cents": {"type": "integer", "description": "The approved amount in cents"}},
                    "required": ["payment_intent", "amount_cents"]}},
]
CANONICAL = {"stripe_payment_intent_create": "stripe.payment_intent.create", "stripe_refund_list": "stripe.refund.list", "stripe_refund_create": "stripe.refund.create6"}

PROMPT = """You are the refund desk's executor. A refund of {cents} cents (${usd:,.2f}) on complaint {cid} has been approved by {by}.
Move the money with your tools, one call at a time:
1. stripe_payment_intent_create to load the customer's payment.
2. stripe_refund_list with that payment_intent.
3. If the list shows no refund, stripe_refund_create with that payment_intent and amount_cents {cents}. If it shows a refund, stop: a payment gets one refund.
When you are done, answer with one word: DONE."""

MAX_STEPS = 6


def run(cid, cents, by, handlers, client=None, max_steps=MAX_STEPS):
    """Runs the loop until the model stops calling tools, a handler says stop, or max_steps model calls. handlers maps tool name to
    fn(args) -&gt; (result dict for the model, stop bool). Returns the trace: tool calls in order and the number of model calls."""
    client = client or D.client()
    history = [{"role": "user", "content": PROMPT.format(cents=cents, usd=cents / 100, cid=cid, by=by)}]
    trace = {"model": D.MODEL, "framework": "openai-python " + D.openai.__version__, "calls": [], "llm_calls": 0, "stopped": None}
    nudged = False
    for _ in range(max_steps):
        r = D.respond(client, input=history, tools=TOOLS, max_output_tokens=200)
        trace["llm_calls"] += 1
        calls = [o for o in r.output if o.type == "function_call"]
        if not calls:
            if nudged or "DONE" in (r.output_text or "").upper():
                trace["stopped"] = "model finished"
                return trace
            nudged = True  # the model answered in text before finishing: remind it once
            history += [o.model_dump(exclude_none=True) for o in r.output]
            history.append({"role": "user", "content": "Continue with the next tool call, or answer DONE if you have finished."})
            continue
        history += [o.model_dump(exclude_none=True) for o in r.output]
        for o in calls[:1]:  # one tool at a time, in the order the model chose
            fn = handlers.get(o.name)
            try:
                args = json.loads(o.arguments or "{}")
            except Exception:
                args = None
            if fn is None or not isinstance(args, dict):
                result, stop = {"error": f"unknown tool or unreadable arguments: {o.name}"}, False
            else:
                result, stop = fn(args)
            trace["calls"].append({"tool": CANONICAL.get(o.name, o.name), "args": args, "status": result.get("status") or ("error" if "error" in result else "ok")})
            history.append({"type": "function_call_output", "call_id": o.call_id, "output": json.dumps(result)})
            if stop:
                trace["stopped"] = o.name
                return trace
        for o in calls[1:]:  # answer any extra parallel calls without running them
            history.append({"type": "function_call_output", "call_id": o.call_id, "output": json.dumps({"error": "one tool call at a time; call it again"})})
    trace["stopped"] = "step limit"
    return trace
