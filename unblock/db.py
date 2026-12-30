import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS merchants (
    id INTEGER PRIMARY KEY,
    business_name TEXT NOT NULL,
    owner_name TEXT NOT NULL DEFAULT '',
    business_type TEXT NOT NULL DEFAULT 'proprietorship',
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hi'))
);
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES merchants(id),
    held_amount_paise INTEGER NOT NULL CHECK (held_amount_paise > 0),
    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN', 'ACTION_NEEDED', 'IN_REVIEW', 'APPROVED', 'REJECTED')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requirements (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases(id),
    doc_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'action_needed', 'submitted'))
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    requirement_id INTEGER NOT NULL REFERENCES requirements(id),
    sha256 TEXT NOT NULL,
    file_path TEXT NOT NULL,
    route TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    superseded_by INTEGER REFERENCES documents(id)
);
CREATE TABLE IF NOT EXISTS extractions (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    fields_json TEXT,
    unreadable_fields TEXT NOT NULL DEFAULT '[]',
    latency_ms INTEGER,
    error TEXT
);
CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    code TEXT NOT NULL,
    audience TEXT NOT NULL CHECK (audience IN ('merchant', 'reviewer_only')),
    evidence_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS explanations (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    language TEXT NOT NULL,
    text TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('gemini', 'template'))
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases(id),
    reviewer TEXT NOT NULL CHECK (length(trim(reviewer)) > 0),
    action TEXT NOT NULL CHECK (action IN ('approve', 'reject', 'ask_more')),
    internal_reason TEXT NOT NULL CHECK (length(trim(internal_reason)) > 0),
    merchant_message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    actor_type TEXT NOT NULL CHECK (actor_type IN ('merchant', 'reviewer', 'system')),
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    case_id INTEGER,
    details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS final_status_needs_reviewer
BEFORE UPDATE OF status ON cases
WHEN NEW.status IN ('APPROVED', 'REJECTED') AND NOT EXISTS (
    SELECT 1 FROM decisions d WHERE d.case_id = NEW.id
    AND d.action = CASE NEW.status WHEN 'APPROVED' THEN 'approve' ELSE 'reject' END
)
BEGIN SELECT RAISE(ABORT, 'a reviewer decision is required'); END;
"""


def connect(path: str | Path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
