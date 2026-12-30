import pytest

from unblock.names import compare


@pytest.mark.parametrize("document, business", [
    ("LOTUS LANE TRADERS", "Lotus Lane Traders"),
    ("M/s Lotus Lane Traders", "Lotus Lane Traders"),
    ("M/S. Lotus Lane Traders", "Lotus Lane Traders"),
    ("Lotus Lane Pvt. Ltd.", "Lotus Lane Private Limited"),
    ("Lotus & Lane", "Lotus and Lane"),
    ("LotusLane Traders", "Lotus Lane Traders"),
    ("Lotus Lane, L.L.P.", "Lotus Lane LLP"),
    ("  Lotus   Lane-Traders ", "Lotus Lane Traders"),
])
def test_harmless_variations_match(document, business):
    assert compare(document, business) == "match"


@pytest.mark.parametrize("document, business", [
    ("Lotus Lane Trader", "Lotus Lane Traders"),  # typo
    ("Lotus Lane", "Lotus Lane Traders"),  # word dropped
    ("Lotus Lane Traders Private Limited", "Lotus Lane Traders"),  # different legal entity
    ("", "Lotus Lane Traders"),
])
def test_close_names_go_to_a_human(document, business):
    assert compare(document, business) == "review"


def test_owner_name_goes_to_a_human():
    assert compare("Asha Verma", "Lotus Lane Traders", "Asha Verma") == "review"


def test_unrelated_name_is_a_mismatch():
    assert compare("Bluepeak Software Solutions", "Lotus Lane Handicrafts", "Asha Verma") == "mismatch"


def test_hindi_vowel_marks_are_kept():
    assert compare("कमल ट्रेडर्स", "कमल ट्रेडर्स") == "match"
    assert compare("कमल", "कमला") != "match"
