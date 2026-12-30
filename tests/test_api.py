"""The first flow through the API, and serving the React app. The model is faked."""
import io

import pytest
from fastapi.testclient import TestClient

from unblock import allowlist, api, config, explain

from conftest import Demo, reads

TOKEN = "test-token"


class NoWriter(explain.Writer):
    def __init__(self):
        pass

    def write(self, *args):
        return None  # fixed wording only; no network


def web(tmp_path):
    """A stand-in for the built React app."""
    folder = tmp_path / "web"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<div id=root></div>", encoding="utf-8")
    (folder / "assets" / "app.js").write_text("1", encoding="utf-8")
    return folder


@pytest.fixture
def client(samples, tmp_path):
    wrong = (samples / "demo" / "bank_proof_wrong_name.png").read_bytes()

    def read(data):
        return Demo.extraction("Bluepeak Software Solutions" if data == wrong else "Lotus Lane Handicrafts")

    extractor = reads(None)
    extractor.read = read
    app = api.create_app(tmp_path / "api.db", tmp_path / "uploads", extractor, NoWriter(),
                         allowlist.load(samples / "manifest.json"), TOKEN, samples / "demo", web(tmp_path))
    return TestClient(app)


@pytest.fixture
def docs(samples):
    return {name: (samples / "demo" / f"bank_proof_{name}.png").read_bytes()
            for name in ("wrong_name", "corrected")}


AUTH = {"X-Reviewer-Token": TOKEN}


def start(client):
    case_id = client.post("/demo/cases").json()["case_id"]
    requirement_id = client.get(f"/merchant/cases/{case_id}").json()["requirements"][0]["id"]
    return case_id, f"/merchant/cases/{case_id}/requirements/{requirement_id}"


def upload(client, base, data):
    return client.post(f"{base}/documents", files={"file": ("a.png", io.BytesIO(data), "image/png")})


def test_first_flow(client, docs):
    case_id, base = start(client)
    view = upload(client, base, docs["wrong_name"]).json()
    assert view["status"] == "action_needed"
    assert "Lotus Lane Handicrafts" in view["requirements"][0]["messages"][0]
    assert "route" not in str(view) and "merchant_fix" not in str(view)
    assert client.get("/reviewer/queue", headers=AUTH).json() == []

    assert upload(client, base, docs["corrected"]).json()["status"] == "with_reviewer"
    [queued] = client.get("/reviewer/queue", headers=AUTH).json()
    assert queued["case_id"] == case_id and not queued["flagged"]

    summary = client.get(f"/reviewer/cases/{case_id}", headers=AUTH).json()
    documents = summary["requirements"][0]["documents"]
    assert [d["current"] for d in documents] == [True, False]
    current, earlier = summary["summary"]
    assert current == "bank_proof: All automatic checks passed."
    assert "earlier upload" in earlier and "Name does not match" in earlier
    image = client.get(f"/reviewer/documents/{documents[0]['id']}/image", headers=AUTH)
    assert image.content == docs["corrected"]

    body = {"reviewer": "R. Iyer", "action": "approve", "internal_reason": "secret note"}
    assert client.post(f"/reviewer/cases/{case_id}/decision", json=body, headers=AUTH).json()["status"] == "APPROVED"
    final = client.get(f"/merchant/cases/{case_id}?language=hi")
    assert final.json()["status"] == "approved" and "secret" not in final.text


@pytest.mark.parametrize("headers", [{}, {"X-Reviewer-Token": "guess"}])
def test_reviewer_endpoints_are_closed_without_the_token(client, headers):
    case_id, _ = start(client)
    body = {"reviewer": "x", "action": "approve", "internal_reason": "x"}
    assert client.get("/reviewer/queue", headers=headers).status_code == 401
    assert client.get(f"/reviewer/cases/{case_id}", headers=headers).status_code == 401
    assert client.get("/reviewer/documents/1/image", headers=headers).status_code == 401
    assert client.post(f"/reviewer/cases/{case_id}/decision", json=body, headers=headers).status_code == 401


def test_bad_uploads_are_refused(client):
    _, base = start(client)
    refused = upload(client, base, b"a real document")
    assert refused.status_code == 400 and "sample" in refused.json()["detail"]
    assert upload(client, base, b"x" * (config.MAX_UPLOAD_BYTES + 1)).status_code == 413


def test_both_screens_are_served_without_exposing_the_token(client):
    for path in ("/", "/reviewer"):
        response = client.get(path)
        assert response.status_code == 200 and "root" in response.text and TOKEN not in response.text
    assert client.get("/assets/app.js").text == "1"
    assert client.get("/assets/../../reviewer_token.txt").status_code == 404
