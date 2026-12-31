#!/usr/bin/env bash
# Local failure test: train a good and a bad model, then run both through the gate.
set -euo pipefail
cd "$(dirname "$0")/.."
python="${PYTHON:-python}"
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

run_gate() { # profile -> exit code of the gate
  local dir="$scratch/$1" code=0
  TRIAGE_MODEL_DIR="$dir/model" TRIAGE_MODEL_VERSION="local-$1" TRIAGE_CANDIDATE_PROFILE="$1" "$python" ml/train.py
  tar -czf "$dir/model.tar.gz" -C "$dir/model" .
  "$python" ml/evaluate.py --model "$dir/model.tar.gz" --data data/disputes.csv \
    --report "$dir/evaluation.json" --minimum-score 0.45 >/dev/null
  "$python" pipeline/gate.py "$dir/evaluation.json" || code=$?
  return "$code"
}

echo "=== 1. Model trained on correct labels ==="
run_gate standard
echo
echo "=== 2. Model trained on corrupted labels ==="
code=0
run_gate degraded || code=$?
if [[ "$code" != 3 ]]; then
  echo "Drill FAILED: the bad model was not rejected by the gate (exit $code)." >&2
  exit 1
fi
echo
echo "Drill passed: the good model may be registered and the bad model was rejected."
