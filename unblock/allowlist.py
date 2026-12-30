"""Only files produced by the sample generator may be uploaded."""
import hashlib
import json
from pathlib import Path

from . import config


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load(path: Path | None = None) -> set[str]:
    path = path or config.MANIFEST_PATH
    if not path.exists():
        return set()
    return set(json.loads(path.read_text(encoding="utf-8"))["sha256"])
