"""Run generated samples through the real Gemini API and show what happens.

    python scripts/try_gemini.py          the two demo documents
    python scripts/try_gemini.py --dev    also one tuning case of each type

Uses API quota. Only generated sample files are sent.
"""
import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from unblock import allowlist, config, db, explain, gemini, views, workflow  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")


def run(conn, extractor, writer, path: Path, business: str, owner: str, doc_type: str, tmp: Path) -> str:
    case_id = workflow.create_case(conn, business, owner, 20_000_000, [doc_type])
    requirement_id = conn.execute("SELECT id FROM requirements WHERE case_id = ?", (case_id,)).fetchone()[0]
    started = time.perf_counter()
    route = workflow.submit_document(conn, case_id, requirement_id, path.read_bytes(), extractor,
                                     uploads_dir=tmp)
    seconds = time.perf_counter() - started
    row = conn.execute("SELECT fields_json, error FROM extractions ORDER BY id DESC LIMIT 1").fetchone()
    codes = [r[0] for r in conn.execute(
        "SELECT code FROM findings WHERE document_id = (SELECT MAX(id) FROM documents)")]
    print(f"\n{path.name}: {route} {codes} ({seconds:.1f}s)")
    if row["error"]:
        print(f"  error: {row['error']}")
    else:
        print("  read:", {k: v for k, v in json.loads(row["fields_json"]).items() if v})

    view = views.merchant_view(conn, case_id)
    if writer:
        for requirement in view["requirements"]:
            for language in ("en", "hi"):
                writer.last_error = ""
                for text in explain.explain(conn, view, requirement, language, writer):
                    print(f"  [{language}] {text}")
                    if writer.last_error:
                        print(f"  (template used: {writer.last_error})")
    return route


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", action="store_true")
    args = parser.parse_args()
    if not allowlist.load():
        sys.exit("No samples. Run scripts/generate_samples.py first.")
    print(f"model: {gemini.model_name()}")
    extractor, writer = gemini.make_extractor(), explain.Writer()

    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        conn = db.connect(":memory:")
        demo = config.SAMPLES_DIR / "demo"
        merchant = json.loads((demo / "merchant.json").read_text(encoding="utf-8"))
        for name in ("bank_proof_wrong_name.png", "bank_proof_corrected.png"):
            run(conn, extractor, writer, demo / name, merchant["business_name"], merchant["owner_name"],
                "bank_proof", tmp)
        if args.dev:
            dev = config.SAMPLES_DIR / "dev"
            seen, agreed = set(), 0
            for case in json.loads((dev / "cases.json").read_text(encoding="utf-8")):
                if case["case_type"] in seen:
                    continue
                seen.add(case["case_type"])
                print(f"\n--- {case['case_type']} (expected {case['expected_route']})", end="")
                route = run(conn, extractor, None, dev / case["file"], case["merchant"]["business_name"],
                            case["merchant"]["owner_name"], case["required_doc_type"], tmp)
                agreed += route == case["expected_route"]
            print(f"\nDev spot check: {agreed} of {len(seen)} took the expected route.")
        conn.close()


if __name__ == "__main__":
    main()
