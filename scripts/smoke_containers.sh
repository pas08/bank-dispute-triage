#!/usr/bin/env bash
# Build the images and check the serving contract. Adapted from the workshop's smoke-containers.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
container=""
cleanup() {
  [[ -z "$container" ]] || docker rm -f "$container" >/dev/null
  rm -rf -- "$scratch"
}
trap cleanup EXIT
for target in training pipeline-lambda serving; do
  docker build -q --platform linux/amd64 --target "$target" -t "dispute-triage:$target" .
done
docker run --rm --entrypoint python dispute-triage:pipeline-lambda -c "import lambda_step, awslambdaric"
mkdir "$scratch/model"
docker run --rm -v "$PWD/data:/opt/ml/input/data/train:ro" -v "$scratch/model:/opt/ml/model" \
  -e TRIAGE_MODEL_VERSION=ci dispute-triage:training train
container=$(docker run -d -p 127.0.0.1:8080:8080 -v "$scratch/model:/opt/ml/model:ro" dispute-triage:serving serve)
curl -fsS --retry 20 --retry-delay 1 --retry-all-errors http://127.0.0.1:8080/ping
result=$(curl -fsS -H 'Content-Type: application/json' -d '{"text":"No cash came out of the ATM"}' http://127.0.0.1:8080/invocations)
echo "$result"
[[ "$result" == *'"modelVersion": "ci"'* ]]
