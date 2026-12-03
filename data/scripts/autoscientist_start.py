#!/usr/bin/env python3
"""Upload the training rows raw to Adaption and start one AutoScientist run on Qwen 3.5 4B (LoRA)."""
import json, sys, time
from adaption import Adaption
c = Adaption()
state_path = sys.argv[1]
state = {}
ds = c.datasets.upload_file("data/out/train.jsonl", processing_mode="raw", column_mapping={"prompt": "prompt", "completion": "completion"})
state["dataset_id"] = ds.dataset_id; print("dataset", ds.dataset_id, flush=True)
for _ in range(120):
    s = c.datasets.get_status(ds.dataset_id)
    if s.status == "failed": raise SystemExit(f"ingest failed {s.error_data}")
    if s.row_count is not None: print("rows", s.row_count, flush=True); break
    time.sleep(5)
rec = c.autoscientist.recommend_hyperparams(dataset_id=ds.dataset_id, model="Qwen/Qwen3.5-4B")
state["recommended"] = rec.model_dump() if hasattr(rec, "model_dump") else str(rec)
print("rec", json.dumps(state["recommended"], default=str)[:1500], flush=True)
run = c.autoscientist.create(dataset_id=ds.dataset_id, model="Qwen/Qwen3.5-4B", max_iterations=2,
                             training_method="instruction", idempotency_key="holiday-hacks-bofa-refund-v1")
state["run"] = run.model_dump() if hasattr(run, "model_dump") else str(run)
print("run", run.id, run.status, flush=True)
json.dump(state, open(state_path, "w"), indent=1, default=str)
