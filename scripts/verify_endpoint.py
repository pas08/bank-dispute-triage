"""Prove that the endpoint serves the expected release and refuses callers without credentials."""

import json
import urllib.error
import urllib.request

import boto3
from botocore import UNSIGNED
from botocore.config import Config
from botocore.credentials import Credentials
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import ClientError

from common import PROJECT, REGION, report

SAMPLE = {"text": "The ATM did not give the cash but my account was debited"}


def invoke(client):
    response = client.invoke_endpoint(EndpointName=PROJECT, ContentType="application/json", Body=json.dumps(SAMPLE))
    return json.loads(response["Body"].read())


def refused_status(credentials=None, url=None):
    """HTTP status of a call that is unsigned, or signed with made-up credentials."""
    url = url or f"https://runtime.sagemaker.{REGION}.amazonaws.com/endpoints/{PROJECT}/invocations"
    request = AWSRequest("POST", url, data=json.dumps(SAMPLE), headers={"Content-Type": "application/json"})
    if credentials:
        SigV4Auth(credentials, "sagemaker", REGION).add_auth(request)
    try:
        call = urllib.request.Request(url, request.data.encode(), dict(request.headers))
        return urllib.request.urlopen(call, timeout=20).status
    except urllib.error.HTTPError as error:
        return error.code


def verify(session, package):
    sagemaker = session.client("sagemaker")
    endpoint = sagemaker.describe_endpoint(EndpointName=PROJECT)
    config = sagemaker.describe_endpoint_config(EndpointConfigName=endpoint["EndpointConfigName"])
    model = sagemaker.describe_model(ModelName=config["ProductionVariants"][0]["ModelName"])["PrimaryContainer"]
    result = invoke(session.client("sagemaker-runtime", config=Config(read_timeout=70)))
    fake = Credentials("AKIAIOSFODNN7EXAMPLE", "made-up-secret-for-the-negative-test")
    checks = [
        ("Endpoint is in service", endpoint["EndpointStatus"] == "InService", endpoint["EndpointStatus"]),
        ("Live image is the approved image", model["Image"] == package["ImageUri"], model["Image"].split("@")[-1][:19]),
        ("Live model file is the approved file", model["ModelDataUrl"] == package["ModelDataUrl"], "compared with registry"),
        ("Signed call returns the approved release", result.get("modelVersion") == package["ReleaseVersion"], json.dumps(result)),
    ]
    for name, credentials in (("Unsigned call is refused", None), ("Call with made-up credentials is refused", fake)):
        status = refused_status(credentials)
        checks.append((name, status == 403, f"HTTP {status}"))
    rows = "\n".join(f"| {name} | {'PASS' if ok else '**FAIL**'} | `{detail}` |" for name, ok, detail in checks)
    report(f"\n### Endpoint verification\n| Check | Result | Detail |\n|---|---|---|\n{rows}")
    return all(ok for _, ok, _ in checks)


def main():
    """Short form for the demo: one signed call and one unsigned call."""
    try:
        print("Signed call:", json.dumps(invoke(boto3.client("sagemaker-runtime", region_name=REGION))))
    except ClientError as error:
        raise SystemExit(f"Signed call failed: {error.response['Error']['Code']}") from None
    client = boto3.client("sagemaker-runtime", region_name=REGION, config=Config(signature_version=UNSIGNED))
    try:
        invoke(client)
    except ClientError as error:
        print(f"Unsigned call: refused with HTTP {error.response['ResponseMetadata']['HTTPStatusCode']} "
              f"({error.response['Error']['Code']})")
    else:
        raise SystemExit("PROBLEM: the endpoint accepted an unsigned call")


if __name__ == "__main__":
    main()
