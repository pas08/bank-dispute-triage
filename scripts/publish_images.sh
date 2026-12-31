#!/usr/bin/env bash
# Build and push the images, then print NAME=digest-uri lines for the launcher.
# The push options are adapted from the workshop's scripts/deploy.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${AWS_REGION:?}" "${IMAGE_TAG:?}"
project="${PROJECT:-dispute-triage}"
account=$(aws sts get-caller-identity --query Account --output text)
registry="$account.dkr.ecr.$AWS_REGION.amazonaws.com"
aws ecr get-login-password | docker login --username AWS --password-stdin "$registry" >&2

publish() { # target
  local digest
  # SageMaker and Lambda need a plain Docker manifest, without provenance attachments.
  docker buildx build --platform linux/amd64 --provenance=false --sbom=false --target "$1" \
    --tag "$registry/$project:$1-$IMAGE_TAG" --output type=registry,oci-mediatypes=false . >&2
  digest=$(aws ecr describe-images --repository-name "$project" --image-ids "imageTag=$1-$IMAGE_TAG" \
    --query 'imageDetails[0].imageDigest' --output text)
  [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "No digest for $1" >&2; return 1; }
  printf '%s@%s\n' "$registry/$project" "$digest"
}

serving=$(publish serving)
if [[ "${COMPUTE:-lambda}" == lambda ]]; then steps=$(publish pipeline-lambda); else steps=$(publish training); fi
printf 'SERVING_IMAGE=%s\nSTEP_IMAGE=%s\n' "$serving" "$steps"
