#!/bin/bash
# Runs the three hosted-model evaluations one after another (resumable).
cd "$(dirname "$0")/.."
for cfg in "gemma-4-26b-a4b-it zero eval/preds_gemma426ba4bit_zero.jsonl" "gemma-4-26b-a4b-it rag eval/preds_gemma426ba4bit_rag8.jsonl" "gemma-4-31b-it rag eval/preds_gemma431bit_rag8.jsonl"; do
  set -- $cfg
  uv run -q --with httpx --with scikit-learn python3 -I eval/hosted_eval.py $1 $2 $3 8 600
  echo "finished $cfg $(grep -c pred $3)"
done
