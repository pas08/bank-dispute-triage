"""Apply the pipeline's own condition step to an evaluation report, without AWS.

This reads the conditions from the generated pipeline definition, so the local
failure test exercises the same rules and branches that SageMaker runs.

Usage: python pipeline/gate.py artifacts/evaluation.json   (exit 0 = register, 3 = reject)
"""

import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).parent))
from definition import build, gate_limits  # noqa: E402

PLACEHOLDERS = dict.fromkeys(
    ("bucket", "data_uri", "training_image", "serving_image", "job_role", "package_group", "version",
     "training_type", "evaluation_type", "serving_type", "function_arn"), "local")


def _report_path(left):
    """Translate either form of pipeline reference into a path in evaluation.json."""
    if "Std:JsonGet" in left:
        return left["Std:JsonGet"]["Path"]
    name = re.fullmatch(r"Steps\.EvaluateModel\.OutputParameters\['(\w+)'\]", left["Get"]).group(1)
    return next(path for key, path, _ in gate_limits() if key == name)


def decide(report, definition=None):
    definition = definition or build(**PLACEHOLDERS, metadata={})
    step = next(s for s in definition["Steps"] if s["Type"] == "Condition")["Arguments"]
    results = []
    for condition in step["Conditions"]:
        if condition["Type"] != "GreaterThanOrEqualTo":
            raise ValueError(f"Unsupported condition {condition['Type']}")
        path = _report_path(condition["LeftValue"])
        value = report
        for key in path.split("."):
            value = value[key]
        limit = condition["RightValue"]
        name = path.replace("multiclass_classification_metrics.", "").removesuffix(".value")
        results.append({"check": name, "actual": value, "minimum": limit, "passed": value >= limit})
    branch = "IfSteps" if all(r["passed"] for r in results) else "ElseSteps"
    return {"nextStep": step[branch][0]["Name"], "registered": branch == "IfSteps", "checks": results}


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    decision = decide(report)
    print(f"Candidate: {report['modelVersion']}")
    for check in decision["checks"]:
        print(f"  {'PASS' if check['passed'] else 'FAIL'}  {check['check']}: "
              f"{check['actual']} (minimum {check['minimum']})")
    print(f"Next pipeline step: {decision['nextStep']}")
    print("Result: " + ("REGISTER, pending manual approval" if decision["registered"] else "REJECTED, not registered"))
    raise SystemExit(0 if decision["registered"] else 3)


if __name__ == "__main__":
    main()
