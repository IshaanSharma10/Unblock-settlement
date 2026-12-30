from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"
MANIFEST_PATH = SAMPLES_DIR / "manifest.json"
UPLOADS_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "unblock.db"
REVIEWER_TOKEN_PATH = DATA_DIR / "reviewer_token.txt"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

# Internal values. Never send any of these to the merchant.
NAME_REVIEW_SIMILARITY = 0.75  # at or above this, a non-matching name goes to the reviewer
SHARPNESS_MIN = 60  # below this, the image is treated as unreadable
MAX_FAILED_UPLOADS = 3  # then the case goes to the reviewer so nobody is stuck
