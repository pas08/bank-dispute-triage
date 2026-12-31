"""Remove personal data from a dispute before any model sees it.

Three passes: values the case system already knows (exact match), then
patterns, then a strict re-scan. If the re-scan still finds something, the caller
must not send the text. Bedrock Guardrails adds a separate check in the cloud.
"""

import re

_NAME = r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}"

# Order matters: longer and more specific formats come first.
PATTERNS = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("SECRET", re.compile(
        r"(?i:\b(?:password|passcode|pin|otp|cvv|cvc|(?:security|one[- ]time) code)\s*(?:number\s*)?(?:is|was|:|=)?\s*)(\d{3,8})\b")),
    ("SECRET", re.compile(r"(?i:\b(?:password|passcode)\s*(?:is|was|:|=)\s*)(\S+)")),
    # Any 13 to 19 digits count as a card number, even if mistyped, so there is no checksum test.
    ("CARD", re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")),
    ("CARD_ENDING", re.compile(r"(?i:\b(?:ending|ends)\s+(?:in|with)?\s*)(\d{4})(?!\d)")),
    ("EXPIRY", re.compile(r"(?i:\b(?:expiry|expires|exp|valid (?:to|until))\.?\s*(?:date)?\s*(?:is|on|:)?\s*)(\d{2}\s?/\s?\d{2,4})")),
    ("NATIONAL_ID", re.compile(r"\b(?:\d{9}[VvXx]|(?:19|20)\d{10})\b")),
    ("PHONE", re.compile(r"(?<![\w-])(?:\+\d{1,3}[ -]?|0)(?:\(?\d{2,3}\)?[ -]?)\d{3}[ -]?\d{3,4}(?!\d)")),
    ("ACCOUNT", re.compile(r"(?i:\b(?:account|acct|customer)\s*(?:number|no\.?|id)?\s*(?:is|:|#)?\s*)([A-Z]{0,4}-?\d{5,})")),
    ("ADDRESS", re.compile(
        r"(?:\b[Nn]o\.?\s*)?\b\d+[A-Za-z]?(?:/\d+[A-Za-z]?)*,?\s+(?:[A-Z][a-z]+\s+){1,3}"
        r"(?:Road|Rd|Street|St|Lane|Mawatha|Avenue|Ave|Place|Drive)\b\.?")),
    ("NAME", re.compile(rf"(?i:\b(?:my name is|name:|this is|i am|contact|ask for|call)\s+)({_NAME})")),
    ("NAME", re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+({_NAME})")),
]
FIELD_LABELS = {
    "email": "EMAIL", "phone": "PHONE", "address": "ADDRESS",
    "account_number": "ACCOUNT", "card_number": "CARD", "national_id": "NATIONAL_ID", "name": "NAME",
}
PLACEHOLDER = re.compile(r"\[[A-Z_]+\]")


def _spans(text):
    """Yield (label, start, end) for each pattern hit, in priority order."""
    for label, pattern in PATTERNS:
        for match in pattern.finditer(text):
            group = 1 if pattern.groups else 0
            if PLACEHOLDER.search(match.group(group)):
                continue
            yield label, match.start(group), match.end(group)


def find(text):
    """Return the kinds of personal data in the text, never the values."""
    return sorted({label for label, _, _ in _spans(text)})


def mask(text, customer=None):
    """Return (masked text, {kind: count})."""
    counts = {}

    def replace(label):
        counts[label] = counts.get(label, 0) + 1
        return f"[{label}]"

    # E-mail first: replacing a known name inside an address would leave half of it readable.
    text = dict(PATTERNS)["EMAIL"].sub(lambda _: replace("EMAIL"), text)
    for field, label in FIELD_LABELS.items():
        value = str((customer or {}).get(field) or "").strip()
        if not value:
            continue
        values = [value]
        if field == "name":
            values += [part for part in value.split() if len(part) >= 3]
        for item in values:
            pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, item.split())) + r"(?!\w)"
            text = re.sub(pattern, lambda _: replace(label), text, flags=re.IGNORECASE)

    while True:
        hit = next(_spans(text), None)
        if hit is None:
            return text, counts
        label, start, end = hit
        text = text[:start] + replace(label) + text[end:]
