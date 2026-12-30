import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import generate_samples  # noqa: E402

from unblock import allowlist, db, workflow  # noqa: E402
from unblock.schemas import Extraction  # noqa: E402

TODAY = date(2026, 12, 29)


@pytest.fixture(scope="session")
def samples(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("samples")
    generate_samples.generate(out)
    return out


def load_cases(samples: Path, name: str) -> list[dict]:
    return json.loads((samples / name / "cases.json").read_text(encoding="utf-8"))


def reads(extraction: Extraction) -> workflow.Extractor:
    """A stand-in for the model that returns a known answer."""
    return workflow.Extractor(lambda data: extraction, model="test-double", prompt_version="test")


class Demo:
    def __init__(self, samples: Path, tmp_path: Path):
        self.conn = db.connect(tmp_path / "test.db")
        self.allowed = allowlist.load(samples / "manifest.json")
        self.uploads = tmp_path / "uploads"
        self.wrong = (samples / "demo" / "bank_proof_wrong_name.png").read_bytes()
        self.right = (samples / "demo" / "bank_proof_corrected.png").read_bytes()
        self.case_id = workflow.create_case(
            self.conn, "Lotus Lane Handicrafts", "Asha Verma", 20_000_000, ["bank_proof"])
        self.requirement_id = self.conn.execute("SELECT id FROM requirements").fetchone()[0]

    @staticmethod
    def extraction(holder="Lotus Lane Handicrafts", **changes) -> Extraction:
        fields = dict(document_type="bank_proof", holder_name=holder, id_number="SAMPLE-ACC-9000001",
                      ifsc="SAMP0000000", bank_name="Sample Bank of Nowhere")
        return Extraction(**{**fields, **changes})

    def upload(self, data: bytes, extraction: Extraction | None = None, extractor=None) -> str:
        return workflow.submit_document(
            self.conn, self.case_id, self.requirement_id, data, extractor or reads(extraction),
            today=TODAY, allowed=self.allowed, uploads_dir=self.uploads)


@pytest.fixture
def demo(samples, tmp_path):
    d = Demo(samples, tmp_path)
    yield d
    d.conn.close()
