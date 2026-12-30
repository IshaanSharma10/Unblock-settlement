"""FastAPI backend. Run: uvicorn unblock.api:app  (binds to 127.0.0.1 by default).

Merchant endpoints return only views.merchant_view. Reviewer endpoints need a
token. There is no merchant login: this is a local demo.
"""
import json
import os
import secrets
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, db, explain, gemini, views, workflow

Language = Literal["en", "hi"]


def reviewer_token() -> str:
    """REVIEWER_TOKEN if set, otherwise a random one shared through a local file."""
    if os.getenv("REVIEWER_TOKEN"):
        return os.environ["REVIEWER_TOKEN"]
    path = config.REVIEWER_TOKEN_PATH
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_urlsafe(24), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


class Decision(BaseModel):
    reviewer: str
    action: Literal["approve", "reject", "ask_more"]
    internal_reason: str
    merchant_message: str = ""


def create_app(db_path: Path | None = None, uploads_dir: Path | None = None, extractor=None, writer=None,
               allowed: set[str] | None = None, token: str | None = None,
               demo_dir: Path | None = None, web_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Settlement Unblock (simulation, synthetic data only)")
    state = {"extractor": extractor, "writer": writer, "token": token}

    def get_conn():
        conn = db.connect(db_path or config.DB_PATH)
        try:
            yield conn
        finally:
            conn.close()

    def reviewer_only(x_reviewer_token: str = Header("")):
        state["token"] = state["token"] or reviewer_token()
        if not secrets.compare_digest(x_reviewer_token.encode(), state["token"].encode()):
            raise HTTPException(401, "Reviewer access only.")

    def the_extractor():
        state["extractor"] = state["extractor"] or gemini.make_extractor()
        return state["extractor"]

    def the_writer():
        state["writer"] = state["writer"] or explain.Writer()
        return state["writer"]

    @app.exception_handler(workflow.WorkflowError)
    def workflow_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    def merchant_payload(conn, case_id: int, language: str) -> dict:
        view = views.merchant_view(conn, case_id)
        view["language"] = language
        for requirement in view["requirements"]:
            requirement["messages"] = explain.explain(conn, view, requirement, language, the_writer())
        return view

    web = web_dir or config.ROOT / "frontend" / "dist"
    if (web / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    # The React app: "/" is the merchant screen, "/reviewer" the reviewer screen.
    @app.get("/", include_in_schema=False)
    @app.get("/reviewer", include_in_schema=False)
    def page():
        if not (web / "index.html").is_file():
            return HTMLResponse("The screens are not built yet. Run scripts/run_demo.py.", status_code=503)
        return FileResponse(web / "index.html")

    @app.get("/merchant/cases")
    def merchant_cases(conn=Depends(get_conn)):
        rows = conn.execute("SELECT c.id AS case_id, m.business_name FROM cases c "
                            "JOIN merchants m ON m.id = c.merchant_id ORDER BY c.id DESC")
        return [dict(r) for r in rows]

    @app.post("/demo/cases")
    def new_demo_case(conn=Depends(get_conn)):
        path = (demo_dir or config.SAMPLES_DIR / "demo") / "merchant.json"
        if not path.exists():
            raise HTTPException(503, "No sample data. Run scripts/generate_samples.py first.")
        m = json.loads(path.read_text(encoding="utf-8"))
        case_id = workflow.create_case(conn, m["business_name"], m["owner_name"], m["held_amount_paise"],
                                       m["required_doc_types"])
        return {"case_id": case_id}

    @app.get("/merchant/cases/{case_id}")
    def merchant_case(case_id: int, language: Language = "en", conn=Depends(get_conn)):
        return merchant_payload(conn, case_id, language)

    @app.post("/merchant/cases/{case_id}/requirements/{requirement_id}/documents")
    def upload(case_id: int, requirement_id: int, language: Language = "en",
               file: UploadFile = File(...), conn=Depends(get_conn)):
        data = file.file.read(config.MAX_UPLOAD_BYTES + 1)
        if len(data) > config.MAX_UPLOAD_BYTES:
            raise HTTPException(413, "That file is too large.")
        # The route is internal, so it is deliberately not returned.
        workflow.submit_document(conn, case_id, requirement_id, data, the_extractor(),
                                 allowed=allowed, uploads_dir=uploads_dir)
        return merchant_payload(conn, case_id, language)

    @app.post("/merchant/cases/{case_id}/requirements/{requirement_id}/send-to-reviewer")
    def ask_for_human(case_id: int, requirement_id: int, language: Language = "en", conn=Depends(get_conn)):
        workflow.send_to_reviewer(conn, case_id, requirement_id)
        return merchant_payload(conn, case_id, language)

    @app.get("/reviewer/queue", dependencies=[Depends(reviewer_only)])
    def queue(include_all: bool = False, conn=Depends(get_conn)):
        return views.review_queue(conn, include_all)

    @app.get("/reviewer/cases/{case_id}", dependencies=[Depends(reviewer_only)])
    def case_summary(case_id: int, reviewer: str = "", conn=Depends(get_conn)):
        views.reviewer_view(conn, case_id)  # fails early for an unknown case
        with db.transaction(conn):
            workflow.audit(conn, "reviewer", reviewer.strip() or "unnamed", "case_opened", case_id)
        return views.reviewer_view(conn, case_id)

    @app.get("/reviewer/documents/{document_id}/image", dependencies=[Depends(reviewer_only)])
    def document_image(document_id: int, conn=Depends(get_conn)):
        row = conn.execute("SELECT file_path FROM documents WHERE id = ?", (document_id,)).fetchone()
        if not row or not Path(row["file_path"]).exists():
            raise HTTPException(404, "Document not found.")
        return FileResponse(row["file_path"], media_type="image/png")

    @app.post("/reviewer/cases/{case_id}/decision", dependencies=[Depends(reviewer_only)])
    def decision(case_id: int, body: Decision, conn=Depends(get_conn)):
        status = workflow.decide(conn, case_id, body.reviewer, body.action, body.internal_reason,
                                 body.merchant_message)
        return {"status": status}

    return app


app = create_app()
