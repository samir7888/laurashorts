"""
Launcher: loads .env, then runs aurashorts.main --no-upload.
Usage:  python run.py [--topic "ADJ|TOPIC|NOUN|search hint"]
"""
import os, sys, re
from pathlib import Path

# --- load .env ---
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        m = re.match(r'^\s*([^#\s][^=]+)=(.+)$', line)
        if m:
            k, v = m.group(1).strip(), m.group(2).strip()
            if v and not v.startswith("your_"):
                os.environ.setdefault(k, v)

# Override model to the working one
os.environ["GEMINI_MODEL"] = "gemini-3.5-flash-lite"
# Keep SOURCE_ORDER from .env, default to tiktok then youtube
if "SOURCE_ORDER" not in os.environ:
    os.environ["SOURCE_ORDER"] = "tiktok,youtube,archive"

# --- hand off to main ---
sys.path.insert(0, str(Path(__file__).parent))
from aurashorts.main import cli
cli()
