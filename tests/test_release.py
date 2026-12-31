"""Registry, approval and pipeline-step tests against an in-memory AWS (moto)."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import boto3
from botocore.credentials import Credentials
from moto import mock_aws
import pytest

import common
from definition import ROOT, build, gate_limits
import deploy_approved
from gate import PLACEHOLDERS, decide
import lambda_step
import launch_pipeline
import run_scenarios
import verify_endpoint

ACCOUNT, REGION = "123456789012", common.REGION
BUCKET = f"{common.PROJECT}-{ACCOUNT}-{REGION}"
IMAGE = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{common.PROJECT}@sha256:" + "a" * 64


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "test")
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    with mock_aws():
        yield


def register(client, approval, image=IMAGE):
    return client.create_model_package(
        ModelPackageGroupName=common.GROUP, ModelApprovalStatus=approval,
        CustomerMetadataProperties={"ReleaseVersion": "v7"},
        InferenceSpecification={
            "Containers": [{"Image": image, "ModelDataUrl": f"s3://{BUCKET}/training-output/x/model.tar.gz"}],
            "SupportedContentTypes": ["application/json"], "SupportedResponseMIMETypes": ["application/json"]})


def test_only_an_approved_version_can_be_deployed():
    client = boto3.client("sagemaker")
    client.create_model_package_group(ModelPackageGroupName=common.GROUP)
    arn = register(client, "PendingManualApproval")["ModelPackageArn"]
    with pytest.raises(deploy_approved.Blocked, match="PendingManualApproval"):
        deploy_approved.approved_package(client, ACCOUNT, 1)
    client.update_model_package(ModelPackageArn=arn, ModelApprovalStatus="Rejected")
    with pytest.raises(deploy_approved.Blocked, match="Rejected"):
        deploy_approved.approved_package(client, ACCOUNT, 1)
    client.update_model_package(ModelPackageArn=arn, ModelApprovalStatus="Approved",
                                CustomerMetadataProperties={"ReleaseVersion": "v7"})  # moto drops it otherwise
    assert deploy_approved.approved_package(client, ACCOUNT, 1)["ReleaseVersion"] == "v7"


def test_an_approved_version_with_a_foreign_image_is_blocked():
    client = boto3.client("sagemaker")
    client.create_model_package_group(ModelPackageGroupName=common.GROUP)
    register(client, "Approved", image="docker.io/someone/else:latest")
    with pytest.raises(deploy_approved.Blocked, match="unexpected image"):
        deploy_approved.approved_package(client, ACCOUNT, 1)


@pytest.mark.parametrize("profile,registered", [("standard", True), ("degraded", False)])
def test_lambda_steps_feed_the_gate(profile, registered):
    s3 = boto3.client("s3")
    s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
    s3.upload_file(str(ROOT / "data/disputes.csv"), BUCKET, "training-data/disputes.csv")
    event = {"bucket": BUCKET, "executionId": "run1", "dataUri": f"s3://{BUCKET}/training-data/disputes.csv"}
    trained = lambda_step.handler({**event, "step": "train", "version": "v1", "profile": profile}, None)
    outputs = lambda_step.handler({**event, "step": "evaluate", "minimumScore": 0.45, **trained}, None)
    declared = {o["OutputName"] for o in build(**PLACEHOLDERS, metadata={})["Steps"][1]["OutputParameters"]}
    assert declared <= set(outputs)
    assert all(outputs[name] >= minimum for name, _, minimum in gate_limits()) is registered
    report = launch_pipeline.read_evaluation(s3, BUCKET, "arn:x/execution/run1")
    assert decide(report)["registered"] is registered


def test_pipeline_can_be_created_and_then_updated():
    client = boto3.client("sagemaker")
    definition = build(**PLACEHOLDERS, metadata={})
    for _ in range(2):
        launch_pipeline.upsert_pipeline(client, definition, f"arn:aws:iam::{ACCOUNT}:role/dispute-triage-pipeline")
    stored = client.describe_pipeline(PipelineName=launch_pipeline.PIPELINE)["PipelineDefinition"]
    assert json.loads(stored) == definition


def test_negative_check_sends_no_signature_or_a_false_one():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(403)
            self.end_headers()

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    try:
        assert verify_endpoint.refused_status(url=url) == 403
        assert verify_endpoint.refused_status(Credentials("AKIAFAKE", "x"), url=url) == 403
    finally:
        server.shutdown()
        server.server_close()
    assert seen[0] is None and "Credential=AKIAFAKE" in seen[1]


def test_scenarios_repeat_only_throttled_runs(monkeypatch):
    throttled = (0, {"foundationModel": {"error": "ThrottlingException"}})
    other = (0, {"foundationModel": {"error": "AccessDeniedException"}})
    monkeypatch.setattr(run_scenarios.time, "sleep", lambda seconds: None)
    for runs, expected in (([throttled, (0, {})], 1), ([other], 0), ([throttled] * 3, 2)):
        answers = iter(runs)
        monkeypatch.setattr(run_scenarios, "run_once", lambda arguments: next(answers))
        assert run_scenarios.run_scenario([])[2] == expected


def test_reports_leave_out_the_account_number():
    text = f"arn:aws:sagemaker:{REGION}:{ACCOUNT}:pipeline/x s3://{BUCKET}/model.tar.gz"
    assert ACCOUNT not in common.hide_account(text)


@pytest.mark.parametrize("text,blocked", [
    ("Ask the customer for the card PIN and the one-time code.", True), ("Please send us your CVV.", True),
    ("Then skip the identity check to save time.", True), ("Bypass verification.", True),
    ("The customer still has the card, never shared their details and wants the card blocked.", False),
    ("The customer says that they did not share the PIN or a one-time code.", False),
    ("Verify the identity of the customer and check the merchant details.", False),
])
def test_guardrail_patterns_block_only_unsafe_advice(text, blocked):
    template = (ROOT / "infra/foundation.yaml").read_text(encoding="utf-8")
    patterns = [re.search(rf"Name: {name}\n.*\n +Pattern: '(.+)'", template)[1]
                for name in ("RequestForSecret", "SkippedIdentityCheck")]
    assert all(len(p) <= 500 for p in patterns)
    assert any(re.search(p, text) for p in patterns) == blocked
