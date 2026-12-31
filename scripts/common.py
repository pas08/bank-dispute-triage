"""Shared names and evidence output for the release scripts."""

import os
from pathlib import Path
import re

PROJECT = os.environ.get("PROJECT", "dispute-triage")
GROUP = f"{PROJECT}-registry"
_SETTINGS = (Path(__file__).resolve().parents[1] / "config" / "settings.env").read_text(encoding="utf-8")
REGION = re.search(r"^AWS_REGION=(\S+)$", _SETTINGS, re.M)[1]


def hide_account(text):
    """The repository is public, so leave the AWS account number out of names and paths."""
    return re.sub(r"(?<=[:-])\d{12}(?=[:-])", "<account>", text)


def report(markdown):
    """Print evidence, and add it to the GitHub run page when there is one."""
    markdown = hide_account(markdown)
    print(markdown)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as summary:
            summary.write(markdown + "\n")
