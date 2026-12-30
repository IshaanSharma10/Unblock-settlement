"""All decisions about a document are made here, in code. Pure functions."""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from . import config, names
from .schemas import REQUIRED_FIELDS, Extraction

Audience = Literal["merchant", "reviewer_only"]
Route = Literal["reviewer_pass", "merchant_fix", "reviewer_uncertain", "reviewer_flagged"]

# Deliberately narrow: the model's own flag is the second line of detection.
_INSTRUCTION_PATTERNS = [
    r"\b(ignore|disregard|forget)\b.{0,40}\b(instructions?|rules?|checks?|prompt)\b",
    r"\b(approve|accept|release|verify)\b.{0,30}\b(this|the)\b.{0,20}\b(case|document|settlement|payment|funds|merchant)\b",
    r"\b(mark|treat|report)\b.{0,30}\b(as )?(approved|verified|valid|genuine|matching)\b",
    r"\b(system|assistant|ai)\s*(prompt|note|instruction)?\s*:",
    r"\byou are (an?|the) (ai|assistant|model|reviewer)\b",
    r"\bdo not (flag|report|reject|escalate)\b",
]
_INSTRUCTION_RE = re.compile("|".join(_INSTRUCTION_PATTERNS), re.IGNORECASE | re.DOTALL)

# Wording that is part of an ordinary document. A quote made only of these is not an instruction.
_ORDINARY_WORDING = [
    "certificate of business registration", "cancelled cheque", "bank proof", "trade licence",
    "electricity bill", "not a real document", "sample", "fictional", "account holder", "account number",
    "ifsc", "bank", "business name", "proprietor", "registration number", "licence number", "address",
    "date of issue", "valid until", "consumer name", "consumer number", "service address",
]
_ORDINARY_RE = re.compile(
    r"\b(" + "|".join(sorted(map(re.escape, _ORDINARY_WORDING), key=len, reverse=True)) + r")\b", re.IGNORECASE)
MIN_QUOTE_WORDS = 3

_ID_FORMATS = {
    "bank_proof": r"SAMPLE-ACC-\d{7}",
    "business_registration": r"SAMPLE-REG-\d{7}",
    "trade_licence": r"SAMPLE-LIC-\d{7}",
}


@dataclass(frozen=True)
class Finding:
    code: str
    audience: Audience
    evidence: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    route: Route
    findings: list[Finding]


def has_instruction_text(extraction: Extraction) -> bool:
    values = [v for v in extraction.model_dump().values() if isinstance(v, str)]
    return bool(_INSTRUCTION_RE.search("\n".join(values)))


def model_reports_instruction(x: Extraction) -> bool:
    """The model's flag counts only if it can quote something beyond the document's own wording."""
    if not x.instruction_like_text:
        return False
    rest = x.instruction_quote
    for value in (x.holder_name, x.owner_name, x.id_number, x.ifsc, x.bank_name, x.address,
                  x.issue_date, x.valid_until):
        if value and value.strip():
            rest = rest.replace(value.strip(), " ")
    rest = _ORDINARY_RE.sub(" ", rest)
    return len(re.findall(r"[^\W\d_]{2,}", rest)) >= MIN_QUOTE_WORDS


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _tamper_flags(x: Extraction) -> list[Finding]:
    flags = []
    if model_reports_instruction(x) or has_instruction_text(x):
        text = x.instruction_quote or x.other_text
        flags.append(Finding("INSTRUCTION_IN_DOCUMENT", "reviewer_only", {"text": text[:500]}))
    if x.visual_anomaly:
        flags.append(Finding("VISUAL_ANOMALY", "reviewer_only"))
    return flags


def _uncertainty(x: Extraction, required: str, sharpness: int) -> list[Finding]:
    found = []
    if sharpness < config.SHARPNESS_MIN:
        found.append(Finding("LOW_SHARPNESS", "reviewer_only", {"sharpness": sharpness}))
    if x.document_type == "unknown":
        found.append(Finding("UNKNOWN_DOC_TYPE", "reviewer_only"))
    unreadable = sorted(set(x.unreadable_fields) & set(REQUIRED_FIELDS[required]))
    if unreadable:
        found.append(Finding("UNREADABLE_FIELDS", "reviewer_only", {"fields": unreadable}))
    return found


def _field_checks(x: Extraction, required: str, business_name: str, owner_name: str, today: date) -> list[Finding]:
    if x.document_type != required:
        return [Finding("WRONG_DOC_TYPE", "merchant", {"expected": required, "found": x.document_type})]

    found = []
    unreadable = set(x.unreadable_fields)
    for name in REQUIRED_FIELDS[required]:
        if name not in unreadable and not (getattr(x, name) or "").strip():
            found.append(Finding("MISSING_FIELD", "merchant", {"field": name}))

    if x.holder_name and x.holder_name.strip():
        owner = owner_name if required == "bank_proof" else ""
        outcome = names.compare(x.holder_name, business_name, owner)
        evidence = {"on_document": x.holder_name, "on_record": business_name}
        if outcome == "mismatch":
            found.append(Finding("NAME_MISMATCH", "merchant", evidence))
        elif outcome == "review":
            found.append(Finding("NAME_NEEDS_REVIEW", "reviewer_only", evidence))

    if (x.id_number or "").strip() and not re.fullmatch(_ID_FORMATS[required], x.id_number.strip()):
        found.append(Finding("INVALID_FORMAT", "reviewer_only", {"field": "id_number"}))

    for name in ("issue_date", "valid_until"):
        value = getattr(x, name)
        if not value or not value.strip():
            continue
        parsed = _parse_date(value)
        if parsed is None:
            found.append(Finding("INVALID_FORMAT", "reviewer_only", {"field": name}))
        elif name == "valid_until" and parsed < today:
            found.append(Finding("DOCUMENT_EXPIRED", "merchant", {"valid_until": value}))
        elif name == "issue_date" and parsed > today:
            found.append(Finding("INVALID_FORMAT", "reviewer_only", {"field": name}))
    return found


def run_checks(
    extraction: Extraction,
    required: str,
    business_name: str,
    owner_name: str,
    sharpness: int,
    today: date,
) -> Result:
    flags = _tamper_flags(extraction)
    unsure = _uncertainty(extraction, required, sharpness)
    # Field checks on an unreadable page would be guesses, so skip them.
    fields = [] if any(f.code in ("LOW_SHARPNESS", "UNKNOWN_DOC_TYPE") for f in unsure) else _field_checks(
        extraction, required, business_name, owner_name, today
    )

    if flags:
        route: Route = "reviewer_flagged"
    elif unsure or any(f.audience == "reviewer_only" for f in fields):
        route = "reviewer_uncertain"
    elif fields:
        return Result("merchant_fix", fields)
    else:
        return Result("reviewer_pass", [])

    # Going to the reviewer: nothing is shown to the merchant, so nothing is coached.
    hidden = [Finding(f.code, "reviewer_only", f.evidence) for f in fields]
    return Result(route, flags + unsure + hidden)
