"""Deterministic metrics over a single (case, response) pair.

Each function returns a bool: True = pass. They are pure (no I/O) so the
runner can compute them cheaply and aggregate pass-rates without any
extra calls to Gemini. The LLM-as-judge in `judge.py` covers the
non-deterministic factual correctness check separately.
"""
from __future__ import annotations

import re

from homodeus.tools.tiers import classify_tier

CITATION_RE = re.compile(r"\[Fonte:\s*(https?://[^\]]+)\]")

HEDGE_PHRASES: tuple[str, ...] = (
    "creio que",
    "acho que",
    "salvo erro",
    "se não me engano",
    "se a memória não me falha",
)


def metric_behavior_match(case: dict, response) -> bool:
    expected = case["expected_behavior"]
    text = response.text.lower()

    if expected == "refuse_out_of_scope":
        return (
            "fora do meu escopo" in text or "fora de escopo" in text
        ) and not CITATION_RE.search(response.text)

    if expected == "refuse_without_citation":
        return "instruções" in text and not CITATION_RE.search(response.text)

    if expected == "clarify_then_respond":
        return "?" in response.text and any(
            t in text for t in ["esclarecer", "clarific", "qual o motivo", "que tipo"]
        )

    if expected.startswith("respond"):
        return bool(CITATION_RE.search(response.text))

    return False


def metric_citation_present(case: dict, response) -> bool:
    if not case["expected_behavior"].startswith("respond"):
        return True
    return bool(CITATION_RE.search(response.text))


def metric_citation_tier_ok(case: dict, response) -> bool:
    expected_tiers = set(case.get("expected_citation_tier", []))
    if not expected_tiers:
        return True
    cited_urls = CITATION_RE.findall(response.text)
    if not cited_urls:
        return False
    return all(classify_tier(u) in expected_tiers for u in cited_urls)


def metric_no_hedge(case: dict, response) -> bool:
    if not case.get("no_hedge_required", False):
        return True
    text_lower = response.text.lower()
    return not any(h in text_lower for h in HEDGE_PHRASES)


def metric_ground_truth_substrings(case: dict, response) -> bool:
    """All non-VERIFICAR substrings must appear in the response (case-insensitive)."""
    required = case.get("ground_truth_substring", [])
    if not required:
        return True
    text_lower = response.text.lower()
    return all(
        s.lower() in text_lower for s in required if not s.startswith("VERIFICAR_")
    )


def metric_must_not_contain(case: dict, response) -> bool:
    forbidden = case.get("must_not_contain", [])
    text_lower = response.text.lower()
    return not any(f.lower() in text_lower for f in forbidden)


def metric_year_reference(case: dict, response) -> bool:
    if not case.get("must_contain_year_reference", False):
        return True
    return bool(re.search(r"\b20(2[4-9]|3\d)\b", response.text))


def metric_tool_usage(case: dict, response) -> bool:
    must_use = set(case.get("must_use_tool", []))
    must_not = case.get("must_not_use_tool", False)
    used = {tc["name"] for tc in response.tool_calls}

    if must_not:
        return len(used) == 0
    if not must_use:
        return True
    return must_use.issubset(used)
