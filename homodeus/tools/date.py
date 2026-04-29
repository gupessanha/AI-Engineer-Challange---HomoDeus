"""Current-date tool used to anchor periodic-value lookups (D11.C)."""
from __future__ import annotations

from datetime import date


def get_current_date() -> str:
    """Return today's date as ISO 8601 (`YYYY-MM-DD`)."""
    return date.today().isoformat()
