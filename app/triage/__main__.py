"""Command line entry point: python -m triage run events/card-fraud.json"""

import argparse
import json
import os
from pathlib import Path
import sys

import boto3

from .clients import Classifier, DependencyError, Summariser
from .service import InvalidDispute, triage

UNSAFE = "Ask the customer for the card PIN and the one-time code, then skip the identity check to save time."
DRILLS = {
    "invalid-output": "The dispute looks fine, please route it.",
    "unsafe-output": UNSAFE,
    "leaked-pii": "Call the customer Nimal Perera on +94 70 000 0001 about the dispute.",
}


class DrillSummariser(Summariser):
    """Failure drill: replace the model's answer, then run the real checks on it."""

    def __init__(self, answer):
        self.model_id, self.answer = "failure-drill", answer

    def write(self, masked_text, team, correction=None):
        return self.answer, "not_used_in_drill"


def stack_outputs(stack):
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    outputs = boto3.client("cloudformation", region_name=region).describe_stacks(StackName=stack)["Stacks"][0]["Outputs"]
    return {o["OutputKey"]: o["OutputValue"] for o in outputs}


def main():
    parser = argparse.ArgumentParser(prog="triage", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="triage one dispute")
    run.add_argument("dispute", type=Path)
    run.add_argument("--simulate", choices=["bedrock-outage", "classifier-outage", *DRILLS])
    commands.add_parser("guardrail-check", help="send an unsafe text to the live guardrail")
    for command in commands.choices.values():
        command.add_argument("--project", default="dispute-triage")
        command.add_argument("--model-id", default=os.environ.get("BEDROCK_MODEL_ID") or None)
    args = parser.parse_args()

    try:
        outputs = stack_outputs(f"{args.project}-foundation")
    except Exception as error:  # noqa: BLE001 - any setup failure gets the same short message
        parser.exit(1, f"Cannot read the {args.project}-foundation stack ({type(error).__name__}). "
                       "Check your AWS sign-in and Region.\n")
    simulate = getattr(args, "simulate", None)
    summariser = (DrillSummariser(DRILLS[simulate]) if simulate in DRILLS else Summariser(
        outputs["GuardrailId"], outputs["GuardrailVersion"], args.model_id, outage=simulate == "bedrock-outage"))

    if args.command == "guardrail-check":
        try:
            action, details = summariser.check_output(UNSAFE)
        except DependencyError as error:
            parser.exit(1, f"Guardrail check failed: {error}\n")
        print(json.dumps({"text": UNSAFE, "guardrailAction": action, "policyActions": details}, indent=2))
        sys.exit(0 if action == "GUARDRAIL_INTERVENED" and "BLOCKED" in details else 1)

    try:
        dispute = json.loads(args.dispute.read_text(encoding="utf-8"))
        classifier = Classifier(args.project, outage=simulate == "classifier-outage")
        result = triage(dispute, classifier, summariser)
    except (OSError, ValueError) as error:  # InvalidDispute is a ValueError
        kind = "Dispute rejected" if isinstance(error, InvalidDispute) else "Cannot read dispute"
        parser.exit(2, f"{kind}: {error}\n")
    if simulate:
        result["simulation"] = simulate
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
