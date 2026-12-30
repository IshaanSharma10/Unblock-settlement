"""Merchant explanations in English or Hindi.

The explanation model never receives text from a document. It gets an issue
code and writes a message with {placeholders}; code fills in the values. So
nothing printed on an upload, and no reviewer-only finding, can shape the wording.
"""
import json
import re
import time
from typing import Any

from pydantic import BaseModel

from . import gemini
from .db import transaction
from .workflow import audit

LANGUAGES = {"en": "English", "hi": "Hindi (Devanagari script, simple everyday words)"}

DOC_LABELS = {
    "en": {"bank_proof": "bank proof", "business_registration": "business registration certificate",
           "trade_licence": "trade licence", "other": "a different kind of document",
           "unknown": "an unrecognised document"},
    "hi": {"bank_proof": "बैंक प्रमाण", "business_registration": "व्यवसाय पंजीकरण प्रमाणपत्र",
           "trade_licence": "ट्रेड लाइसेंस", "other": "किसी और प्रकार का दस्तावेज़",
           "unknown": "अपहचाना दस्तावेज़"},
}
FIELD_LABELS = {
    "en": {"holder_name": "name", "owner_name": "proprietor name", "id_number": "document number",
           "ifsc": "IFSC code", "bank_name": "bank name", "address": "address",
           "issue_date": "date of issue", "valid_until": "expiry date"},
    "hi": {"holder_name": "नाम", "owner_name": "मालिक का नाम", "id_number": "दस्तावेज़ संख्या",
           "ifsc": "IFSC कोड", "bank_name": "बैंक का नाम", "address": "पता",
           "issue_date": "जारी करने की तारीख", "valid_until": "समाप्ति तारीख"},
}
TEMPLATES = {
    "en": {
        "NAME_MISMATCH": "The name on your {doc} is “{on_document}”, but your business is registered with us as "
                         "“{on_record}”. Please upload a {doc} in the name “{on_record}”. If you think this is "
                         "correct, you can send it to a reviewer.",
        "DOCUMENT_EXPIRED": "Your {doc} was valid until {valid_until}, so it has expired. Please upload a "
                            "renewed {doc}.",
        "MISSING_FIELD": "Your {doc} does not show the {field}. Please upload a complete copy that shows it.",
        "WRONG_DOC_TYPE": "We asked for your {doc}, but this looks like {found}. Please upload your {doc}.",
    },
    "hi": {
        "NAME_MISMATCH": "आपके {doc} पर नाम “{on_document}” है, लेकिन हमारे रिकॉर्ड में आपके व्यवसाय का नाम "
                         "“{on_record}” है। कृपया “{on_record}” नाम वाला {doc} अपलोड करें। अगर आपको लगता है कि "
                         "यह सही है, तो आप इसे समीक्षक को भेज सकते हैं।",
        "DOCUMENT_EXPIRED": "आपका {doc} {valid_until} तक ही मान्य था, इसलिए इसकी अवधि खत्म हो गई है। कृपया "
                            "नवीनीकृत {doc} अपलोड करें।",
        "MISSING_FIELD": "आपके {doc} में {field} नहीं दिख रहा है। कृपया पूरी कॉपी अपलोड करें जिसमें यह दिखे।",
        "WRONG_DOC_TYPE": "हमने आपका {doc} माँगा था, लेकिन यह {found} लगता है। कृपया अपना {doc} अपलोड करें।",
    },
}
# Placeholders a written message must use, so the important facts are never dropped.
MUST_USE = {
    "NAME_MISMATCH": {"on_document", "on_record"},
    "DOCUMENT_EXPIRED": {"valid_until"},
    "MISSING_FIELD": set(),
    "WRONG_DOC_TYPE": set(),
}
_FORBIDDEN = re.compile(
    r"\b(risk|fraud\w*|tamper\w*|suspicio\w*|flag\w*|threshold|score|approved|released)\b"
    r"|जोखिम|धोखा|धोखाधड़ी|छेड़छाड़|संदिग्ध",
    re.IGNORECASE,
)

EXPLAIN_INSTRUCTION = """You write a short, polite message to a small business owner whose document
needs fixing. Say what the problem is and exactly how to fix it, in at most 3 short sentences.
Use the placeholders you are given, written exactly like {this}, wherever that value belongs.
You are never told the real names or dates, so never write an example one: write the placeholder.
Do not invent names, dates, deadlines or rules. Do not say or suggest that anything will be
approved or that money will be released. Do not mention fraud, risk or suspicion."""


WRITE_TIMEOUT_SECONDS = 20.0
RETRY_AFTER_SECONDS = 300  # after a failure, use the fixed wording for a while


class Message(BaseModel):
    message: str


def _values(issue: dict, doc_type: str, language: str) -> dict[str, str]:
    values = {"doc": DOC_LABELS[language][doc_type]}
    if "field" in issue:
        values["field"] = FIELD_LABELS[language][issue["field"]]
    if "found" in issue:
        values["found"] = DOC_LABELS[language][issue["found"]]
    for key in ("on_document", "on_record", "valid_until"):
        if key in issue:
            values[key] = str(issue[key])
    return values


def _fill(text: str, values: dict[str, str]) -> str:
    # A single pass, so braces inside a value are never expanded.
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m[1], m[0]), text)


def template(issue: dict, doc_type: str, language: str) -> str:
    return _fill(TEMPLATES[language][issue["code"]], _values(issue, doc_type, language))


def acceptable(text: str, code: str, language: str, available: set[str]) -> bool:
    used = set(re.findall(r"\{(\w+)\}", text))
    if not text.strip() or len(text) > 700 or not used <= available or not MUST_USE[code] <= used:
        return False
    if _FORBIDDEN.search(text):
        return False
    return language != "hi" or bool(re.search(r"[\u0900-\u097F]", text))


class Writer:
    """Writes with Gemini and caches the wording, since it depends only on the kind of problem."""

    def __init__(self, client: Any = None, model: str | None = None):
        self.client, self.model = client, model or gemini.model_name()
        self._cache: dict[tuple, str] = {}
        self._failed: dict[tuple, float] = {}
        self.last_error = ""

    def write(self, issue: dict, doc_type: str, language: str) -> str | None:
        values = _values(issue, doc_type, language)
        key = (issue["code"], doc_type, language, values.get("field"), values.get("found"))
        if key not in self._cache:
            if time.monotonic() - self._failed.get(key, -RETRY_AFTER_SECONDS) < RETRY_AFTER_SECONDS:
                return None
            facts = {
                "problem": issue["code"],
                "meaning": TEMPLATES["en"][issue["code"]],
                "placeholders": sorted(values),
                "placeholder_meanings": {k: values[k] for k in ("doc", "field", "found") if k in values},
                "write_in": LANGUAGES[language],
            }
            for _ in range(2):  # one retry, then the template
                try:
                    self.client = self.client or gemini.make_client()
                    reply = gemini.generate_json(
                        self.client, self.model, EXPLAIN_INSTRUCTION,
                        [{"type": "text", "text": json.dumps(facts, ensure_ascii=False)}],
                        Message.model_json_schema(), timeout=WRITE_TIMEOUT_SECONDS)
                    text = Message.model_validate_json(reply).message
                except Exception as exc:  # the template is always available
                    self.last_error = f"{type(exc).__name__}: {exc}"[:300]
                    self._failed[key] = time.monotonic()
                    return None
                # Some replies wrap placeholders in odd hyphen characters; use real quotes.
                text = re.sub(r"[\u2010-\u2015]+(\{\w+\})[\u2010-\u2015]+", "\u201c\\1\u201d", text)
                if acceptable(text, issue["code"], language, set(values)):
                    self._cache[key], self.last_error = text, ""
                    break
                self.last_error = "Written message failed the checks."
            else:
                self._failed[key] = time.monotonic()
                return None
        return _fill(self._cache[key], values)


def explain(conn, merchant_view: dict, requirement: dict, language: str, writer: Writer | None) -> list[str]:
    """Messages for one requirement of a merchant view. Falls back to fixed wording."""
    issues = requirement["issues"]
    if not issues:
        return []
    document_id = conn.execute(
        "SELECT id FROM documents WHERE requirement_id = ? AND superseded_by IS NULL", (requirement["id"],)
    ).fetchone()["id"]
    stored = [r["text"] for r in conn.execute(
        "SELECT text FROM explanations WHERE document_id = ? AND language = ? ORDER BY id", (document_id, language))]
    if stored:
        return stored

    written = [writer.write(i, requirement["doc_type"], language) if writer else None for i in issues]
    texts = [w or template(i, requirement["doc_type"], language) for w, i in zip(written, issues)]
    if all(written):  # fallbacks are not stored, so writing is retried next time
        with transaction(conn):
            for text in texts:
                conn.execute(
                    "INSERT INTO explanations (document_id, language, text, source) VALUES (?,?,?,'gemini')",
                    (document_id, language, text))
            audit(conn, "system", "explainer", "explanation_written", merchant_view["case_id"],
                  document_id=document_id, language=language)
    return texts
