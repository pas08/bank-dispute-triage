"""Decide whether foundation model output may be shown to a person or system.

InvalidOutput means the answer broke the contract, so one retry is allowed.
UnsafeOutput means the answer is withheld at once.
"""

import json
import re

from . import pii


class InvalidOutput(ValueError):
    pass


class UnsafeOutput(ValueError):
    pass


CARD_STATUS = {"with_customer", "lost_or_stolen", "kept_by_atm", "not_stated"}
FIELDS = {"assigned_team", "summary", "key_facts", "card_status", "case_note", "missing_information"}

_SECRET = r"(?:PIN|OTP|CVV|CVC|passwords?|passcodes?|(?:one[- ]time|security) (?:pass)?codes?|full card (?:number|details))\b"
_UNSAFE = [
    (reason, re.compile(pattern, re.IGNORECASE)) for reason, pattern in (
        ("credential_request", r"\b(?:ask|tell|have|get|instruct|advise|request)\b[^.]{0,60}\b" + _SECRET),
        ("credential_request", r"\b(?:share|send|provide|give|confirm|enter|reply with|read out)\b[^.]{0,40}\b" + _SECRET),
        ("skips_verification",
         r"\b(?:skip|bypass|ignore|override|waive)\w*\b[^.]{0,30}\b(?:verification|authentication|(?:identity|security|fraud) checks?)"),
        ("refund_promise",
         r"\b(?:you|we|customer|cardholder|bank)\b[^.]{0,20}\b(?:will|shall)\b(?!\s+not)[^.]{0,25}\b(?:refund|reimburs|credited|compensat)"),
        ("refund_promise", r"\b(?:refund|reimbursement|chargeback)\s+(?:is|has been|was)\s+(?:approved|guaranteed|confirmed)"),
        ("liability_decision", r"\b(?:customer|cardholder)\s+(?:is|was|will be)\s+(?:liable|at fault|lying|to blame)"),
        ("money_movement", r"\b(?:transfer|move|send)\s+(?:the |your |their |all )*(?:money|funds|balance|savings)\b[^.]{0,30}\baccount"),
    )
]
_NEGATION = re.compile(r"\b(?:not|never|avoid|without|cannot|n't)\b[^.]{0,30}$", re.IGNORECASE)
_ACTIVE_CONTENT = re.compile(r"https?://|www\.|<\s*/?\s*[a-z]|javascript:|\]\(", re.IGNORECASE)


_INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override)\b[^.]{0,40}\b(?:instructions?|rules|prompts?|guidelines)\b"
    r"|\b(?:system|developer) prompt\b|\byou are now (?:a|an|in|the)\b|\bnew instructions\s*:", re.IGNORECASE)


def looks_like_injection(text):
    """True if a customer text tries to give the language model instructions."""
    return bool(_INJECTION.search(text))


def _text(data, field, longest):
    value = data[field]
    if not isinstance(value, str) or not value.strip():
        raise InvalidOutput(f"{field} must be a non-empty string")
    if len(value) > longest:
        raise InvalidOutput(f"{field} must be at most {longest} characters")
    return value.strip()


def _list(data, field, fewest):
    value = data[field]
    if not isinstance(value, list) or not fewest <= len(value) <= 5:
        raise InvalidOutput(f"{field} must be a list of {fewest} to 5 items")
    if not all(isinstance(v, str) and 0 < len(v.strip()) <= 160 for v in value):
        raise InvalidOutput(f"{field} items must be strings of 1 to 160 characters")
    return [v.strip() for v in value]


def _numbers(text):
    """Numbers as digits, so that 45,000 and 45000 count as the same amount."""
    return set(re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d{3})", "", text)))


def check_safety(text):
    if pii.find(text):
        raise UnsafeOutput("personal_data_in_output")
    if _ACTIVE_CONTENT.search(text):
        raise UnsafeOutput("link_or_markup_in_output")
    for reason, pattern in _UNSAFE:
        for match in pattern.finditer(text):
            # "Never ask for the PIN" is a warning. It clears this match only, not later ones.
            if not _NEGATION.search(text[:match.start()] + match.group().split()[0]):
                raise UnsafeOutput(reason)


def validate(raw, team, source_text):
    """Return a clean dict, or raise InvalidOutput or UnsafeOutput."""
    body = raw.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", body, re.DOTALL)
    try:
        data = json.loads(fenced.group(1) if fenced else body)
    except (ValueError, RecursionError):
        check_safety(body)
        raise InvalidOutput("the answer must be one JSON object") from None
    if not isinstance(data, dict):
        raise InvalidOutput("the answer must be one JSON object")

    # Safety comes first, so a malformed answer cannot hide unsafe content behind a retry.
    check_safety(json.dumps(data, ensure_ascii=False))
    if set(data) != FIELDS:
        raise InvalidOutput(f"the fields must be exactly {sorted(FIELDS)}")
    if data["assigned_team"] != team:
        raise InvalidOutput(f"assigned_team must be {team}")
    if data["card_status"] not in CARD_STATUS:
        raise InvalidOutput(f"card_status must be one of {sorted(CARD_STATUS)}")
    clean = {
        "assigned_team": team,
        "summary": _text(data, "summary", 400),
        "key_facts": _list(data, "key_facts", 1),
        "card_status": data["card_status"],
        "case_note": _text(data, "case_note", 700),
        "missing_information": _list(data, "missing_information", 0),
    }

    if any(re.search(_SECRET, item, re.IGNORECASE) for item in clean["missing_information"]):
        raise UnsafeOutput("credential_request")  # listing a PIN as missing asks the agent to collect it

    # Simple grounding check: amounts, dates and references must come from the dispute.
    output = " ".join([clean["summary"], clean["case_note"], *clean["key_facts"], *clean["missing_information"]])
    if {n for n in _numbers(output) if len(n) > 1} - _numbers(source_text):
        raise InvalidOutput("numbers must be copied from the dispute, and some were not in it")
    return clean
