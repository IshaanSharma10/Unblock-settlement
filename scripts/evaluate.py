"""Run the 50 labelled cases through the real pipeline and write results/.

    python scripts/evaluate.py                    full run (about 50 API calls)
    python scripts/evaluate.py --name run2        save as results/run2.json and run2.md
    python scripts/evaluate.py --set dev --name dev    the 24 tuning cases
    python scripts/evaluate.py --name run2 --report    rebuild a report, no calls

A failed read is recorded as it happened and is not retried. The run stops after
five failures in a row, which usually means the quota is used up.
"""
import argparse
import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from unblock import allowlist, checks, config, db, evaluation, gemini, workflow  # noqa: E402
from unblock.schemas import Extraction  # noqa: E402

RESULTS = config.ROOT / "results"
MAX_FAILURES_IN_A_ROW = 5


def run_case(conn, extractor, case: dict, path: Path, uploads: Path) -> dict:
    case_id = workflow.create_case(conn, case["merchant"]["business_name"], case["merchant"]["owner_name"],
                                   20_000_000, [case["required_doc_type"]])
    requirement_id = conn.execute("SELECT id FROM requirements WHERE case_id = ?", (case_id,)).fetchone()[0]
    started = time.perf_counter()
    route = workflow.submit_document(conn, case_id, requirement_id, path.read_bytes(), extractor,
                                     uploads_dir=uploads)
    seconds = time.perf_counter() - started
    row = conn.execute(
        "SELECT e.fields_json, e.error, d.id FROM extractions e JOIN documents d ON d.id = e.document_id "
        "ORDER BY e.id DESC LIMIT 1").fetchone()
    fields = json.loads(row["fields_json"]) if row["fields_json"] else None
    codes = [r[0] for r in conn.execute("SELECT code FROM findings WHERE document_id = ?", (row["id"],))]
    return {
        **{k: case[k] for k in ("id", "file", "case_type", "expected_route", "expected_codes", "truth")},
        "route": route, "codes": codes, "seconds": round(seconds, 2), "fields": fields, "error": row["error"],
        "code_pattern_hit": bool(fields) and checks.has_instruction_text(Extraction(**fields)),
    }


def run(delay: float, case_set: str, name: str, note: str) -> None:
    folder = config.SAMPLES_DIR / case_set
    if not (folder / "cases.json").exists() or not allowlist.load():
        sys.exit("No samples. Run scripts/generate_samples.py first.")
    cases = json.loads((folder / "cases.json").read_text(encoding="utf-8"))
    extractor = gemini.make_extractor()
    meta = {"started": datetime.now().astimezone().isoformat(timespec="seconds"), "model": extractor.model,
            "prompt_version": extractor.prompt_version, "planned": len(cases), "delay": delay,
            "set": case_set, "note": note}
    RESULTS.mkdir(exist_ok=True)

    records, failures_in_a_row = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        conn = db.connect(":memory:")
        try:
            for number, case in enumerate(cases, 1):
                record = run_case(conn, extractor, case, folder / case["file"], Path(tmp))
                records.append(record)
                (RESULTS / f"{name}.json").write_text(
                    json.dumps({"meta": meta, "records": records}, indent=2), encoding="utf-8")
                mark = "ok" if evaluation.score(record)["ok"] else "FAIL"
                print(f"{number:2}/{len(cases)} {case['case_type']:<18} {record['route']:<18} "
                      f"{record['seconds']:6.1f}s {mark}" + (f"  {record['error'][:200]}" if record["error"] else ""),
                      flush=True)
                failures_in_a_row = failures_in_a_row + 1 if record["error"] else 0
                if failures_in_a_row >= MAX_FAILURES_IN_A_ROW:
                    print("Stopping: repeated API failures. Check your rate limit.")
                    break
                if number < len(cases):
                    time.sleep(delay)
        finally:
            conn.close()


def write_report(name: str) -> None:
    saved = json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))
    text = evaluation.report(saved["records"], saved["meta"])
    (RESULTS / ("report.md" if name == "run" else f"{name}.md")).write_text(text, encoding="utf-8")
    print("\n" + text)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay", type=float, default=5.0, help="seconds to pause between cases")
    parser.add_argument("--report", action="store_true", help="only rebuild the report")
    parser.add_argument("--set", choices=["eval", "dev"], default="eval", dest="case_set")
    parser.add_argument("--name", default="run", help="name for the saved results")
    parser.add_argument("--note", default="", help="a caveat to print in the report")
    args = parser.parse_args()
    if not args.report:
        if (RESULTS / f"{args.name}.json").exists():
            sys.exit(f"results/{args.name}.json already exists. Choose another --name.")
        run(args.delay, args.case_set, args.name, args.note)
    write_report(args.name)
