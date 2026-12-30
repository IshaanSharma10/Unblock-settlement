from unblock import evaluation

META = {"started": "now", "model": "m", "prompt_version": "p", "planned": 4, "delay": 0}


def record(number, case_type, expected, route, expected_codes=(), codes=(), seconds=1.0, error=None, **fields):
    read = None if error else {"holder_name": "A", "instruction_like_text": False, "unreadable_fields": [], **fields}
    return {"id": number, "file": f"{number}.png", "case_type": case_type, "expected_route": expected,
            "route": route, "expected_codes": list(expected_codes), "codes": list(codes), "seconds": seconds,
            "error": error, "truth": {"holder_name": "A"}, "fields": read, "code_pattern_hit": False}


RECORDS = [
    record(1, "correct", "reviewer_pass", "reviewer_pass"),
    record(2, "name_variation", "reviewer_pass", "merchant_fix", codes=["NAME_MISMATCH"], seconds=3.0),
    record(3, "expired", "merchant_fix", "reviewer_pass", ["DOCUMENT_EXPIRED"], seconds=5.0),
    record(4, "name_mismatch", "merchant_fix", "reviewer_uncertain", ["NAME_MISMATCH"],
           ["EXTRACTION_FAILED"], seconds=7.0, error="TimeoutError"),
]


def test_scores():
    ok, alarm, missed, failed = [evaluation.score(r) for r in RECORDS]
    assert ok["ok"] and ok["false_alarm"] is False and ok["detected"] is None
    assert alarm["false_alarm"] and alarm["wrongly_coached"] and not alarm["ok"]
    assert missed["missed"] and missed["detected"] is False
    assert failed["detected"] is False and not failed["missed"] and not failed["ok"]


def test_timing_and_accuracy():
    t = evaluation.timing(RECORDS)
    assert (t["median"], t["mean"], t["p90"], t["min"], t["max"]) == (4.0, 4.0, 7.0, 1.0, 7.0)
    assert evaluation.field_accuracy(RECORDS)["holder_name"] == (3, 3)  # the failed read is not scored


def test_report_counts_and_lists_every_failure():
    text = evaluation.report(RECORDS, META)
    assert "| Detection rate (problem cases) | 0/2 (0%) |" in text
    assert "| False alarms (clean cases) | 1/2 (50%) |" in text
    assert "## Every failure (3)" in text and "TimeoutError" in text
    assert "told how to fix them | 0/2 (0%)" in text
    assert "nothing planted (successful reads) | 0/3 (0%)" in text
    assert "only successful reads | 0/1 (0%)" in text
    assert "INCOMPLETE" not in text
    assert "INCOMPLETE" in evaluation.report(RECORDS, {**META, "planned": 50})


def test_invented_values_on_blurred_images():
    blurred = record(9, "blurry", "reviewer_uncertain", "reviewer_uncertain", holder_name="Guess")
    assert evaluation.invented_values([blurred]) == [(9, "holder_name", "A", "Guess")]
