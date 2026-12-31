"""Region and model from config/aws.env. BEDROCK_MODEL_ID in the environment overrides the model."""

import os
from pathlib import Path

_FILE = Path(__file__).resolve().parents[2] / "config" / "aws.env"
_VALUES = dict(line.split("=", 1) for line in _FILE.read_text(encoding="utf-8").splitlines()
               if line and not line.startswith("#"))
REGION = _VALUES["AWS_REGION"]
MODEL_ID = os.environ.get("BEDROCK_MODEL_ID") or _VALUES["BEDROCK_MODEL_ID"]
MAX_TOKENS = int(_VALUES["BEDROCK_MAX_TOKENS"])
