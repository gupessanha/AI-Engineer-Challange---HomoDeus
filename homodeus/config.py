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

# Provider switch. Set LLM_PROVIDER=groq in .env to bypass Gemini entirely
# (useful when the Gemini free-tier daily quota is exhausted).
LLM_PROVIDER: str = (os.getenv("LLM_PROVIDER") or "gemini").lower()

# Agent uses Pro for stronger reasoning / tool selection / instruction following.
# Judge stays on Flash: speed, low variance, less prone to disputing
# pre-cutoff periodic values from its own training. See DESIGN_DECISIONS.md.
GEMINI_MODEL_PRIMARY = os.getenv("GEMINI_MODEL_PRIMARY", "gemini-2.5-pro")
GEMINI_MODEL_JUDGE = os.getenv("GEMINI_MODEL_JUDGE", "gemini-2.5-flash")

# Groq model choices: llama-3.3-70b-versatile is the strongest tool-calling
# model on the free tier (8k token max output, 128k context window).
GROQ_MODEL_PRIMARY = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_MODEL_JUDGE = os.getenv("GROQ_MODEL_JUDGE", GROQ_MODEL_PRIMARY)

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
