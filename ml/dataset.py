"""Load the synthetic disputes and their fixed, scenario-level split."""

import csv

TEAMS = ("atm_cash", "fees_billing", "fraud", "merchant_dispute")


def load_split(path, split):
    with open(path, newline="", encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    scenarios = {name: {r["scenario"] for r in rows if r["split"] == name} for name in ("train", "test")}
    if scenarios["train"] & scenarios["test"]:
        raise ValueError("A scenario appears in both splits, so the evaluation would leak")
    selected = [row for row in rows if row["split"] == split]
    if {row["label"] for row in selected} != set(TEAMS):
        raise ValueError(f"The {split} split must contain every team and no other label")
    return [row["text"] for row in selected], [row["label"] for row in selected]
