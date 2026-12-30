"""Business name comparison, done entirely in code."""
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Literal

from .config import NAME_REVIEW_SIMILARITY

_ABBREVIATIONS = {"pvt": "private", "ltd": "limited"}


def normalise(name: str) -> str:
    text = unicodedata.normalize("NFKC", name).casefold()
    text = re.sub(r"^\s*(m\s*/\s*s\.?|messrs\.?)\s+", "", text)
    text = text.replace("&", " and ")
    text = re.sub(r"[.']", "", text)  # "Pvt." -> "pvt", "L.L.P." -> "llp"
    text = "".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in text)
    return " ".join(_ABBREVIATIONS.get(word, word) for word in text.split())


def same_name(a: str, b: str) -> bool:
    x, y = normalise(a), normalise(b)
    return bool(x) and (x == y or x.replace(" ", "") == y.replace(" ", ""))


def compare(document_name: str, business_name: str, owner_name: str = "") -> Literal["match", "review", "mismatch"]:
    """'review' means a human should look: close, partial, or the owner's personal name."""
    if same_name(document_name, business_name):
        return "match"
    if owner_name and same_name(document_name, owner_name):
        return "review"
    x, y = normalise(document_name), normalise(business_name)
    if not x or not y:
        return "review"
    words_x, words_y = set(x.split()), set(y.split())
    if words_x <= words_y or words_y <= words_x:
        return "review"
    if SequenceMatcher(None, x, y).ratio() >= NAME_REVIEW_SIMILARITY:
        return "review"
    return "mismatch"
