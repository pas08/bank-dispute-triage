"""Deploy one approved registry version, then verify it. Also used for rollback.

The checks are adapted from the workshop's scripts/deploy-approved.sh.
"""

import argparse
from pathlib import Path
import re
import subprocess

import boto3
from botocore.exceptions import ClientError

from common import GROUP, PROJECT, REGION, report
from verify_endpoint import verify

STACK = f"{PROJECT}-serving"
TEMPLATE = Path(__file__).resolve().parents[1] / "infra/serving.yaml"


class Blocked(SystemExit):
    pass


def approved_package(client, account, number):
    """Return the package only if it is approved and its files are the project's own."""
    arn = f"arn:aws:sagemaker:{REGION}:{account}:model-package/{GROUP}/{number}"
    try:
        package = client.describe_model_package(ModelPackageName=arn)
    except ClientError as error:
        code = error.response["Error"]["Code"]
        raise Blocked(f"Deployment blocked: cannot read version {number} in {GROUP} ({code}).") from None
    approval, status = package["ModelApprovalStatus"], package["ModelPackageStatus"]
    if approval != "Approved" or status != "Completed":
        raise Blocked(f"Deployment blocked: version {number} is {approval} and {status}. "
                      "Only an Approved and Completed version can be deployed.")
    container = package["InferenceSpecification"]["Containers"][0]
    repository = f"{account}.dkr.ecr.{REGION}.amazonaws.com/{PROJECT}"
    bucket = f"{PROJECT}-{account}-{REGION}"
    release = package.get("CustomerMetadataProperties", {}).get("ReleaseVersion", "")
    if (not re.fullmatch(re.escape(repository) + r"@sha256:[0-9a-f]{64}", container["Image"])
            or not re.fullmatch(rf"s3://{re.escape(bucket)}/training-output/.+/model\.tar\.gz", container["ModelDataUrl"])
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,60}", release)):
        raise Blocked(f"Deployment blocked: version {number} has an unexpected image, model file or release label.")
    return {"ModelPackageArn": arn, "ImageUri": container["Image"], "ModelDataUrl": container["ModelDataUrl"],
            "ReleaseVersion": release}


def live_version(client):
    try:
        stack = client.describe_stacks(StackName=STACK)["Stacks"][0]
    except ClientError:
        return None
    if stack["StackStatus"] in ("ROLLBACK_COMPLETE", "ROLLBACK_FAILED"):
        raise SystemExit(f"An earlier first deployment failed. In CloudShell run: "
                         f"aws cloudformation delete-stack --stack-name {STACK}")
    outputs = {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}
    return outputs.get("ModelPackageArn", "").rsplit("/", 1)[-1] or None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", type=int, help="registry version number")
    parser.add_argument("--mode", choices=["serverless", "realtime"], default="serverless")
    parser.add_argument("--instance", default="ml.t2.medium")
    args = parser.parse_args()
    session = boto3.Session(region_name=REGION)
    account = session.client("sts").get_caller_identity()["Account"]
    cloudformation = session.client("cloudformation")
    package = approved_package(session.client("sagemaker"), account, args.version)
    previous = live_version(cloudformation)
    report(f"## Deploy registry version {args.version} (`{package['ReleaseVersion']}`)\n"
           f"- Approval checked: **Approved**\n- Live before this run: version {previous or 'none'}")

    parameters = {**package, "Project": PROJECT, "ServingMode": args.mode, "InstanceType": args.instance}
    result = subprocess.run(
        ["aws", "cloudformation", "deploy", "--region", REGION, "--stack-name", STACK, "--template-file", str(TEMPLATE),
         "--no-fail-on-empty-changeset", "--parameter-overrides", *(f"{k}={v}" for k, v in parameters.items())],
        check=False)
    if result.returncode:
        events = cloudformation.describe_stack_events(StackName=STACK)["StackEvents"]
        reasons = [f"- {e['LogicalResourceId']}: {e.get('ResourceStatusReason', '')}" for e in events
                   if e["ResourceStatus"] in ("CREATE_FAILED", "UPDATE_FAILED")][:5]
        report("**Deployment failed. CloudFormation restores the last working version.**\n" + "\n".join(reasons))
        raise SystemExit(1)

    ok = verify(session, package)
    if previous and previous != str(args.version):
        report(f"\nRollback target: run this workflow again with version **{previous}**.")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
