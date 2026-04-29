"""Hash-based loop detector (D5).

Hashes `(normalized_query, sorted_top_3_urls)`. If the same fingerprint
recurs within a turn, the second call is treated as a loop and its
results are coerced to empty by the runner.
"""
from __future__ import annotations

import hashlib


class LoopDetector:
    def __init__(self) -> None:
        self.seen: set[str] = set()

    def _hash(self, query: str, top_urls: list[str]) -> str:
        normalized = query.lower().strip()
        urls_key = "|".join(sorted(top_urls[:3]))
        return hashlib.sha256(f"{normalized}::{urls_key}".encode()).hexdigest()[:16]

    def check_and_record(self, query: str, top_urls: list[str]) -> bool:
        """Return True iff this fingerprint has been seen before this turn."""
        h = self._hash(query, top_urls)
        if h in self.seen:
            return True
        self.seen.add(h)
        return False
