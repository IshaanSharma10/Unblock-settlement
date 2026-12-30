"""Gemini is faked here: these tests make no network calls."""
import json
from types import SimpleNamespace

import pytest

from unblock import explain, gemini
from unblock.views import merchant_view


class FakeClient:
    def __init__(self, reply=None, status="completed", error=None):
        self.reply, self.status, self.error, self.calls = reply, status, error, []
        self.interactions = SimpleNamespace(create=self._create)

    def _create(self, **request):
        self.calls.append(request)
        if self.error:
            raise self.error
        return SimpleNamespace(status=self.status, output_text=self.reply)


def extractor_for(client):
    return gemini.make_extractor(client=client, model="fake")


def test_reading_sends_only_the_image_with_no_tools_and_no_storage(demo):
    client = FakeClient(demo.extraction().model_dump_json())
    assert demo.upload(demo.right, extractor=extractor_for(client)) == "reviewer_pass"
    request = client.calls[0]
    assert request["store"] is False and "tools" not in request
    assert [p["type"] for p in request["input"]] == ["text", "image"]
    sent = json.dumps({k: v for k, v in request.items() if k != "input"}) + request["input"][0]["text"]
    assert "Lotus Lane" not in sent  # the expected name is never given to the model
    schema = request["response_format"]["schema"]
    assert set(schema["required"]) == set(schema["properties"])


@pytest.mark.parametrize("client", [
    FakeClient(error=TimeoutError("no network")),
    FakeClient(reply="not json"),
    FakeClient(reply='{"document_type": "passport"}'),
    FakeClient(reply="{}", status="incomplete"),
])
def test_any_bad_answer_goes_to_the_reviewer(demo, client):
    assert demo.upload(demo.right, extractor=extractor_for(client)) == "reviewer_uncertain"
    assert demo.conn.execute("SELECT error FROM extractions").fetchone()[0]


def test_missing_key_goes_to_the_reviewer(demo, monkeypatch):
    monkeypatch.setattr(gemini, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert demo.upload(demo.right, extractor=gemini.make_extractor(model="fake")) == "reviewer_uncertain"


def mismatch_view(demo):
    demo.upload(demo.wrong, demo.extraction("Bluepeak {on_record} Software"))
    view = merchant_view(demo.conn, demo.case_id)
    return view, view["requirements"][0]


@pytest.mark.parametrize("language", ["en", "hi"])
def test_template_explains_the_fix(demo, language):
    view, requirement = mismatch_view(demo)
    [text] = explain.explain(demo.conn, view, requirement, language, writer=None)
    assert "Lotus Lane Handicrafts" in text
    assert "Bluepeak {on_record} Software" in text  # braces in a document are not expanded


def test_every_issue_has_both_languages():
    issues = [{"code": "NAME_MISMATCH", "on_document": "A", "on_record": "B"},
              {"code": "DOCUMENT_EXPIRED", "valid_until": "2020-01-01"},
              {"code": "MISSING_FIELD", "field": "ifsc"},
              {"code": "WRONG_DOC_TYPE", "found": "other"}]
    for language in ("en", "hi"):
        for issue in issues:
            assert "{" not in explain.template(issue, "bank_proof", language)


def test_writer_gets_no_document_text_and_fills_placeholders(demo):
    client = FakeClient(json.dumps({"message": "Name {on_document} differs from {on_record}. Upload a new {doc}."}))
    view, requirement = mismatch_view(demo)
    writer = explain.Writer(client=client, model="fake")
    [text] = explain.explain(demo.conn, view, requirement, "en", writer)
    assert text == "Name Bluepeak {on_record} Software differs from Lotus Lane Handicrafts. Upload a new bank proof."
    sent = json.dumps(client.calls[0], ensure_ascii=False)
    assert "Bluepeak" not in sent and "Lotus Lane" not in sent
    explain.explain(demo.conn, view, requirement, "en", writer)
    assert len(client.calls) == 1  # stored


@pytest.mark.parametrize("message, language", [
    ("Upload a new document.", "en"),  # dropped both names
    ("{on_document} and {on_record}: this looks like fraud.", "en"),
    ("{on_document} and {on_record}: your money will be released.", "en"),
    ("{on_document} {on_record} {risk_score}", "en"),
    ("{on_document} is not {on_record}.", "hi"),  # not Hindi
])
def test_unsafe_writing_falls_back_to_the_template(demo, message, language):
    client = FakeClient(json.dumps({"message": message}))
    view, requirement = mismatch_view(demo)
    texts = explain.explain(demo.conn, view, requirement, language, explain.Writer(client=client, model="fake"))
    assert texts == [explain.template(requirement["issues"][0], "bank_proof", language)]
    assert demo.conn.execute("SELECT COUNT(*) FROM explanations").fetchone()[0] == 0


def test_odd_hyphens_around_names_become_quotes(demo):
    client = FakeClient(json.dumps({"message": "\u2011{on_document}\u2011 is not \u2011{on_record}\u2011."}))
    view, requirement = mismatch_view(demo)
    [text] = explain.explain(demo.conn, view, requirement, "en", explain.Writer(client=client, model="fake"))
    assert "\u2011" not in text and "\u201cLotus Lane Handicrafts\u201d" in text
