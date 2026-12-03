#!/usr/bin/env python3
"""Claude with the same evidence the open model gets: the complaint plus the 8 most similar earlier complaints and how the
bank closed them (the exact prompt in app/decide.py). Like-for-like with the Gemma 4 31B row.
  python eval/rag_claude.py claude-haiku-5-5 eval/preds_haiku55_rag8.jsonl [data/out/eval600.jsonl]"""
import json, sys, os, time, concurrent.futures as cf
import anthropic
sys.path.insert(0, "app")
import decide as D
MODEL, OUT = sys.argv[1], sys.argv[2]
SRC = sys.argv[3] if len(sys.argv) > 3 else "data/out/eval600.jsonl"
D.load()
rows = [json.loads(l) for l in open(SRC)]
done = {}
if os.path.exists(OUT):
    for l in open(OUT):
        d = json.loads(l); done[d["id"]] = d
c = anthropic.Anthropic()


def one(r):
    prompt = D.decision_prompt(r, D.neighbours(r))
    err = None
    for a in range(6):
        try:
            t = time.time()
            m = c.messages.create(model=MODEL, max_tokens=64, thinking={"type": "disabled"}, messages=[{"role": "user", "content": prompt}])
            txt = "".join(b.text for b in m.content if b.type == "text").strip().upper()
            pred = "NO_REFUND" if ("NO_REFUND" in txt or "NO REFUND" in txt) else ("REFUND" if "REFUND" in txt else None)
            if pred is None:
                raise ValueError(f"unparsed {txt[:40]}")
            return {"id": r["id"], "pred": pred, "raw": txt[:20], "label": r["label"], "ms": int((time.time() - t) * 1000)}
        except Exception as e:
            err = repr(e)[:200]; time.sleep(5 * (a + 1))
    return {"id": r["id"], "error": err, "label": r["label"]}


todo = [r for r in rows if r["id"] not in done or "error" in done[r["id"]]]
with open(OUT, "a") as f, cf.ThreadPoolExecutor(4) as ex:
    for res in ex.map(one, todo):
        f.write(json.dumps(res) + "\n"); f.flush()
print("done", len(todo))
