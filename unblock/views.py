"""What each screen may see.

merchant_view is built field by field, never by copying rows. The reviewer
functions return everything, including internal findings.
"""
import json

from .workflow import _case

MERCHANT_STATUS = {
    "OPEN": "documents_needed",
    "ACTION_NEEDED": "action_needed",
    "IN_REVIEW": "with_reviewer",
    "APPROVED": "approved",
    "REJECTED": "rejected",
}
_SAFE_EVIDENCE = ("field", "expected", "found", "on_document", "on_record", "valid_until")


def merchant_view(conn, case_id: int) -> dict:
    case = _case(conn, case_id)
    requirements = []
    for r in conn.execute("SELECT * FROM requirements WHERE case_id = ? ORDER BY id", (case_id,)):
        issues = []
        if r["status"] == "action_needed":
            rows = conn.execute(
                "SELECT f.code, f.evidence_json FROM findings f JOIN documents d ON d.id = f.document_id "
                "WHERE d.requirement_id = ? AND d.superseded_by IS NULL AND f.audience = 'merchant' ORDER BY f.id",
                (r["id"],),
            )
            for row in rows:
                evidence = json.loads(row["evidence_json"])
                issues.append({"code": row["code"], **{k: evidence[k] for k in _SAFE_EVIDENCE if k in evidence}})
        requirements.append({"id": r["id"], "doc_type": r["doc_type"], "status": r["status"], "issues": issues})

    last = conn.execute(
        "SELECT action, merchant_message FROM decisions WHERE case_id = ? ORDER BY id DESC LIMIT 1", (case_id,)
    ).fetchone()
    message = last["merchant_message"] if last and case["status"] != "IN_REVIEW" else ""
    return {
        "case_id": case["id"],
        "business_name": case["business_name"],
        "language": case["language"],
        "held_amount_paise": case["held_amount_paise"],
        "status": MERCHANT_STATUS[case["status"]],
        "requirements": requirements,
        "reviewer_message": message,
    }


def _sentence(code: str, e: dict) -> str:
    """Plain-words summary of a finding, written by code so it cannot be swayed by a document."""
    names = f'document says "{e.get("on_document")}", record says "{e.get("on_record")}"'
    return {
        "NAME_MISMATCH": f"Name does not match: {names}.",
        "NAME_NEEDS_REVIEW": f"Name needs your judgement: {names}.",
        "DOCUMENT_EXPIRED": f"Expired: valid until {e.get('valid_until')}.",
        "MISSING_FIELD": f"Field not on the document: {e.get('field')}.",
        "WRONG_DOC_TYPE": f"Wrong document: expected {e.get('expected')}, found {e.get('found')}.",
        "INVALID_FORMAT": f"Unexpected format in: {e.get('field')}.",
        "UNREADABLE_FIELDS": f"Could not read: {', '.join(e.get('fields', []))}.",
        "UNKNOWN_DOC_TYPE": "The kind of document could not be told.",
        "LOW_SHARPNESS": "Image is too blurry to trust any value read from it.",
        "INSTRUCTION_IN_DOCUMENT": "POSSIBLE TAMPERING: the document contains text addressed to a reader or software.",
        "VISUAL_ANOMALY": "POSSIBLE TAMPERING: parts look pasted over or edited.",
        "EXTRACTION_FAILED": "The document could not be read automatically. Check the image.",
        "REPEATED_ATTEMPTS": f"{e.get('attempts')} uploads did not pass the checks.",
    }.get(code, code)


def review_queue(conn, include_all: bool = False) -> list[dict]:
    where = "" if include_all else "WHERE c.status = 'IN_REVIEW'"
    rows = conn.execute(
        "SELECT c.id AS case_id, m.business_name, c.held_amount_paise, c.status, c.updated_at, "
        "EXISTS (SELECT 1 FROM documents d JOIN requirements r ON r.id = d.requirement_id "
        " WHERE r.case_id = c.id AND d.superseded_by IS NULL AND d.route = 'reviewer_flagged') AS flagged "
        f"FROM cases c JOIN merchants m ON m.id = c.merchant_id {where} ORDER BY c.updated_at, c.id"
    )
    return [{**dict(r), "flagged": bool(r["flagged"])} for r in rows]


def reviewer_view(conn, case_id: int) -> dict:
    case = dict(_case(conn, case_id))
    requirements, summary = [], []
    for r in conn.execute("SELECT * FROM requirements WHERE case_id = ? ORDER BY id", (case_id,)).fetchall():
        documents = []
        for d in conn.execute("SELECT * FROM documents WHERE requirement_id = ? ORDER BY id DESC", (r["id"],)).fetchall():
            x = conn.execute("SELECT * FROM extractions WHERE document_id = ?", (d["id"],)).fetchone()
            findings = []
            for f in conn.execute("SELECT * FROM findings WHERE document_id = ? ORDER BY id", (d["id"],)):
                evidence = json.loads(f["evidence_json"])
                findings.append({"code": f["code"], "evidence": evidence, "text": _sentence(f["code"], evidence)})
            current = d["superseded_by"] is None
            if current:
                lines = [f["text"] for f in findings] or ["All automatic checks passed."]
                summary += [f"{r['doc_type']}: {line}" for line in lines]
            else:
                summary += [f"{r['doc_type']} (earlier upload {d['id']}): {f['text']}" for f in findings]
            documents.append({
                "id": d["id"], "uploaded_at": d["uploaded_at"], "current": current, "route": d["route"],
                "fields": json.loads(x["fields_json"]) if x["fields_json"] else None,
                "model": x["model"], "latency_ms": x["latency_ms"], "error": x["error"], "findings": findings,
            })
        if not documents:
            summary.append(f"{r['doc_type']}: nothing uploaded yet.")
        requirements.append({"id": r["id"], "doc_type": r["doc_type"], "status": r["status"], "documents": documents})

    def rows(sql):
        return [dict(row) for row in conn.execute(sql, (case_id,))]

    return {
        "case": {k: case[k] for k in ("id", "business_name", "owner_name", "held_amount_paise", "status", "created_at")},
        "summary": summary,
        "requirements": requirements,
        "decisions": rows("SELECT * FROM decisions WHERE case_id = ? ORDER BY id"),
        "audit": rows("SELECT at, actor_type, actor_id, action, details_json FROM audit_log WHERE case_id = ? ORDER BY id"),
    }
