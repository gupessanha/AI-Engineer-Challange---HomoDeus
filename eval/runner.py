"""Eval harness: runs all cases against a prompt version and writes a JSON.

Pacing:
    Gemini Flash free tier = 10 RPM. 12 cases × N tool calls each can
    blow the budget. INTER_CASE_DELAY_S spaces requests so we stay under
    the limit. Bump to 15s if you see 429s.

Usage:
    python -m eval.runner system_prompt_v2.txt
    python -m eval.runner system_prompt_v2.txt eval/cases.json
"""
from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from homodeus import config
from homodeus.agent.runner import HomoDeusAgent

from .judge import judge_factual_correctness
from .metrics import (
    metric_behavior_match,
    metric_citation_present,
    metric_citation_tier_ok,
    metric_ground_truth_substrings,
    metric_must_not_contain,
    metric_no_hedge,
    metric_tool_usage,
    metric_year_reference,
)

INTER_CASE_DELAY_S = 7
CASE_RETRY_BACKOFF_S = 20
CASE_MAX_RETRIES = 3

DEFAULT_CASES_PATH = "eval/cases.json"


def _compute_metrics(case: dict, response) -> dict[str, bool]:
    return {
        "behavior_match": metric_behavior_match(case, response),
        "citation_present": metric_citation_present(case, response),
        "citation_tier_ok": metric_citation_tier_ok(case, response),
        "no_hedge": metric_no_hedge(case, response),
        "ground_truth": metric_ground_truth_substrings(case, response),
        "must_not_contain": metric_must_not_contain(case, response),
        "year_reference": metric_year_reference(case, response),
        "tool_usage": metric_tool_usage(case, response),
    }


def aggregate(results: list[dict]) -> dict:
    n = len(results)
    metric_names = list(results[0]["metrics"].keys())
    pass_rates = {
        m: sum(r["metrics"][m] for r in results) / n for m in metric_names
    }
    judge_correct = sum(r["judgment"]["correct"] for r in results) / n

    by_category: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        by_category[r["category"]].append(r)

    prompt_hash = next((r["prompt_hash"] for r in results if r["prompt_hash"]), "unknown")
    error_count = sum(1 for r in results if "error" in r)

    return {
        "prompt_hash": prompt_hash,
        "total_cases": n,
        "errored_cases": error_count,
        "pass_rate_per_metric": pass_rates,
        "judge_correct_rate": judge_correct,
        "category_breakdown": {
            cat: sum(r["judgment"]["correct"] for r in rs) / len(rs)
            for cat, rs in by_category.items()
        },
    }


def _run_one_case(prompt_path: str, case: dict) -> dict:
    """Run a single case with up to CASE_MAX_RETRIES on transient errors.

    On final failure, returns a placeholder result so aggregation still
    works and a single bad case doesn't tank the rest of the run.
    """
    last_error: Exception | None = None
    for attempt in range(CASE_MAX_RETRIES + 1):
        try:
            agent = HomoDeusAgent(system_prompt_path=prompt_path)
            response = agent.chat(case["question"])
            metrics = _compute_metrics(case, response)
            if case["expected_behavior"].startswith("respond"):
                judgment = judge_factual_correctness(case, response)
            else:
                judgment = {
                    "correct": metrics["behavior_match"],
                    "reasoning": "deterministic",
                    "confidence": "high",
                }
            return {
                "case_id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "response_text": response.text,
                "tool_calls": response.tool_calls,
                "metrics": metrics,
                "judgment": judgment,
                "prompt_hash": response.prompt_hash,
            }
        except Exception as e:
            last_error = e
            print(
                f"  ⚠ attempt {attempt + 1}/{CASE_MAX_RETRIES + 1} failed: "
                f"{type(e).__name__}: {e}"
            )
            if attempt < CASE_MAX_RETRIES:
                time.sleep(CASE_RETRY_BACKOFF_S)

    err_text = f"[ERRO: {type(last_error).__name__}: {last_error}]"
    error_metrics = {
        m: False
        for m in [
            "behavior_match",
            "citation_present",
            "citation_tier_ok",
            "no_hedge",
            "ground_truth",
            "must_not_contain",
            "year_reference",
            "tool_usage",
        ]
    }
    return {
        "case_id": case["id"],
        "category": case["category"],
        "question": case["question"],
        "response_text": err_text,
        "tool_calls": [],
        "metrics": error_metrics,
        "judgment": {
            "correct": False,
            "reasoning": err_text,
            "confidence": "high",
        },
        "prompt_hash": "",
        "error": err_text,
    }


def run_eval(prompt_path: str, cases_path: str = DEFAULT_CASES_PATH) -> dict:
    with open(cases_path, encoding="utf-8") as f:
        cases = json.load(f)

    results: list[dict] = []
    for i, case in enumerate(cases, 1):
        print(f"[{i}/{len(cases)}] {case['id']}: {case['question'][:60]}...")
        result = _run_one_case(prompt_path, case)
        results.append(result)
        if "error" in result:
            print(f"  ✗ skipped after retries: {result['error'][:120]}")
        else:
            jc = result["judgment"]["correct"]
            print(f"  ✓ judged correct={jc}")

        if i < len(cases):
            time.sleep(INTER_CASE_DELAY_S)

    summary = aggregate(results)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = config.RESULTS_DIR / f"eval_{summary['prompt_hash']}_{timestamp}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(
            {"summary": summary, "results": results},
            f,
            indent=2,
            ensure_ascii=False,
        )

    return {"summary": summary, "out_path": str(out_path)}


def _main(argv: list[str]) -> int:
    prompt_path = argv[1] if len(argv) > 1 else "system_prompt_v2.txt"
    cases_path = argv[2] if len(argv) > 2 else DEFAULT_CASES_PATH
    if not Path(prompt_path).exists():
        print(f"Prompt file not found: {prompt_path}", file=sys.stderr)
        return 1
    if not Path(cases_path).exists():
        print(f"Cases file not found: {cases_path}", file=sys.stderr)
        return 1

    r = run_eval(prompt_path, cases_path)
    print(f"\nSummary: {r['summary']}")
    print(f"Saved to: {r['out_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
