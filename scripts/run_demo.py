"""Build the screens if needed, then start the app on one port. Press Ctrl+C to stop."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
sys.path.insert(0, str(ROOT))
from unblock import config  # noqa: E402
from unblock.api import reviewer_token  # noqa: E402


def build_needed() -> bool:
    built = FRONTEND / "dist" / "index.html"
    if not built.exists():
        return True
    sources = [*FRONTEND.glob("src/*"), FRONTEND / "index.html", FRONTEND / "package.json"]
    return max(f.stat().st_mtime for f in sources) > built.stat().st_mtime


def main() -> None:
    if not config.MANIFEST_PATH.exists():
        subprocess.run([sys.executable, "scripts/generate_samples.py"], cwd=ROOT, check=True)
    if build_needed():
        npm = shutil.which("npm")
        if not npm:
            sys.exit("Node.js is needed to build the screens. Install it from https://nodejs.org")
        if not (FRONTEND / "node_modules").exists():
            subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)
        subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)
    print("\nMerchant: http://localhost:8000\nReviewer: http://localhost:8000/reviewer"
          f"\nReviewer access code: {reviewer_token()}\n", flush=True)
    try:
        subprocess.run([sys.executable, "-m", "uvicorn", "unblock.api:app", "--host", "127.0.0.1", "--port", "8000"],
                       cwd=ROOT)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
