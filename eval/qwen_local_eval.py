#!/usr/bin/env python3
"""Score Qwen3.5-4B base and the AutoScientist LoRA on the same 200 held-out complaints (greedy, thinking off)."""
import json, os, sys, time, torch, subprocess, contextlib
from transformers import AutoTokenizer, AutoModelForCausalLM
from peft import PeftModel
torch.set_num_threads(os.cpu_count())
os.makedirs("adapter", exist_ok=True)
subprocess.run("zstd -dc best.bin | tar xf - -C adapter", shell=True, check=True)
# The adapter was trained on the vision-language checkpoint (keys under model.language_model.*); the text-only model
# loaded here names the same layers model.*, so rename the keys or PEFT silently loads nothing.
from safetensors.torch import load_file, save_file
sd = load_file("adapter/adapter_model.safetensors")
sd = {k.replace("model.language_model.", "model."): v for k, v in sd.items()}
save_file(sd, "adapter/adapter_model.safetensors")
tok = AutoTokenizer.from_pretrained("adapter")
base = AutoModelForCausalLM.from_pretrained("Qwen/Qwen3.5-4B", torch_dtype=torch.bfloat16)
import warnings
with warnings.catch_warnings(record=True) as W:
    warnings.simplefilter("always")
    model = PeftModel.from_pretrained(base, "adapter"); model.eval()
missing = [str(w.message)[:200] for w in W if "missing adapter keys" in str(w.message)]
if missing: raise SystemExit("adapter keys did not load: " + missing[0])
print("lora modules:", sum(1 for n, _ in model.named_modules() if n.endswith("lora_A")), flush=True)
rows = [json.loads(l) for l in open("eval200.jsonl")]
def parse(t):
    t = t.strip().upper()
    return "NO_REFUND" if t.startswith("NO") else "REFUND" if t.startswith("REFUND") else None
def run(name, ctx):
    out = f"preds_{name}.jsonl"
    done = {json.loads(l)["id"] for l in open(out)} if os.path.exists(out) else set()
    with open(out, "a") as f:
        for i, r in enumerate(rows):
            if r["id"] in done: continue
            msgs = [{"role": "user", "content": r["prompt"]}]
            try:
                text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            except TypeError:
                text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
            ids = tok(text, return_tensors="pt")
            t0 = time.time()
            with torch.no_grad(), ctx():
                g = model.generate(**ids, max_new_tokens=6, do_sample=False)
            raw = tok.decode(g[0, ids["input_ids"].shape[1]:], skip_special_tokens=True)
            f.write(json.dumps({"id": r["id"], "pred": parse(raw), "raw": raw, "label": r["label"], "ms": int((time.time()-t0)*1000)}) + "\n"); f.flush()
            if i % 10 == 0: print(name, i, repr(raw[:20]), round(time.time()-t0, 1), flush=True)
for n in (sys.argv[1:] or ["tuned", "base"]):
    run("qwen35_4b_" + n, model.disable_adapter if n == "base" else contextlib.nullcontext)
print("done")
