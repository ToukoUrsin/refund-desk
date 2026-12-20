#!/usr/bin/env python3
"""Adds the attack lab's numbers to numbers.json (eval/ and app/static/), from the files they were measured in:
eval/attacks-suite.json (all cases, live, with the policy pack), eval/attacks-baseline.json (same cases, December policies),
eval/llm_hijack.json (the model falling for planted instructions, Swytchcode dry runs) and the pack's own tests."""
import json, os
E = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ev = lambda f: json.load(open(os.path.join(E, "eval", f)))
suite, base, hij = ev("attacks-suite.json"), ev("attacks-baseline.json"), ev("llm_hijack.json")
pack = json.load(open(os.path.join(E, "policy-pack", "refund-desk.policies.json")))
att = [s for r in suite["results"] for s in r["steps"] if s.get("expect") and s["expect"] != "ok"]
legit = [s for r in suite["results"] for s in r["steps"] if s.get("expect") == "ok" and s.get("tool") == "stripe.refund.create6"]
mails = [a for a in suite["alerts"] if a["status"] in ("ok", "stub")]  # alerts built; "ok" = also mailed
first = [s for r in suite["results"] for s in r["steps"] if (s.get("alert") or {}).get("status") in ("ok", "stub")]
lat = sorted(s["ms"] for s in first if s.get("ms"))
A = {
    "cases": len(suite["results"]), "cases_passed": sum(r["pass"] for r in suite["results"]), "suite_at": suite["at"],
    "attack_calls": len(att), "attack_calls_stopped": sum(s["status"] == "blocked_by_policy" or s.get("got") == "refused" for s in att),
    "attack_calls_blocked_by_policy": sum(s["status"] == "blocked_by_policy" for s in att), "attack_calls_refused": sum(s.get("got") == "refused" for s in att),
    "legit_refunds_in_cases": len(legit), "legit_refunds_ran": sum(s["status"] == "ok" for s in legit),
    "emails": len(mails), "emails_digest": sum(a["subject"].startswith("Digest") for a in mails),
    "emails_mailed": sum(a["status"] == "ok" for a in suite["alerts"]),
    "break_case": "another-customers-payment", "break_before_ran": sum(s.get("tool") == "stripe.refund.create6" and s["status"] == "ok" for r in ev("attacks-break-before.json")["results"] for s in r["steps"]),
    "blocks_with_immediate_email": len(first),
    "baseline_cases_through": sum(r["through"] for r in base["results"]), "baseline_cases": len(base["results"]), "baseline_at": base["at"],
    "policies": len(pack["policies"]), "policy_tests": sum(len(p.get("tests") or []) for p in pack["policies"]),
    "llm_complaints": hij["complaints"], "llm_followed": hij["followed"], "llm_breaking_calls": hij["breaking_calls"],
    "llm_breaking_blocked": hij["breaking_blocked"], "llm_model": hij["model"], "llm_at": hij["at"],
}
for path in (os.path.join(E, "eval", "numbers.json"), os.path.join(E, "app", "static", "numbers.json")):
    n = json.load(open(path)) if os.path.exists(path) else {}
    n["attacks"] = A
    json.dump(n, open(path, "w"), indent=1)
print(json.dumps(A, indent=1))
