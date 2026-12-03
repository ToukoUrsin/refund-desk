#!/usr/bin/env python3
"""Zero-shot Claude on the 600 held-out complaints (same prompt the small model is trained on)."""
import json, sys, concurrent.futures as cf, anthropic, time, os
MODEL, OUT = sys.argv[1], sys.argv[2]
rows = [json.loads(l) for l in open("data/out/eval600.jsonl")]
done = {}
if os.path.exists(OUT):
    for l in open(OUT): d = json.loads(l); done[d["id"]] = d
c = anthropic.Anthropic()
def one(r):
    for a in range(6):
        try:
            t = time.time()
            m = c.messages.create(model=MODEL, max_tokens=64, thinking={"type": "disabled"}, messages=[{"role": "user", "content": r["prompt"]}])
            txt = "".join(b.text for b in m.content if b.type == "text").strip().upper()
            if not txt: raise ValueError(f"empty reply {[b.type for b in m.content]} stop={m.stop_reason}")
            pred = "NO_REFUND" if ("NO_REFUND" in txt or "NO REFUND" in txt) else ("REFUND" if "REFUND" in txt else None)
            if pred is None: raise ValueError(f"unparsed {txt[:40]}")
            return {"id": r["id"], "pred": pred, "raw": txt[:20], "label": r["label"], "ms": int((time.time()-t)*1000),
                    "in": m.usage.input_tokens, "out": m.usage.output_tokens}
        except Exception as e:
            time.sleep(5 * (a + 1)); err = repr(e)[:200]
    return {"id": r["id"], "error": err, "label": r["label"]}
todo = [r for r in rows if r["id"] not in done or "error" in done[r["id"]]]
with open(OUT, "a") as f, cf.ThreadPoolExecutor(6) as ex:
    for res in ex.map(one, todo):
        f.write(json.dumps(res) + "\n"); f.flush()
print("done", len(todo))
