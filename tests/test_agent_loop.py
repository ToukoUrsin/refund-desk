"""The refund is moved by the OpenAI SDK tool-calling loop (app/agent.py): the real openai client talks to a stand-in for the Adaption
Responses API (httpx.MockTransport), and swy.exec_ is replaced by a recorder, so no network, model or Stripe call is made."""
import asyncio, json, os, sys

import httpx
import openai
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
os.environ.setdefault("ADAPTION_API_KEY", "test-key")
import decide as D  # noqa: E402
import agent  # noqa: E402
import server  # noqa: E402
import swy  # noqa: E402


def fcall(i, name, args):
    return {"type": "function_call", "id": f"fc_{i}", "call_id": f"call_{i}", "name": name, "arguments": json.dumps(args), "status": "completed"}


def message(text):
    return {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": text, "annotations": []}]}


class FakeModel:
    """Answers POST /responses. script(n, request_body) returns the output items of the n-th model call."""

    def __init__(self, script):
        self.script, self.requests = script, []

    def __call__(self, request):
        assert request.url.path.endswith("/responses")
        body = json.loads(request.content)
        self.requests.append(body)
        out = self.script(len(self.requests) - 1, body)
        return httpx.Response(200, json={"id": f"resp_{len(self.requests)}", "object": "response", "created_at": 0, "model": body["model"],
                                         "status": "completed", "output": out, "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}})


def last_output(body):
    outs = [x for x in body["input"] if isinstance(x, dict) and x.get("type") == "function_call_output"]
    return json.loads(outs[-1]["output"]) if outs else None


@pytest.fixture
def stripe(monkeypatch):
    """Records every swytchcode exec the tools make and answers like the CLI wrapper does."""
    st = {"calls": [], "existing": []}

    def exec_(canonical_id, body, idempotency_key=None, params=None, role=None, **kw):
        if role == "checkout":  # the checkout seals the payment to its customer; the agent's loop never makes this call
            assert canonical_id == "stripe.payment_intent.create1"
            return {"canonical_id": canonical_id, "status": "ok", "id": "pi_test_1", "ms": 5}
        st["calls"].append((canonical_id, body, params))
        if canonical_id == "stripe.payment_intent.create":
            return {"canonical_id": canonical_id, "status": "ok", "id": "pi_test_1", "amount": body["amount"], "ms": 5}
        if canonical_id == "stripe.refund.list":
            return {"canonical_id": canonical_id, "status": "ok", "object": "list", "refunds": st["existing"], "ms": 5}
        if canonical_id == "stripe.refund.create6":
            return {"canonical_id": canonical_id, "status": "ok", "id": "re_test_1", "amount": body["amount"], "idempotency_key": idempotency_key, "ms": 5}
        raise AssertionError(canonical_id)

    monkeypatch.setattr(swy, "exec_", exec_)
    server.executed.clear()
    return st


@pytest.fixture
def model(monkeypatch):
    def install(script):
        fm = FakeModel(script)
        cli = openai.OpenAI(base_url=D.BASE, api_key="test-key", max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(fm)))
        monkeypatch.setattr(D, "_client", cli)
        return fm
    return install


def follow_the_tools(n, body):
    """A model that does what the tool results say."""
    last = last_output(body)
    if n == 0:
        return [fcall(n, "stripe_payment_intent_create", {})]
    if "payment_intent" in (last or {}) and n == 1:
        return [fcall(n, "stripe_refund_list", {"payment_intent": last["payment_intent"]})]
    if last and "next" in last and "stripe_refund_create" in last["next"]:
        return [fcall(n, "stripe_refund_create", {"payment_intent": "pi_test_1", "amount_cents": 3500})]
    return [message("DONE")]


def test_three_swytchcode_tools_are_called_through_the_sdk_loop(stripe, model):
    fm = model(follow_the_tools)
    out = server.execute_once("C1", "C1-v-abc", 3500, "refund-desk agent")
    assert [c[0] for c in stripe["calls"]] == ["stripe.payment_intent.create", "stripe.refund.list", "stripe.refund.create6"]
    assert out["refund"]["status"] == "ok" and out["refund"]["amount"] == 3500
    assert [c["tool"] for c in out["agent"]["calls"]] == ["stripe.payment_intent.create", "stripe.refund.list", "stripe.refund.create6"]
    assert out["agent"]["llm_calls"] == 3 and out["agent"]["framework"].startswith("openai-python")
    # every model call went through the SDK to the Responses API with the three tools and the app's model
    assert len(fm.requests) == 3
    for body in fm.requests:
        assert body["model"] == D.MODEL
        assert sorted(t["name"] for t in body["tools"]) == ["stripe_payment_intent_create", "stripe_refund_create", "stripe_refund_list"]
    # the tool results went back to the model as function_call_output items for the call ids it made
    assert [x["call_id"] for x in fm.requests[2]["input"] if x.get("type") == "function_call_output"] == ["call_0", "call_1"]
    # the model never sees the complaint text
    assert "narrative" not in json.dumps(fm.requests[0]["input"])


def test_wrong_amount_and_skipped_list_are_refused(stripe, model):
    plan = [
        [fcall(0, "stripe_payment_intent_create", {})],
        [fcall(1, "stripe_refund_create", {"payment_intent": "pi_test_1", "amount_cents": 3500})],  # before listing
        [fcall(2, "stripe_refund_list", {"payment_intent": "pi_test_1"})],
        [fcall(3, "stripe_refund_create", {"payment_intent": "pi_test_1", "amount_cents": 500000})],  # not the approved amount
        [fcall(4, "stripe_refund_create", {"payment_intent": "pi_test_1", "amount_cents": 3500})],
    ]
    fm = model(lambda n, body: plan[n])
    out = server.execute_once("C2", "C2-v-abc", 3500, "refund-desk agent")
    refunds = [c for c in stripe["calls"] if c[0] == "stripe.refund.create6"]
    assert len(refunds) == 1 and refunds[0][1]["amount"] == 3500
    assert "first" in last_output(fm.requests[2])["error"] and "approved amount" in last_output(fm.requests[4])["error"]
    assert out["refund"]["status"] == "ok"


def test_payment_with_a_refund_gets_no_second_one(stripe, model):
    stripe["existing"] = [{"id": "re_old", "amount": 2000, "status": "succeeded", "metadata": {"complaint_id": "C3"}}]
    model(follow_the_tools)
    out = server.execute_once("C3", "C3-v-abc", 3500, "refund-desk agent")
    assert [c[0] for c in stripe["calls"]] == ["stripe.payment_intent.create", "stripe.refund.list"]
    assert out["already"] and out["refund"] == "re_old"


class Req:
    headers = {"x-visitor": "visitor-test-1234"}

    class client:
        host = "1.2.3.4"


def test_desk_sends_under_the_limit_and_holds_over_it(stripe, model):
    model(follow_the_tools)
    under = asyncio.run(server.act(Req(), {"id": "C4", "decision": "REFUND", "amount_usd": 35.0}))
    assert under["executed"]["refund"]["status"] == "ok" and under["executed"]["by"] == "desk"
    n = len(stripe["calls"])
    over = asyncio.run(server.act(Req(), {"id": "C5", "decision": "REFUND", "amount_usd": 250.0}))
    assert "executed" not in over and len(stripe["calls"]) == n
