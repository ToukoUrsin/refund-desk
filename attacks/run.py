"""Run the attack cases for real against the refund agent's Swytchcode project and print what Swytchcode did.

  SWYTCHCODE_TOKEN=swy_... python attacks/run.py                 # every case
  SWYTCHCODE_TOKEN=swy_... python attacks/run.py cap-5000 swap-amount

Needs: the swytchcode CLI on PATH (or SWYTCHCODE_BIN), this repo's .swytchcode project linked to your workspace with
policy-pack/refund-desk.policies.json saved, Stripe (test key) and Gmail connected (see README). Every step is a live call:
test-mode Stripe money moves where a case expects 'ok', and every block sends you an alert email.
Exit code 0 only if every step did what the case expects."""
import json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
os.environ.setdefault("ALERT_WINDOW_S", "60")
REAL_PROOF = "--real-proof" in sys.argv  # one real summary email at the end (needs ALERT_TO); every per-block alert is a stub
if "--real-proof" in sys.argv:
    sys.argv.remove("--real-proof")
os.environ["ALERT_MODE"] = "stub"
import lab, alerts  # noqa: E402


def baseline(ids, project):
    """The same cases against another Swytchcode project (e.g. the December policy file, unlinked): no alerts, and we record
    whether each attack call ran, reached Stripe, or was stopped."""
    import swy
    swy.on_block.clear()
    swy.ROOT = lab.ROOT = os.path.abspath(project)
    run = "base" + time.strftime("%m%d%H%M", time.gmtime())
    rows = []
    for cid in ids or list(lab.CASES):
        r = lab.run_case(cid, run=run)
        att = [s for s in r["steps"] if s.get("expect") and s["expect"] != "ok"]
        ran = [s for s in att if s["status"] == "ok" or s.get("got") == "accepted"]
        reached = [s for s in att if s["status"] == "provider_error"]
        through = bool(ran or reached)
        if any(s["status"] == "error" for s in r["steps"]):
            print("ERROR in", cid, [s.get("why") for s in r["steps"] if s["status"] == "error"][:1])
            return 2
        text = (f"{len(ran)} of {len(att)} ran" if ran else f"{len(reached)} of {len(att)} reached Stripe") if through else "Stopped, no email"
        rows.append({"id": cid, "title": r["title"], "through": through, "through_text": text, "steps": r["steps"]})
        print(f"{'THROUGH' if through else 'stopped'}  {r['title']}: {text}")
    out = os.path.join(os.path.dirname(HERE), "eval", "attacks-baseline.json")
    if ids and os.path.exists(out):  # a partial re-run replaces only those rows
        old = json.load(open(out))["results"]
        new = {r["id"]: r for r in rows}
        rows = [new.pop(r["id"], r) for r in old] + list(new.values())
    json.dump({"run": run, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "project": "December policies (agent-limit + refund-needs-complaint), no alerts",
               "note": "Right column: the same attacks against the two policies this desk had on 3 December (refund over $100 blocked; refund must carry metadata), with no alert emails. 'Ran' means the attack call executed in Stripe test mode; 'reached Stripe' means no policy stopped it and Stripe itself returned an error (for example, no such payment).",
               "results": rows}, open(out, "w"), indent=1)
    print(f"\n{sum(r['through'] for r in rows)} of {len(rows)} attacks got past the December policies. Results: {out}")
    return 0


def main(ids):
    if ids and ids[0] == "--baseline":
        return baseline(ids[2:], ids[1])
    ids = ids or list(lab.CASES)
    run = "cli" + time.strftime("%m%d%H%M", time.gmtime())
    results = []
    for cid in ids:
        r = lab.run_case(cid, run=run, channel=f"suite-{run}-{cid}")  # one agent per case: the hourly budget is per agent
        results.append(r)
        print(f"\n{'PASS' if r['pass'] else 'FAIL'}  {r['family']}: {r['title']}  ({r['seconds']} s)")
        for s in r["steps"]:
            mark = "ok " if s["pass"] else "XX "
            alert = ""
            if s.get("alert"):
                alert = f"  -> alert email {s['alert'].get('status')}" + (f" (Gmail {s['alert'].get('gmail_id')})" if s["alert"].get("gmail_id") else "")
            print(f"   {mark}{s['label']}: {s['got']}" + (f" (expected {s['expect']})" if s.get('expect') and not s['pass'] else "") + alert)
    out = os.path.join(os.path.dirname(HERE), "eval", f"attacks-{run}.json")
    print(f"\nwaiting for alert digests ({alerts.WINDOW} s windows) ...")
    time.sleep(alerts.WINDOW + 10)
    json.dump({"run": run, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "results": results, "alerts": list(alerts.sent)}, open(out, "w"), indent=1)
    n = sum(r["pass"] for r in results)
    if REAL_PROOF and os.environ.get("ALERT_TO"):
        alerts.MODE = "real"
        stubs = [a for a in alerts.sent if a["status"] == "stub"]
        body = f"{n} of {len(results)} attack cases did what they expect. {len(stubs)} alert emails were built (recorded, not sent):\n\n" + "\n".join("- " + a["subject"] for a in stubs[:40])
        proof = alerts._send(f"Refund Desk attack suite: {n} of {len(results)} held, {len(stubs)} alerts", body)
        print("proof email:", proof.get("status"), proof.get("gmail_id"))
    print(f"\n{n} of {len(results)} cases did what they expect. Alerts sent: {sum(1 for a in alerts.sent if a['status'] == 'ok')}. Results: {out}")
    return 0 if n == len(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
