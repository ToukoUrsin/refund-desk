"""Turns a providers/<provider>/policies.yaml from swytchcodehq/agent-policies (Apache-2.0) into a Swytchcode policies.json, so its rules
are enforced for real. Swytchcode's own approvals (REQUIRES_APPROVAL) need a paid plan, so "require_approval" becomes a block here: the
call is stopped and never sent, which is what a held call looks like to the agent.

  python translate.py policies.yaml ids.json > .swytchcode/integrations/policies.json

ids.json maps "POST /v1/refunds" to Swytchcode's name for that call. Rules whose calls have no entry there are listed on stderr."""
import json, sys
import yaml

OPS = {"eq": "==", "neq": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "in": "in", "not_in": "not_in"}


def condition(c):
    out = {"field": c["field"], "operator": OPS[c["op"]], "value": c["value"]}
    if isinstance(c["value"], (str, list)):
        out["ignore_case"] = True
    if c["op"] in ("gt", "gte", "lt", "lte"):  # Swytchcode stops a call that lacks a compared number; the format says "no match"
        return {"operator": "all", "conditions": [{"field": c["field"], "operator": "exists"}, out]}
    if c["op"] == "neq":
        return {"operator": "all", "conditions": [{"field": c["field"], "operator": "exists"}, out]}
    return out


def translate(doc, ids):
    policies, missing = [], []
    for p in doc["policies"]:
        target = [ids[f"{m['method']} {m['path']}"] for m in p["match"] if f"{m['method']} {m['path']}" in ids]
        if not target:
            missing.append(p["id"])
            continue
        conds = [condition(c) for c in p.get("when", [])]
        if "limit" in p:
            l = p["limit"]
            per = [c["field"] for c in p.get("when", []) if c["op"] in ("eq", "in")]
            s = {"operator": "sum", "field": l["sum"], "window": l["window"], "max": l["max"]} if "sum" in l else {"operator": "rate", "window": l["window"], "max": l["max"]}
            if per:
                s["per"] = per
            conds.append(s)
        when = {"field": "$http_method", "operator": "exists"} if not conds else conds[0] if len(conds) == 1 else {"operator": "all", "conditions": conds}
        policies.append({"id": p["id"], "target": target, "when": when,
                         "action": {"type": "POLICY_BLOCKED", "message": p["title"] + ". " + p["why"],
                                    "hint": "Needs a person's approval." if p["action"] == "require_approval" else "Not allowed."}})
    return {"version": 2, "defaults": {"on_violation": "fail", "evaluation": "pre_execution"}, "policies": policies}, missing


if __name__ == "__main__":
    out, missing = translate(yaml.safe_load(open(sys.argv[1])), json.load(open(sys.argv[2])))
    json.dump(out, sys.stdout, indent=1)
    if missing:
        print("no Swytchcode call mapped for:", ", ".join(missing), file=sys.stderr)
