#!/usr/bin/env bash
# One-time AWS setup. Run in AWS CloudShell: bash scripts/setup_aws.sh OWNER/REPOSITORY
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$#" != 1 || ! "$1" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$ ]]; then
  echo "Usage: bash scripts/setup_aws.sh OWNER/REPOSITORY" >&2
  exit 2
fi
set -a; source config/settings.env; set +a  # the Region
export AWS_PAGER=""
project="${PROJECT:-dispute-triage}"
owner="${1%%/*}" name="${1#*/}"
account=$(aws sts get-caller-identity --query Account --output text)

# Newer GitHub repositories put numeric IDs in the OIDC subject. Trust both forms,
# for this repository's main branch only. The owner ID is fixed; only the repository ID varies.
profile=$(curl -fsS "https://api.github.com/users/$owner")
owner_id=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])' <<< "$profile")
owner=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["login"])' <<< "$profile")
subjects="repo:$owner/$name:ref:refs/heads/main,repo:$owner@$owner_id/$name@*:ref:refs/heads/main"

provider="arn:aws:iam::$account:oidc-provider/token.actions.githubusercontent.com"
if aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$provider" >/dev/null 2>&1; then
  aws iam add-client-id-to-open-id-connect-provider --open-id-connect-provider-arn "$provider" --client-id sts.amazonaws.com
else
  aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com \
    --client-id-list sts.amazonaws.com >/dev/null
fi

aws cloudformation deploy --stack-name "$project-foundation" --template-file infra/foundation.yaml \
  --capabilities CAPABILITY_NAMED_IAM --no-fail-on-empty-changeset \
  --parameter-overrides "Project=$project" "GitHubSubjects=$subjects"

printf '\nSetup finished.\nIn GitHub, add this repository variable:\n  Name:  AWS_ACCOUNT_ID\n  Value: %s\n' "$account"
