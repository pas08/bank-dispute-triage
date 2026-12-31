"""Score a packaged model on unseen scenarios and write evaluation.json.

This step only measures. The pipeline's condition step makes the decision.
Archive handling is adapted from the workshop's src/evaluate.py.
"""

import argparse
import json
from pathlib import Path
import tarfile

import joblib
from sklearn.metrics import confusion_matrix, f1_score, recall_score

from dataset import TEAMS, load_split


def read_member(archive, name):
    for member in archive.getmembers():
        if member.isfile() and member.name.removeprefix("./") == name:
            return archive.extractfile(member)
    raise ValueError(f"Missing {name} in model archive")


def evaluate(archive_path, data_path, minimum_score):
    with tarfile.open(archive_path, "r:gz") as archive:
        with read_member(archive, "dispute_classifier.joblib") as source:
            model = joblib.load(source)
        with read_member(archive, "model-version.txt") as source:
            version = source.read().decode().strip()

    texts, labels = load_split(data_path, "test")
    probabilities = model.predict_proba(texts)
    predictions = [str(model.classes_[row.argmax()]) for row in probabilities]
    recalls = recall_score(labels, predictions, labels=TEAMS, average=None, zero_division=0)
    confident = [i for i, row in enumerate(probabilities) if row.max() >= minimum_score]
    correct = sum(predictions[i] == labels[i] for i in confident)
    metrics = {
        "macro_f1": f1_score(labels, predictions, labels=TEAMS, average="macro", zero_division=0),
        "worst_class_recall": min(recalls),
        "accuracy": sum(p == t for p, t in zip(predictions, labels)) / len(labels),
        **{f"{team}_recall": value for team, value in zip(TEAMS, recalls)},
    }
    return {
        "modelVersion": version,
        "testDisputes": len(labels),
        "smallestTeamTestDisputes": min(labels.count(team) for team in TEAMS),
        "multiclass_classification_metrics": {k: {"value": round(float(v), 4)} for k, v in metrics.items()},
        "autoRouting": {
            "minimumScore": minimum_score,
            "coverage": round(len(confident) / len(labels), 4),
            "accuracyWhenRouted": round(correct / len(confident), 4) if confident else None,
        },
        "confusionMatrix": {
            "labels": list(TEAMS),
            "rowsAreTrueTeam": confusion_matrix(labels, predictions, labels=TEAMS).tolist(),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--minimum-score", type=float, required=True)
    args = parser.parse_args()
    report = evaluate(args.model, args.data, args.minimum_score)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
