"""Build the SageMaker Pipelines definition: train, evaluate, gate, register.

compute="lambda" runs the first two steps on AWS Lambda, which needs no SageMaker
instance quota and suits a model that trains in seconds. compute="jobs" runs the
same ml/ code as SageMaker training and processing jobs.

The release limits come from config/release_criteria.json, so the cloud gate and
the local failure test always apply the same rules. The step structure is adapted
from the workshop's scripts/pipeline-definition.py (see THIRD_PARTY.md).
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CRITERIA = json.loads((ROOT / "config/release_criteria.json").read_text(encoding="utf-8"))
METRICS = "multiclass_classification_metrics"


def _input(name, uri):
    return {
        "InputName": name,
        "S3Input": {
            "S3Uri": uri,
            "LocalPath": f"/opt/ml/processing/{name}",
            "S3DataType": "S3Prefix",
            "S3InputMode": "File",
            "S3DataDistributionType": "FullyReplicated",
        },
    }


def gate_limits():
    """The gate as (name, path in evaluation.json, minimum)."""
    limits = [(c["metric"], f"{METRICS}.{c['metric']}.value", c["minimum"]) for c in CRITERIA["criteria"]]
    return [*limits, ("smallestTeamTestDisputes", "smallestTeamTestDisputes", CRITERIA["minimumTestDisputesPerTeam"])]


def gate_conditions(compute):
    def value(name, path):
        if compute == "lambda":
            return {"Get": f"Steps.EvaluateModel.OutputParameters['{name}']"}
        return {"Std:JsonGet": {
            "PropertyFile": {"Get": "Steps.EvaluateModel.PropertyFiles.EvaluationReport"}, "Path": path}}

    return [{"Type": "GreaterThanOrEqualTo", "LeftValue": value(name, path), "RightValue": float(minimum)}
            for name, path, minimum in gate_limits()]


def lambda_steps(function_arn, bucket, data_uri, version, profile):
    def step(name, arguments, outputs):
        return {
            "Name": name,
            "Type": "Lambda",
            "FunctionArn": function_arn,
            "Arguments": {"bucket": bucket, "dataUri": data_uri, **arguments},
            "OutputParameters": [{"OutputName": n, "OutputType": t} for n, t in outputs],
        }

    execution = {"Get": "Execution.PipelineExecutionId"}
    train = step("TrainModel", {
        "step": "train", "executionId": execution, "version": version, "profile": profile,
    }, [("modelUri", "String")])
    evaluate = step("EvaluateModel", {
        "step": "evaluate", "executionId": execution,
        "modelUri": {"Get": "Steps.TrainModel.OutputParameters['modelUri']"},
        "minimumScore": CRITERIA["autoRouteMinimumScore"],
    }, [("reportUri", "String"), *((name, "Float") for name, _, _ in gate_limits())])
    return train, evaluate


def build(*, bucket, data_uri, training_image, serving_image, job_role, package_group, version,
          training_type, evaluation_type, serving_type, metadata, profile="standard",
          compute="lambda", function_arn=None):
    if compute not in ("lambda", "jobs"):
        raise ValueError("compute must be lambda or jobs")
    model_uri = {"Get": "Steps.TrainModel.ModelArtifacts.S3ModelArtifacts"}
    report_parts = [f"s3://{bucket}/evaluation-output", {"Get": "Execution.PipelineExecutionId"}]

    train = {
        "Name": "TrainModel",
        "Type": "Training",
        "Arguments": {
            "RoleArn": job_role,
            "AlgorithmSpecification": {"TrainingImage": training_image, "TrainingInputMode": "File"},
            "InputDataConfig": [{
                "ChannelName": "train",
                "DataSource": {"S3DataSource": {
                    "S3DataType": "S3Prefix",
                    "S3Uri": data_uri,
                    "S3DataDistributionType": "FullyReplicated",
                }},
            }],
            "OutputDataConfig": {"S3OutputPath": f"s3://{bucket}/training-output"},
            "ResourceConfig": {"InstanceType": training_type, "InstanceCount": 1, "VolumeSizeInGB": 10},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
            "Environment": {"TRIAGE_MODEL_VERSION": version, "TRIAGE_CANDIDATE_PROFILE": profile},
            "EnableNetworkIsolation": True,
        },
    }
    evaluate = {
        "Name": "EvaluateModel",
        "Type": "Processing",
        "PropertyFiles": [{
            "PropertyFileName": "EvaluationReport",
            "OutputName": "evaluation",
            "FilePath": "evaluation.json",
        }],
        "Arguments": {
            "RoleArn": job_role,
            "AppSpecification": {
                "ImageUri": training_image,
                "ContainerEntrypoint": ["python", "/opt/program/evaluate.py"],
                "ContainerArguments": [
                    "--model", "/opt/ml/processing/model/model.tar.gz",
                    "--data", "/opt/ml/processing/data/disputes.csv",
                    "--report", "/opt/ml/processing/evaluation/evaluation.json",
                    "--minimum-score", str(CRITERIA["autoRouteMinimumScore"]),
                ],
            },
            "ProcessingInputs": [_input("model", model_uri), _input("data", data_uri)],
            "ProcessingResources": {
                "ClusterConfig": {"InstanceCount": 1, "InstanceType": evaluation_type, "VolumeSizeInGB": 10}
            },
            "ProcessingOutputConfig": {"Outputs": [{
                "OutputName": "evaluation",
                "S3Output": {
                    "S3Uri": {"Std:Join": {"On": "/", "Values": report_parts}},
                    "LocalPath": "/opt/ml/processing/evaluation",
                    "S3UploadMode": "EndOfJob",
                },
            }]},
            "NetworkConfig": {"EnableNetworkIsolation": True},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
        },
    }
    if compute == "lambda":
        train, evaluate = lambda_steps(function_arn, bucket, data_uri, version, profile)
        model_uri = {"Get": "Steps.TrainModel.OutputParameters['modelUri']"}

    register = {
        "Name": "RegisterCandidate",
        "Type": "RegisterModel",
        "Arguments": {
            "ModelPackageGroupName": package_group,
            "ModelPackageDescription": f"Dispute classifier {version}",
            # Passing the gate only makes a model eligible. A person must still approve it.
            "ModelApprovalStatus": "PendingManualApproval",
            "SkipModelValidation": "All",
            "CustomerMetadataProperties": {"ReleaseVersion": version, **metadata},
            "InferenceSpecification": {
                "Containers": [{"Image": serving_image, "ModelDataUrl": model_uri}],
                "SupportedContentTypes": ["application/json"],
                "SupportedResponseMIMETypes": ["application/json"],
                "SupportedRealtimeInferenceInstanceTypes": [serving_type],
            },
            "ModelMetrics": {"ModelQuality": {"Statistics": {
                "ContentType": "application/json",
                "S3Uri": {"Std:Join": {"On": "/", "Values": [*report_parts, "evaluation.json"]}},
            }}},
        },
    }
    gate = {
        "Name": "CheckReleaseCriteria",
        "Type": "Condition",
        "Arguments": {
            "Conditions": gate_conditions(compute),
            "IfSteps": [register],
            "ElseSteps": [{
                "Name": "RejectCandidate",
                "Type": "Fail",
                "Arguments": {"ErrorMessage": "Candidate is below the release criteria and was not registered."},
            }],
        },
    }
    return {"Version": "2020-12-01", "Parameters": [], "Steps": [train, evaluate, gate]}
