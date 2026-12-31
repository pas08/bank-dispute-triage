"""List, show, approve or reject model versions in the registry (run in CloudShell).

  python3 scripts/releases.py list
  python3 scripts/releases.py show 1
  python3 scripts/releases.py approve 1 --reason "Reviewed the metrics"
  python3 scripts/releases.py reject 1 --reason "Merchant dispute recall is too low"
"""

import argparse
import json

import boto3

from common import GROUP, REGION, hide_account


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["list", "show", "approve", "reject"])
    parser.add_argument("version", nargs="?", type=int)
    parser.add_argument("--reason", default="Reviewed the evaluation report against the release criteria")
    args = parser.parse_args()
    client = boto3.client("sagemaker", region_name=REGION)

    if args.action == "list":
        packages = client.list_model_packages(ModelPackageGroupName=GROUP, SortBy="CreationTime",
                                              SortOrder="Ascending")["ModelPackageSummaryList"]
        print(f"{'Version':<9}{'Approval':<24}Created")
        for item in packages:
            print(f"{item['ModelPackageVersion']:<9}{item['ModelApprovalStatus']:<24}{item['CreationTime']:%Y-%m-%d %H:%M}")
        return
    if not args.version:
        parser.error("give a version number")
    account = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
    arn = f"arn:aws:sagemaker:{REGION}:{account}:model-package/{GROUP}/{args.version}"
    if args.action != "show":
        status = "Approved" if args.action == "approve" else "Rejected"
        client.update_model_package(ModelPackageArn=arn, ModelApprovalStatus=status, ApprovalDescription=args.reason)
    package = client.describe_model_package(ModelPackageName=arn)
    print(hide_account(json.dumps({
        "version": args.version,
        "approval": package["ModelApprovalStatus"],
        "reason": package.get("ApprovalDescription"),
        "metadata": package.get("CustomerMetadataProperties"),
        "model": package["InferenceSpecification"]["Containers"][0].get("ModelDataUrl"),
        "evaluation": package.get("ModelMetrics", {}).get("ModelQuality", {}).get("Statistics", {}).get("S3Uri"),
    }, indent=2)))


if __name__ == "__main__":
    main()
