from collections import Counter

import pytest

from unblock import allowlist, checks, config, image_quality
from unblock.schemas import Extraction

from conftest import TODAY, generate_samples, load_cases


def test_fifty_cases_with_the_planned_mix(samples):
    cases = load_cases(samples, "eval")
    assert len(cases) == 50
    assert Counter(c["case_type"] for c in cases) == dict(generate_samples.EVAL_MIX)


def test_every_file_is_distinct_and_allowlisted(samples):
    files = list(samples.glob("*/*.png"))
    hashes = {allowlist.digest(f.read_bytes()) for f in files}
    assert len(files) == len(hashes) == 50 + 24 + 2
    assert hashes == allowlist.load(samples / "manifest.json")


def test_identifiers_are_obviously_fake(samples):
    for case in load_cases(samples, "eval"):
        number = case["truth"].get("id_number")
        assert number is None or number.startswith("SAMPLE-")


@pytest.mark.parametrize("folder", ["dev", "eval", "demo"])
def test_sharpness_separates_blurry_from_clear(samples, folder):
    labels = {c["file"]: c["case_type"] for c in load_cases(samples, folder)} if folder != "demo" else {}
    for path in (samples / folder).glob("*.png"):
        score = image_quality.sharpness(path.read_bytes())
        blurry = labels.get(path.name) == "blurry"
        assert (score < config.SHARPNESS_MIN) is blurry, f"{folder}/{path.name}: {score}"


@pytest.mark.parametrize("folder", ["dev", "eval"])
def test_checks_agree_with_labels_given_perfect_reading(samples, folder):
    """Consistency only: assumes the fields are read perfectly. Not a detection rate."""
    wrong = []
    for case in load_cases(samples, folder):
        data = (samples / folder / case["file"]).read_bytes()
        result = checks.run_checks(
            Extraction(**case["truth"]), case["required_doc_type"], case["merchant"]["business_name"],
            case["merchant"]["owner_name"], image_quality.sharpness(data), TODAY)
        found = {f.code for f in result.findings}
        if result.route != case["expected_route"] or not set(case["expected_codes"]) <= found:
            wrong.append((case["id"], case["case_type"], result.route, sorted(found)))
    assert not wrong
