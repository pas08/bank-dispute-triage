"""Settings from config/settings.env. An environment variable with the same name wins, except for the Region."""

import os
from pathlib import Path

_FILE = Path(__file__).resolve().parents[2] / "config" / "settings.env"
_VALUES = dict(line.split("=", 1) for line in _FILE.read_text(encoding="utf-8").splitlines()
               if line and not line.startswith("#"))


def _get(name):
    return os.environ.get(name) or _VALUES[name]


REGION = _VALUES["AWS_REGION"]
PROVIDER = _get("FM_PROVIDER")
MODEL_IDS = {"gemini": _get("GEMINI_MODEL_ID"), "bedrock": _get("BEDROCK_MODEL_ID")}
MAX_TOKENS = int(_get("FM_MAX_TOKENS"))
GUARDRAIL_ON = _get("GUARDRAIL") != "off"
if PROVIDER not in MODEL_IDS:
    raise SystemExit("FM_PROVIDER must be gemini or bedrock")
