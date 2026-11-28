"""Guards against committing credentials (see docs/DECISIONS.md D-13)."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_KEYS = ("KAFKA_USERNAME", "KAFKA_PASSWORD")


def test_env_example_has_blank_secrets():
    text = (ROOT / ".env.example").read_text()
    for key in SECRET_KEYS:
        m = re.search(rf"^{key}=(.*)$", text, re.M)
        assert m is not None, f"{key} missing from .env.example"
        assert m.group(1).strip() == "", f"{key} must be blank in .env.example (it is committed)"


def test_no_tracked_env_or_credential_files():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    banned = [f for f in tracked if f == ".env" or (f.startswith(".env.") and f != ".env.example")]
    banned += [f for f in tracked if f.startswith("data/") or f.endswith("demo_credentials.md")]
    assert banned == []
