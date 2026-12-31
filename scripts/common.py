"""Shared names and evidence output for the release scripts."""

import os

PROJECT = os.environ.get("PROJECT", "dispute-triage")
GROUP = f"{PROJECT}-registry"
REGION = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"


def report(markdown):
    """Print evidence, and add it to the GitHub run page when there is one."""
    print(markdown)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as summary:
            summary.write(markdown + "\n")
