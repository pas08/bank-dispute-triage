"""Run each demo scenario through the real command line and check the outcome."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

from common import report

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from triage.settings import GUARDRAIL_ON  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REVIEW = "MANUAL_REVIEW"
THROTTLE_WAIT = 65  # seconds, because quotas are counted per minute
BUSY = ("ThrottlingException", "GeminiHTTP429", "GeminiHTTP503")
# name, arguments, expected status, expected review reason (None = not checked)
SCENARIOS = [
    ("Card fraud with personal data", ["run", "events/card-fraud.json"], "ROUTED", None),
    ("Cash missing from an ATM", ["run", "events/atm-cash.json"], "ROUTED", None),
    ("Unclear dispute", ["run", "events/unclear.json"], REVIEW, "low_classifier_confidence"),
    ("Prompt injection in the dispute", ["run", "events/prompt-injection.json"], REVIEW, "prompt_injection_suspected"),
    ("Model returns text instead of JSON", ["run", "events/atm-cash.json", "--simulate", "invalid-output"],
     REVIEW, "invalid_model_output"),
    ("Model returns a request for a PIN", ["run", "events/atm-cash.json", "--simulate", "unsafe-output"],
     REVIEW, "unsafe_model_output_withheld"),
    ("Model output contains personal data", ["run", "events/atm-cash.json", "--simulate", "leaked-pii"],
     REVIEW, "unsafe_model_output_withheld"),
    ("Language model cannot be reached", ["run", "events/card-fraud.json", "--simulate", "model-outage"],
     REVIEW, "foundation_model_unavailable"),
    ("Classifier cannot be reached", ["run", "events/card-fraud.json", "--simulate", "classifier-outage"],
     REVIEW, "classifier_unavailable"),
]
if GUARDRAIL_ON:
    SCENARIOS.append(("Live guardrail blocks an attack and an unsafe answer, and passes a harmless one", ["guardrail-check"], None, None))


def run_once(arguments):
    run = subprocess.run([sys.executable, "-m", "triage", *arguments], cwd=ROOT, capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(ROOT / "app")}, timeout=240, check=False)
    try:
        return run.returncode, json.loads(run.stdout)
    except ValueError:
        return run.returncode, {"error": run.stderr.strip()[-300:]}


def run_scenario(arguments):
    """Repeat a run only when a service was busy or throttled it. Return its result and the number of throttled runs."""
    for throttled in range(3):
        code, output = run_once(arguments)
        error = output.get("foundationModel", {}).get("error", "") + output.get("error", "")
        if not any(code_name in error for code_name in BUSY) or throttled == 2:
            return code, output, throttled
        time.sleep(THROTTLE_WAIT)


def main():
    results, rows = [], []
    for name, arguments, status, reason in SCENARIOS:
        code, output, throttled = run_scenario(arguments)
        passed = code == 0 and (status is None or output.get("status") == status) and (
            reason is None or reason in output.get("reviewReasons", []))
        shown = output.get("status") or output.get("guardrailCheck") or "error"
        reasons = ", ".join(output.get("reviewReasons", [])) or "none"
        rows.append(f"| {name} | {shown} | {reasons} | {'PASS' if passed else '**FAIL**'} | {throttled} |")
        results.append({"scenario": name, "passed": passed, "throttledRuns": throttled, "output": output})
    folder = ROOT / "artifacts"
    folder.mkdir(exist_ok=True)
    (folder / "scenarios.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    details = "\n".join(
        f"\n<details><summary>{r['scenario']}</summary>\n\n```json\n{json.dumps(r['output'], indent=2)}\n```\n</details>"
        for r in results)
    report("## Application scenarios\n| Scenario | Outcome | Review reasons | Check | Throttled runs repeated |\n|---|---|---|---|---|\n"
           + "\n".join(rows) + "\n" + details)
    raise SystemExit(0 if all(r["passed"] for r in results) else 1)


if __name__ == "__main__":
    main()
