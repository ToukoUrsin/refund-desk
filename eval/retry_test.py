#!/usr/bin/env python3
"""Forced-retry test: 50 refund calls for the same complaint, run 10 at a time through Swytchcode,
once without an idempotency key and once with the key Refund Desk derives from the complaint id. Stripe test mode."""
import json, sys, time, os
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import swy
N = int(sys.argv[1]) if len(sys.argv) > 1 else 50
out = {"n": N, "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
for mode in ["without_key", "with_key"]:
    cid = f"retry-test-{mode}-{int(time.time())}"
    ch = swy.charge(cid, 10000)
    assert ch["status"] == "ok", ch
    key = "" if mode == "without_key" else swy.key_for("refund", cid, 100)
    with ThreadPoolExecutor(10) as ex:
        res = list(ex.map(lambda _: swy.refund(cid, ch["id"], 100, key=key or ""), range(N)))
    ids = [r.get("id") for r in res if r.get("id")]
    out[mode] = {"payment_intent": ch["id"], "calls": N, "ok": sum(r["status"] == "ok" for r in res),
                 "distinct_refunds": len(set(ids)),
                 "errors": {m: sum(r.get("stripe_error") == m for r in res) for m in set(r.get("stripe_error") for r in res if r.get("stripe_error"))}, "refunded_usd": round(len(set(ids)) * 1.0, 2),
                 "statuses": {s: sum(r["status"] == s for r in res) for s in set(r["status"] for r in res)},
                 "median_ms": sorted(r["ms"] for r in res)[N // 2]}
    print(mode, out[mode], flush=True)
json.dump(out, open("eval/retry_test.json", "w"), indent=1)
