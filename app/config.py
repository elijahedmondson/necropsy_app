"""Application configuration.

Everything that differs between a laptop and a shared server is read from the
environment, so the same code runs in both places.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("NECROPSY_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

PHOTO_DIR = Path(os.environ.get("NECROPSY_PHOTO_DIR", DATA_DIR / "photos"))
PHOTO_DIR.mkdir(parents=True, exist_ok=True)

# SQLite by default. Point NECROPSY_DATABASE_URL at Postgres to move the study
# onto a shared host without touching application code, e.g.
#   postgresql+psycopg://user:pass@host:5432/necropsy
DATABASE_URL = os.environ.get(
    "NECROPSY_DATABASE_URL", f"sqlite:///{DATA_DIR / 'necropsy.db'}"
)

# A stable secret keeps people logged in across restarts. If none is supplied a
# random one is generated and stored beside the database.
_secret_file = DATA_DIR / "secret_key.txt"


def _load_secret() -> str:
    env = os.environ.get("NECROPSY_SECRET_KEY")
    if env:
        return env
    if _secret_file.exists():
        return _secret_file.read_text(encoding="utf-8").strip()
    value = secrets.token_urlsafe(48)
    _secret_file.write_text(value, encoding="utf-8")
    try:
        os.chmod(_secret_file, 0o600)
    except OSError:
        pass
    return value


SECRET_KEY = _load_secret()

SESSION_COOKIE = "necropsy_session"
SESSION_MAX_AGE = int(os.environ.get("NECROPSY_SESSION_HOURS", "12")) * 3600

STUDY_NAME = os.environ.get("NECROPSY_STUDY_NAME", "NASA GCR Outbred Mouse Study")
STUDY_SHORT = os.environ.get("NECROPSY_STUDY_SHORT", "NASA GCR")

# Mice are followed to this age; the dashboard counts down to it.
STUDY_ENDPOINT_AGE_DAYS = int(os.environ.get("NECROPSY_ENDPOINT_AGE_DAYS", "800"))

# Attachment B calls for the full frozen-tissue set from ten mice per group.
BIOBANK_SATELLITE_PER_GROUP = int(os.environ.get("NECROPSY_SATELLITE_N", "10"))

# Serial echocardiography target per sex per group (optional deliverable).
ECHO_TARGET_PER_SEX_PER_GROUP = int(os.environ.get("NECROPSY_ECHO_N", "30"))
