"""Run one pipeline step on AWS Lambda, using the same code as the SageMaker jobs."""

import json
from pathlib import Path
import tarfile
import tempfile

import boto3

from evaluate import evaluate
from train import train


def _split(uri):
    bucket, _, key = uri.removeprefix("s3://").partition("/")
    return bucket, key


def handler(event, _context):
    s3 = boto3.client("s3")
    bucket, execution = event["bucket"], event["executionId"]
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        data, archive_path = folder / "disputes.csv", folder / "model.tar.gz"
        s3.download_file(*_split(event["dataUri"]), str(data))

        if event["step"] == "train":
            train(data, folder / "model", event["version"], event["profile"])
            with tarfile.open(archive_path, "w:gz") as archive:
                for file in sorted((folder / "model").iterdir()):
                    archive.add(file, file.name)
            key = f"training-output/{execution}/model.tar.gz"
            s3.upload_file(str(archive_path), bucket, key)
            return {"modelUri": f"s3://{bucket}/{key}"}

        if event["step"] == "evaluate":
            s3.download_file(*_split(event["modelUri"]), str(archive_path))
            report = evaluate(archive_path, data, float(event["minimumScore"]))
            key = f"evaluation-output/{execution}/evaluation.json"
            s3.put_object(Bucket=bucket, Key=key, Body=json.dumps(report, indent=2).encode(),
                          ContentType="application/json")
            print(json.dumps(report))
            metrics = {k: v["value"] for k, v in report["multiclass_classification_metrics"].items()}
            return {"reportUri": f"s3://{bucket}/{key}", **metrics,
                    "smallestTeamTestDisputes": float(report["smallestTeamTestDisputes"])}
    raise ValueError(f"Unknown step {event['step']!r}")
