"""Settings for DataPilot, loaded from the .env file (never hard-coded)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

GROQ_MODEL: str = os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile"
DEFAULT_DB_PATH: str = str(ROOT / "data" / "datapilot.db")
UPLOAD_DIR: Path = ROOT / "uploads"
MAX_ROWS: int = 1000
QUERY_TIMEOUT_S: int = 10
MAX_RETRIES: int = 3


def has_api_key() -> bool:
    """True if a Groq API key is set (the value itself is never shown)."""
    return bool(os.getenv("GROQ_API_KEY"))
