"""Per-turn tool-call budget (D5: max 10 calls per turn)."""
from __future__ import annotations


class TurnBudget:
    def __init__(self, max_calls: int = 10):
        self.max_calls = max_calls
        self.count = 0

    def consume(self) -> bool:
        """Increment counter. Return True iff this call is within budget."""
        self.count += 1
        return self.count <= self.max_calls

    def remaining(self) -> int:
        return max(0, self.max_calls - self.count)
