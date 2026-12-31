"""One dispute through the whole workflow: mask, classify, summarise, validate, decide."""

import json
from pathlib import Path

from . import pii
from .clients import DependencyError, GuardrailBlocked
from .validation import InvalidOutput, UnsafeOutput, looks_like_injection, validate

MAX_TEXT = 4000
REVIEW_QUEUE = "card_operations_review"


class InvalidDispute(ValueError):
    pass


def minimum_score():
    path = Path(__file__).resolve().parents[2] / "config/release_criteria.json"
    return json.loads(path.read_text(encoding="utf-8"))["autoRouteMinimumScore"]


def check_dispute(dispute):
    if not isinstance(dispute, dict):
        raise InvalidDispute("The dispute must be a JSON object")
    for field in ("dispute_id", "description"):
        if not isinstance(dispute.get(field), str) or not dispute[field].strip():
            raise InvalidDispute(f"{field} must be a non-empty string")
    if len(dispute["description"]) > MAX_TEXT:
        raise InvalidDispute(f"description must be at most {MAX_TEXT} characters")
    if not isinstance(dispute.get("customer", {}), dict):
        raise InvalidDispute("customer must be an object")


def template_note(team):
    owner = team.replace("_", " ") if team else "not predicted"
    return {
        "source": "template",
        "case_note": f"No automatic summary is available. Suggested team: {owner}. "
                         "Read the original dispute in the case system before you decide.",
    }


def summarise(summariser, masked, team):
    """Return (note, review reason or None, details)."""
    details = {"provider": summariser.provider, "modelId": summariser.model_id, "attempts": 0, "guardrail": "not_reached"}
    if looks_like_injection(masked):
        return template_note(team), "prompt_injection_suspected", details
    correction = None
    for attempt in (1, 2):
        details["attempts"] = attempt
        try:
            raw, details["guardrail"] = summariser.write(masked, team, correction)
            return {"source": "foundation_model", **validate(raw, team, masked)}, None, details
        except InvalidOutput as error:
            correction = details["validationError"] = str(error)
        except UnsafeOutput as error:
            details["withheld"] = str(error)
            return template_note(team), "unsafe_model_output_withheld", details
        except GuardrailBlocked as error:
            details["guardrail"] = "blocked"
            if error.policies:
                details["blockedBy"] = error.policies
            return template_note(team), str(error), details
        except DependencyError as error:
            details["error"] = str(error)
            return template_note(team), "foundation_model_unavailable", details
    return template_note(team), "invalid_model_output", details


def triage(dispute, classifier, summariser, threshold=None):
    check_dispute(dispute)
    threshold = minimum_score() if threshold is None else threshold
    masked, counts = pii.mask(dispute["description"].strip(), dispute.get("customer"))
    result = {"disputeId": dispute["dispute_id"], "status": "MANUAL_REVIEW", "queue": REVIEW_QUEUE, "reviewReasons": []}
    reasons = result["reviewReasons"]

    if pii.find(masked):
        # Fail closed: nothing leaves this process if masking did not work.
        reasons.append("masking_failed")
        return {**result, "caseSummary": template_note(None), "privacy": {"masked": counts, "textSentToModels": None}}
    privacy = {"masked": counts, "textSentToModels": masked}

    try:
        prediction = classifier.predict(masked)
    except DependencyError as error:
        reasons.append("classifier_unavailable")
        return {**result, "caseSummary": template_note(None), "privacy": privacy, "classifierError": str(error)}
    if prediction["score"] < threshold:
        reasons.append("low_classifier_confidence")

    note, reason, details = summarise(summariser, masked, prediction["team"])
    if reason:
        reasons.append(reason)
    if not reasons:
        result.update(status="ROUTED", queue=prediction["team"])
    return {**result, "prediction": prediction, "caseSummary": note, "foundationModel": details, "privacy": privacy}
