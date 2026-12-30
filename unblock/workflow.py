"""Case state machine. Every action is written to the audit log in the same transaction.

The system can move a case between OPEN, ACTION_NEEDED and IN_REVIEW. Only
decide(), called for a named reviewer, can reach APPROVED or REJECTED. Nothing
here moves money.
"""
import json
import sqlite3
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

from . import allowlist, checks, config, image_quality
from .db import transaction
from .schemas import REQUIRED_FIELDS, Extraction

CLOSED = ("APPROVED", "REJECTED")


class WorkflowError(Exception):
    pass


@dataclass
class Extractor:
    """Wraps whatever reads a document. Stage 3 supplies the Gemini one."""
    read: Callable[[bytes], Extraction]
    model: str
    prompt_version: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def audit(conn, actor_type: str, actor_id: str, action: str, case_id: int | None, **details) -> None:
    conn.execute(
        "INSERT INTO audit_log (at, actor_type, actor_id, action, case_id, details_json) VALUES (?,?,?,?,?,?)",
        (_now(), actor_type, actor_id, action, case_id, json.dumps(details, ensure_ascii=False)),
    )


def _case(conn, case_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT c.*, m.business_name, m.owner_name, m.language FROM cases c "
        "JOIN merchants m ON m.id = c.merchant_id WHERE c.id = ?",
        (case_id,),
    ).fetchone()
    if row is None:
        raise WorkflowError("Case not found.")
    return row


def _requirement(conn, case_id: int, requirement_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM requirements WHERE id = ? AND case_id = ?", (requirement_id, case_id)
    ).fetchone()
    if row is None:
        raise WorkflowError("That requirement does not belong to this case.")
    return row


def _refresh_status(conn, case_id: int) -> None:
    states = {r["status"] for r in conn.execute("SELECT status FROM requirements WHERE case_id = ?", (case_id,))}
    status = "ACTION_NEEDED" if "action_needed" in states else "OPEN" if "pending" in states else "IN_REVIEW"
    old = _case(conn, case_id)["status"]
    conn.execute("UPDATE cases SET status = ?, updated_at = ? WHERE id = ?", (status, _now(), case_id))
    if status != old:
        audit(conn, "system", "workflow", "status_changed", case_id, old=old, new=status)


def _check_can_upload(conn, case_id: int, requirement_id: int) -> tuple[sqlite3.Row, sqlite3.Row]:
    case = _case(conn, case_id)
    requirement = _requirement(conn, case_id, requirement_id)
    if case["status"] in CLOSED or case["status"] == "IN_REVIEW":
        raise WorkflowError("This case is not accepting uploads right now.")
    if requirement["status"] == "submitted":
        raise WorkflowError("This document has already been submitted.")
    return case, requirement


def create_case(conn, business_name: str, owner_name: str, held_amount_paise: int,
                doc_types: list[str], language: str = "en", business_type: str = "proprietorship") -> int:
    if not doc_types or any(d not in REQUIRED_FIELDS for d in doc_types):
        raise WorkflowError("Unknown document type.")
    with transaction(conn):
        merchant_id = conn.execute(
            "INSERT INTO merchants (business_name, owner_name, business_type, language) VALUES (?,?,?,?)",
            (business_name, owner_name, business_type, language),
        ).lastrowid
        case_id = conn.execute(
            "INSERT INTO cases (merchant_id, held_amount_paise, created_at, updated_at) VALUES (?,?,?,?)",
            (merchant_id, held_amount_paise, _now(), _now()),
        ).lastrowid
        for doc_type in doc_types:
            conn.execute("INSERT INTO requirements (case_id, doc_type) VALUES (?,?)", (case_id, doc_type))
        audit(conn, "system", "workflow", "case_created", case_id, doc_types=doc_types)
    return case_id


def submit_document(conn, case_id: int, requirement_id: int, data: bytes, extractor: Extractor,
                    today: date | None = None, allowed: set[str] | None = None,
                    uploads_dir: Path | None = None) -> str:
    """Store, read and check one upload. Returns the route, which is internal."""
    case, requirement = _check_can_upload(conn, case_id, requirement_id)
    sha = allowlist.digest(data)
    if sha not in (allowlist.load() if allowed is None else allowed):
        with transaction(conn):
            audit(conn, "merchant", str(case["merchant_id"]), "upload_refused_not_a_sample", case_id, sha256=sha)
        raise WorkflowError("Only the generated sample documents are accepted in this demo.")

    uploads = uploads_dir or config.UPLOADS_DIR
    uploads.mkdir(parents=True, exist_ok=True)
    path = uploads / f"{sha}.png"
    path.write_bytes(data)

    # The slow model call happens outside the transaction.
    started = time.perf_counter()
    extraction, error = None, None
    try:
        extraction = extractor.read(data)
    except Exception as exc:  # any reading failure goes to a human, never a guess
        error = f"{type(exc).__name__}: {exc}"[:500]
    latency_ms = round((time.perf_counter() - started) * 1000)

    if extraction is None:
        result = checks.Result("reviewer_uncertain", [checks.Finding("EXTRACTION_FAILED", "reviewer_only")])
    else:
        result = checks.run_checks(
            extraction, requirement["doc_type"], case["business_name"], case["owner_name"],
            image_quality.sharpness(data), today or date.today(),
        )

    with transaction(conn):
        _check_can_upload(conn, case_id, requirement_id)  # state may have changed meanwhile
        route, findings = result.route, list(result.findings)
        if route == "merchant_fix":
            failed = conn.execute(
                "SELECT COUNT(*) FROM documents WHERE requirement_id = ? AND route = 'merchant_fix'",
                (requirement_id,),
            ).fetchone()[0]
            if failed + 1 >= config.MAX_FAILED_UPLOADS:
                route = "reviewer_uncertain"
                findings = [checks.Finding(f.code, "reviewer_only", f.evidence) for f in findings]
                findings.append(checks.Finding("REPEATED_ATTEMPTS", "reviewer_only", {"attempts": failed + 1}))

        previous = conn.execute(
            "SELECT id FROM documents WHERE requirement_id = ? AND superseded_by IS NULL", (requirement_id,)
        ).fetchone()
        document_id = conn.execute(
            "INSERT INTO documents (requirement_id, sha256, file_path, route, uploaded_at) VALUES (?,?,?,?,?)",
            (requirement_id, sha, str(path), route, _now()),
        ).lastrowid
        if previous:
            conn.execute("UPDATE documents SET superseded_by = ? WHERE id = ?", (document_id, previous["id"]))
        conn.execute(
            "INSERT INTO extractions (document_id, model, prompt_version, fields_json, unreadable_fields, "
            "latency_ms, error) VALUES (?,?,?,?,?,?,?)",
            (document_id, extractor.model, extractor.prompt_version,
             extraction.model_dump_json() if extraction else None,
             json.dumps(extraction.unreadable_fields if extraction else []), latency_ms, error),
        )
        for f in findings:
            conn.execute(
                "INSERT INTO findings (document_id, code, audience, evidence_json) VALUES (?,?,?,?)",
                (document_id, f.code, f.audience, json.dumps(f.evidence, ensure_ascii=False)),
            )
        conn.execute(
            "UPDATE requirements SET status = ? WHERE id = ?",
            ("action_needed" if route == "merchant_fix" else "submitted", requirement_id),
        )
        audit(conn, "merchant", str(case["merchant_id"]), "document_uploaded", case_id,
              document_id=document_id, sha256=sha)
        audit(conn, "system", "checks", "document_checked", case_id,
              document_id=document_id, route=route, codes=[f.code for f in findings])
        _refresh_status(conn, case_id)
    return route


def send_to_reviewer(conn, case_id: int, requirement_id: int) -> None:
    """The merchant says the document is right and asks for a human to look."""
    with transaction(conn):
        case = _case(conn, case_id)
        requirement = _requirement(conn, case_id, requirement_id)
        if case["status"] in CLOSED or requirement["status"] != "action_needed":
            raise WorkflowError("There is nothing to send to a reviewer here.")
        if not conn.execute("SELECT 1 FROM documents WHERE requirement_id = ?", (requirement_id,)).fetchone():
            raise WorkflowError("Upload a document first.")
        conn.execute("UPDATE requirements SET status = 'submitted' WHERE id = ?", (requirement_id,))
        audit(conn, "merchant", str(case["merchant_id"]), "asked_for_human_review", case_id,
              requirement_id=requirement_id)
        _refresh_status(conn, case_id)


def decide(conn, case_id: int, reviewer: str, action: str, internal_reason: str,
           merchant_message: str = "", requirement_ids: list[int] | None = None) -> str:
    reviewer, internal_reason, merchant_message = reviewer.strip(), internal_reason.strip(), merchant_message.strip()
    if action not in ("approve", "reject", "ask_more"):
        raise WorkflowError("Unknown action.")
    if not reviewer:
        raise WorkflowError("A reviewer name is required.")
    if not internal_reason:
        raise WorkflowError("A reason is required.")
    if action == "ask_more" and not merchant_message:
        raise WorkflowError("Asking for more needs a message to the merchant.")

    with transaction(conn):
        if _case(conn, case_id)["status"] != "IN_REVIEW":
            raise WorkflowError("Only a case in review can be decided.")
        conn.execute(
            "INSERT INTO decisions (case_id, reviewer, action, internal_reason, merchant_message, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (case_id, reviewer, action, internal_reason, merchant_message, _now()),
        )
        if action == "ask_more":
            ids = requirement_ids or [
                r["id"] for r in conn.execute("SELECT id FROM requirements WHERE case_id = ?", (case_id,))
            ]
            for requirement_id in ids:
                _requirement(conn, case_id, requirement_id)
                conn.execute("UPDATE requirements SET status = 'action_needed' WHERE id = ?", (requirement_id,))
            status = "ACTION_NEEDED"
        else:
            status = "APPROVED" if action == "approve" else "REJECTED"
        conn.execute("UPDATE cases SET status = ?, updated_at = ? WHERE id = ?", (status, _now(), case_id))
        audit(conn, "reviewer", reviewer, f"decision_{action}", case_id,
              internal_reason=internal_reason, merchant_message=merchant_message, new_status=status)
    return status
