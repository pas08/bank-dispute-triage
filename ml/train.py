"""Train the team classifier. Runs locally and as the SageMaker training job.

Adapted from the workshop's src/train.py (see THIRD_PARTY.md).
"""

import os
from pathlib import Path
import random

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from dataset import load_split

ROOT = Path(__file__).resolve().parents[1]


def train(data_path, model_dir, version, profile="standard"):
    if profile not in ("standard", "degraded"):
        raise ValueError("profile must be standard or degraded")
    texts, labels = load_split(data_path, "train")
    if profile == "degraded":
        # Failure drill: shuffled labels simulate a corrupted labelling job.
        random.Random(7).shuffle(labels)
    model = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
        ("classifier", LogisticRegression(C=10, max_iter=1000, random_state=42)),
    ])
    model.fit(texts, labels)
    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_dir / "dispute_classifier.joblib")
    (model_dir / "model-version.txt").write_text(f"{version}\n", encoding="utf-8")
    print(f"Trained {version} ({profile}) on {len(texts)} disputes")


if __name__ == "__main__":
    train(
        os.environ.get("TRIAGE_DATA_PATH", ROOT / "data/disputes.csv"),
        os.environ.get("TRIAGE_MODEL_DIR", ROOT / "artifacts/model"),
        os.environ.get("TRIAGE_MODEL_VERSION", "local-dev"),
        os.environ.get("TRIAGE_CANDIDATE_PROFILE", "standard"),
    )
