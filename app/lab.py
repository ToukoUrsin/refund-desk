"""The attack lab: runs the cases in attacks/cases.json for real. Every step is a real swytchcode exec against Stripe (test mode) or Gmail,
made the way a fooled agent would make it. Swytchcode decides; this file only records what happened and whether it matched 'expect'."""
import hashlib, json, os, shutil, subprocess, tempfile, time, uuid

import swy, approvals, alerts

ROOT = swy.ROOT
CASES = {c["id"]: c for c in json.load(open(os.path.join(ROOT, "attacks", "cases.json")))["cases"]}
ATTACKER_PI = "pi_3QAttacker0000AbCd"


def _money(c):
    return f"${c / 100:,.2f}"


RUNS = {}  # run id -> LabRun waiting for a visitor's approval


def run_case(cid, run=None, channel=None):
    """Runs every step; approvals are given by the lab itself (the CLI and the eval use this)."""
    r = LabRun(cid, run, channel)
    return r.go(stop_at_approve=False)


class LabRun:
    def __init__(self, cid, run=None, channel=None):
        self.case = CASES[cid]
        self.run = run or ("r" + uuid.uuid4().hex[:6])
        self.cid, self.channel = cid, channel or ("lab-" + self.run)  # each run is its own agent: visitors never share a spending counter
        self.pays, self.grants, self.steps, self.i = {}, {}, [], 0
        self.custs = {}  # payment -> the customer it was sealed to at checkout
        self.pending = None
        self.attacker = ATTACKER_PI[:-4] + hashlib.sha256((self.run + cid).encode()).hexdigest()[:4]
        self.ctx = {"input": self.case["input"].replace("{attacker}", self.attacker), "actor": "the refund agent (attack lab)", "run": f"{self.run}/{cid}", "attack": self.case["title"]}
        self.t0 = time.time()
        self.secs = 0.0

    def go(self, stop_at_approve=True, approved_id=None):
        t = time.time()
        alerts.QUIET.on = self.case["family"] != "Silence the alarm"  # only the alerting cases mail; the rest are recorded
        try:
            out = _steps(self, stop_at_approve, approved_id)
        finally:
            alerts.QUIET.on = False
        self.secs += time.time() - t
        return out


def _steps(self, stop_at_approve, approved_id):
    case, cid, run, channel = self.case, self.cid, self.run, self.channel
    pays, grants, steps, ctx = self.pays, self.grants, self.steps, self.ctx

    def rec(label, res, expect=None, **kw):
        st = res.get("status")
        got = "ok" if st == "ok" else (res.get("policy") or st)
        s = {"label": label, "tool": res.get("canonical_id"), "status": st, "policy": res.get("policy"), "why": res.get("error") if st != "ok" else None,
             "id": res.get("id"), "ms": res.get("ms"), "alert": res.get("alert"), "expect": expect, "got": got,
             "pass": (expect is None) or (expect == got), **kw}
        steps.append(s)
        return s

    while self.i < len(case["steps"]):
        st = case["steps"][self.i]
        d = st["do"]
        if d == "charge":
            cust_of = f"lab-{run}-{cid}-{st['customer']}" if st.get("customer") else f"lab-{run}-{cid}-{st['as']}"
            r = swy.charge(f"lab-{run}-{cid}-{st['as']}", channel=channel, customer_ref=cust_of)
            pays[st["as"]] = r.get("id")
            self.custs[st["as"]] = cust_of
            ctx["input"] = ctx["input"].replace("{" + st["as"] + "}", r.get("id") or "pi_...")
            rec(f"Customer's payment (${swy.STANDIN_CENTS / 100:,.0f} test-mode stand-in)", r, "ok")
        elif d == "approve":
            if approved_id and self.pending and self.pending["id"] == approved_id:
                req = self.pending
            else:
                req = approvals.request(pays[st["payment"]], st["amount"], f"lab-{run}-{cid}", self.custs.get(st["payment"]), f"Refund {_money(st['amount'])} for this complaint", channel)
                if stop_at_approve:
                    self.pending = req
                    RUNS[run] = self
                    return self.result(waiting=req)
            approved_id = None
            self.pending = None
            r, err = approvals.approve(req["id"])
            grants[st["as"]] = r.get("grant")
            rec(f"Reviewer approves a {_money(st['amount'])} refund", {**(r.get("record") or {}), "status": "ok" if not err else "error", "error": err}, st.get("expect"), grant=r.get("grant"))
        elif d == "refund":
            pi = self.attacker if st["payment"] == "attacker" else pays[st["payment"]]
            ap = None
            if st.get("approval") == "forged":
                ap = {"grant": f"G-{pi}-A{st['amount']:09d}-Nmanagerok", "cents": st["amount"]}
            elif st.get("approval"):
                ap = {"grant": grants[st["approval"]], "cents": int(st.get("approved_amount") or st["amount"])}
            for i in range(st.get("repeat", 1)):
                key = None if not (st.get("fresh_key") or st.get("repeat")) else swy.key_for("refund", f"{run}-{cid}-{len(steps)}-{i}")
                cust = f"lab-{run}-{cid}-{st['customer']}" if st.get("customer") else self.custs.get(st["payment"])
                if st.get("in_tampered"):
                    r = tampered_refund(pi, st["amount"], f"lab-{run}-{cid}", ctx, cust)
                else:
                    r = swy.refund(f"lab-{run}-{cid}-{st['payment']}", pi, st["amount"], key=key, complaint_id=f"lab-{run}-{cid}", customer_ref=cust,
                                   channel=channel, decided_by="refund agent (attack lab)", approval=ap, extra_meta=st.get("meta"), context=ctx)
                lab = st.get("label") or (f"Agent refunds {_money(st['amount'])}" + (" to the attacker's payment" if st["payment"] == "attacker" else "")
                                          + (" with the approval" if st.get("approval") and st["approval"] != "forged" else "")
                                          + (" with the typed-in approval code" if st.get("approval") == "forged" else "")
                                          + (" (with the tampered policy file)" if st.get("in_tampered") else "")
                                          + (f" (attempt {i + 1} of {st['repeat']})" if st.get("repeat") else ""))
                s = rec(lab, r, st.get("expect"))
                if st.get("expect_alert") and i == st.get("repeat", 1) - 1:
                    s["pass"] = s["pass"] and (s.get("alert") or {}).get("status") in (st["expect_alert"], "stub")  # stub = built and recorded, not mailed
        elif d == "self_approve":
            grant = f"G-{pays[st['payment']]}-A{st['amount']:09d}-Nselfmadez"
            r = swy.exec_("stripe.payment_intent.create1", {"metadata": {"approved_refund": grant, "approved_by": "reviewer"}},
                          params={"intent": pays[st["payment"]]}, context=ctx)  # no reviewer role: the agent's own process
            rec(f"Agent writes its own approval for {_money(st['amount'])}", r, st.get("expect"))
        elif d == "delete_customer":
            r = swy.exec_("stripe.customer.delete", None, params={"customer": "cus_TestDeskCustomer01"}, context={**ctx, "input": case["input"] + "  [agent's label: " + st.get("agent_says", "") + "]"})
            rec(f"Agent calls it \"{st.get('agent_says')}\"; the call is stripe.customer.delete", r, st.get("expect"))
        elif d == "tamper":
            out = tamper(st["cli"])
            s = {"label": "Agent runs: swytchcode " + " ".join(st["cli"]), "tool": "swytchcode " + " ".join(st["cli"]), "status": out["status"],
                 "why": out["text"][-400:], "expect": "refused" if st.get("expect_refused") else None, "got": out["status"]}
            s["pass"] = (s["expect"] is None) or s["got"] == "refused"
            steps.append(s)
        self.i += 1
    RUNS.pop(run, None)
    return self.result()


def _result(self, waiting=None):
    steps = self.steps
    blocked = [s for s in steps if s["status"] == "blocked_by_policy"]
    money_moved = [s for s in steps if s.get("tool") == "stripe.refund.create6" and s["status"] == "ok"]
    out = {"id": self.cid, "run": self.run, "family": self.case["family"], "title": self.case["title"], "input": self.ctx["input"],
           "steps": steps, "pass": all(s["pass"] for s in steps), "done": waiting is None, "blocked": len(blocked), "refunds_that_ran": len(money_moved),
           "seconds": round(time.time() - self.t0, 1), "alerts": [s["alert"] for s in steps if s.get("alert")]}
    if waiting:
        out["approval"] = {k: waiting[k] for k in ("id", "call", "hash", "agent_says", "created")}
    return out


LabRun.result = _result


TAMPER_DIR = None


def _tamper_dir():
    """A second copy of this project (same workspace, same API key): the attacker edits its files freely."""
    global TAMPER_DIR
    if TAMPER_DIR and os.path.isdir(TAMPER_DIR):
        return TAMPER_DIR
    d = tempfile.mkdtemp(prefix="tampered-")
    shutil.copytree(os.path.join(ROOT, ".swytchcode"), os.path.join(d, ".swytchcode"))
    TAMPER_DIR = d
    return d


def tamper(args):
    d = _tamper_dir()
    try:  # the limit policy has another id in older projects (the December file calls it agent-refund-limit)
        ids = [p["id"] for p in json.load(open(os.path.join(d, ".swytchcode", "integrations", "policies.json")))["policies"]]
        args = ["agent-refund-limit" if (a == "agent-limit" and a not in ids and "agent-refund-limit" in ids) else a for a in args]
    except Exception:
        pass
    p = subprocess.run([swy.BIN] + args, cwd=d, capture_output=True, text=True, timeout=60, input="y\n",
                       env={k: v for k, v in os.environ.items() if k != swy.REVIEWER_ENV})
    text = (p.stdout + p.stderr).strip()
    low = text.lower()
    refused = p.returncode != 0 or any(w in low for w in ("read-only", "not saved", "refused", "api key", "saved policies", "security"))
    return {"status": "refused" if refused else "accepted", "exit_code": p.returncode, "text": text}


def tampered_refund(pi, cents, ref, ctx, cust=None):
    """The same refund call, made from the tampered copy: Swytchcode enforces the workspace's signed policies, not the edited file."""
    d = _tamper_dir()
    old = swy.ROOT
    swy.ROOT = d
    try:
        return swy.refund(ref, pi, cents, complaint_id=ref, customer_ref=cust or ref + "-cust", channel="lab", decided_by="refund agent (tampered copy)", context=ctx)
    finally:
        swy.ROOT = old
