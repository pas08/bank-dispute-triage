"""Create or update the SageMaker pipeline, run it, and report the gate's decision."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
from common import GROUP, PROJECT, REGION, report  # noqa: E402
from definition import build  # noqa: E402
from gate import decide  # noqa: E402

FUNCTION = f"{PROJECT}-pipeline-step"
PIPELINE = f"{PROJECT}-pipeline"


def deploy_step_function(client, image, role):
    try:
        client.get_function(FunctionName=FUNCTION)
        client.update_function_code(FunctionName=FUNCTION, ImageUri=image)
    except client.exceptions.ResourceNotFoundException:
        client.create_function(FunctionName=FUNCTION, PackageType="Image", Code={"ImageUri": image}, Role=role,
                               Timeout=300, MemorySize=2048, Description="Pipeline train and evaluate steps")
    client.get_waiter("function_active_v2").wait(FunctionName=FUNCTION)
    client.get_waiter("function_updated_v2").wait(FunctionName=FUNCTION)
    return client.get_function(FunctionName=FUNCTION)["Configuration"]["FunctionArn"]


def upsert_pipeline(client, definition, role):
    request = dict(PipelineName=PIPELINE, PipelineDefinition=json.dumps(definition), RoleArn=role)
    try:
        client.describe_pipeline(PipelineName=PIPELINE)
    except ClientError as error:
        if error.response["Error"]["Code"] not in ("ResourceNotFound", "ValidationException"):
            raise
        client.create_pipeline(**request, ClientRequestToken=hashlib.sha256(
            f"{time.time()}".encode()).hexdigest(), PipelineDescription="Train, evaluate, gate and register")
    else:
        client.update_pipeline(**request)


def wait(client, execution, timeout=2400):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = client.describe_pipeline_execution(PipelineExecutionArn=execution)["PipelineExecutionStatus"]
        print(f"Pipeline status: {status}", flush=True)
        if status in ("Succeeded", "Failed", "Stopped"):
            return status
        time.sleep(15)
    raise SystemExit("The pipeline did not finish in time. Open it in the SageMaker console.")


def read_evaluation(s3, bucket, execution):
    key = f"evaluation-output/{execution.rsplit('/', 1)[-1]}/evaluation.json"
    try:
        return json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    except ClientError:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True)
    parser.add_argument("--profile", choices=["standard", "degraded"], default="standard")
    parser.add_argument("--compute", choices=["lambda", "jobs"], default="lambda")
    parser.add_argument("--serving-image", required=True)
    parser.add_argument("--step-image", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--job-instance", default="ml.m5.large")
    parser.add_argument("--serving-instance", default="ml.t2.medium")
    args = parser.parse_args()

    session = boto3.Session(region_name=REGION)
    s3, sagemaker = session.client("s3"), session.client("sagemaker")
    account = session.client("sts").get_caller_identity()["Account"]
    bucket = f"{PROJECT}-{account}-{REGION}"
    role = f"arn:aws:iam::{account}:role/{PROJECT}"

    data = (ROOT / "data/disputes.csv").read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    key = f"training-data/{digest}/disputes.csv"
    s3.put_object(Bucket=bucket, Key=key, Body=data)

    function = None
    if args.compute == "lambda":
        function = deploy_step_function(session.client("lambda"), args.step_image, f"{role}-jobs")
    definition = build(
        bucket=bucket, data_uri=f"s3://{bucket}/{key}", training_image=args.step_image,
        serving_image=args.serving_image, job_role=f"{role}-jobs", package_group=GROUP, version=args.release,
        training_type=args.job_instance, evaluation_type=args.job_instance, serving_type=args.serving_instance,
        metadata={"GitCommit": args.commit, "DataSha256": digest, "CandidateProfile": args.profile},
        profile=args.profile, compute=args.compute, function_arn=function)
    upsert_pipeline(sagemaker, definition, f"{role}-pipeline")
    execution = sagemaker.start_pipeline_execution(
        PipelineName=PIPELINE, PipelineExecutionDescription=f"{args.release} ({args.profile})",
    )["PipelineExecutionArn"]
    status = wait(sagemaker, execution)

    steps = sagemaker.list_pipeline_execution_steps(
        PipelineExecutionArn=execution, SortOrder="Ascending")["PipelineExecutionSteps"]
    names = {step["StepName"]: step for step in steps}
    lines = [f"## Pipeline run: {args.release} ({args.profile} candidate)", f"- Execution: `{execution}`",
             f"- Status: **{status}**", "", "| Step | Status | Detail |", "|---|---|---|"]
    for step in steps:
        detail = step.get("FailureReason") or step.get("Metadata", {}).get("Condition", {}).get("Outcome", "")
        lines.append(f"| {step['StepName']} | {step['StepStatus']} | {detail} |")
    evaluation = read_evaluation(s3, bucket, execution)
    if evaluation:
        lines += ["", "| Release check | Result | Minimum | Passed |", "|---|---|---|---|"]
        lines += [f"| {c['check']} | {c['actual']} | {c['minimum']} | {'yes' if c['passed'] else '**no**'} |"
                  for c in decide(evaluation, definition)["checks"]]

    package = names.get("RegisterCandidate", {}).get("Metadata", {}).get("RegisterModel", {}).get("Arn")
    rejected = "RejectCandidate" in names and not package
    if status == "Succeeded" and package:
        number = package.rsplit("/", 1)[-1]
        lines += ["", f"Registered as **version {number}**, status `PendingManualApproval`.",
                  f"Next, a person reviews it: `python3 scripts/releases.py approve {number}`"]
    elif rejected:
        lines += ["", "**Rejected by the release gate. Nothing was registered.**"]
    else:
        lines += ["", "**The pipeline broke before a gate decision. This is an error, not a rejection.**"]
    report("\n".join(lines))

    # A degraded drill is successful only when the gate itself rejects the candidate.
    expected = rejected if args.profile == "degraded" else status == "Succeeded" and bool(package)
    raise SystemExit(0 if expected else 1)


if __name__ == "__main__":
    main()
