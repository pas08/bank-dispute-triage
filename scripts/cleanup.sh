#!/usr/bin/env bash
# Delete everything this project created in AWS. Run in CloudShell after saving the evidence.
#   bash scripts/cleanup.sh endpoint   delete only the endpoint
#   bash scripts/cleanup.sh all        delete the endpoint, pipeline, registry, images and data
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source config/settings.env; set +a  # the Region
export AWS_PAGER=""
project="${PROJECT:-dispute-triage}"
scope="${1:-}"
[[ "$scope" == endpoint || "$scope" == all ]] || { echo "Usage: bash scripts/cleanup.sh endpoint|all" >&2; exit 2; }

echo "Deleting the endpoint..."
aws cloudformation delete-stack --stack-name "$project-serving"
aws cloudformation wait stack-delete-complete --stack-name "$project-serving"
[[ "$scope" == all ]] || { echo "Endpoint deleted."; exit; }

read -r -p "This deletes the model registry, images and data of $project. Type $project to continue: " answer
[[ "$answer" == "$project" ]] || { echo "Stopped."; exit 1; }
account=$(aws sts get-caller-identity --query Account --output text)
aws sagemaker delete-pipeline --pipeline-name "$project-pipeline" >/dev/null 2>&1 || echo "No pipeline to delete."
aws lambda delete-function --function-name "$project-pipeline-step" >/dev/null 2>&1 || echo "No pipeline function to delete."
for arn in $(aws sagemaker list-model-packages --model-package-group-name "$project-registry" \
    --query 'ModelPackageSummaryList[].ModelPackageArn' --output text); do
  aws sagemaker delete-model-package --model-package-name "$arn"
done
aws s3 rm "s3://$project-$account-$AWS_REGION" --recursive --quiet
aws cloudformation delete-stack --stack-name "$project-foundation"
aws cloudformation wait stack-delete-complete --stack-name "$project-foundation"
echo "Remaining endpoints in this Region (should be empty):"
aws sagemaker list-endpoints --query 'Endpoints[].EndpointName' --output text
echo "Cleanup finished. The free GitHub sign-in provider in IAM was kept."
