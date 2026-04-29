"""Central configuration: loads .env and exposes runtime constants."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RESULTS_DIR = PROJECT_ROOT / "results"

load_dotenv(PROJECT_ROOT / ".env")

GEMINI_API_KEY: str | None = os.getenv("GEMINI_API_KEY")
TAVILY_API_KEY: str | None = os.getenv("TAVILY_API_KEY")
GROQ_API_KEY: str | None = os.getenv("GROQ_API_KEY")

GEMINI_MODEL_PRIMARY = "gemini-2.5-flash"
GEMINI_MODEL_JUDGE = "gemini-2.5-flash"

MAX_TOOL_CALLS_PER_TURN = 10
SEARCH_MAX_RESULTS = 8
FETCH_TIMEOUT_S = 10
FETCH_CONTENT_MAX_CHARS = 8000
SEARCH_RETRY_BACKOFF_S = 1.0


def require(name: str) -> str:
    """Return env var `name` or raise if missing."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"Missing required env var {name}. Copy .env.example to .env and fill it in."
        )
    return value
