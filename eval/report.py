"""Comparative markdown report between two eval JSON outputs.

Usage:
    python -m eval.report results/eval_<v1hash>_<ts>.json results/eval_<v2hash>_<ts>.json
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_OUT = "results/REPORT.md"


def generate_report(
    v1_path: str, v2_path: str, out_path: str = DEFAULT_OUT
) -> str:
    with open(v1_path, encoding="utf-8") as f:
        v1 = json.load(f)
    with open(v2_path, encoding="utf-8") as f:
        v2 = json.load(f)

    md = f"""# HomoDeus Eval Report

Generated: {datetime.now().isoformat()}

Comparing prompt versions:
- **v1**: hash `{v1['summary']['prompt_hash']}`
- **v2**: hash `{v2['summary']['prompt_hash']}`

## Summary

| Metric | v1 | v2 | Δ |
|---|---|---|---|
"""
    for m in v1["summary"]["pass_rate_per_metric"]:
        v1r = v1["summary"]["pass_rate_per_metric"][m]
        v2r = v2["summary"]["pass_rate_per_metric"].get(m, 0)
        delta = v2r - v1r
        md += f"| {m} | {v1r:.0%} | {v2r:.0%} | {delta:+.0%} |\n"

    j1 = v1["summary"]["judge_correct_rate"]
    j2 = v2["summary"]["judge_correct_rate"]
    md += (
        f"| **factual correctness (LLM-judge)** | "
        f"{j1:.0%} | {j2:.0%} | {j2 - j1:+.0%} |\n"
    )

    md += "\n## Category breakdown\n\n| Category | v1 | v2 |\n|---|---|---|\n"
    for cat in v1["summary"]["category_breakdown"]:
        v1r = v1["summary"]["category_breakdown"][cat]
        v2r = v2["summary"]["category_breakdown"].get(cat, 0)
        md += f"| {cat} | {v1r:.0%} | {v2r:.0%} |\n"

    md += "\n## Per-case detail\n\n"
    for v1c, v2c in zip(v1["results"], v2["results"]):
        md += f"### {v1c['case_id']} — {v1c['question']}\n\n"
        md += f"**v1 (excerpt):** {v1c['response_text'][:300]}...\n\n"
        md += f"**v2 (excerpt):** {v2c['response_text'][:300]}...\n\n"
        md += f"v1 judgment: {v1c['judgment']}\n\n"
        md += f"v2 judgment: {v2c['judgment']}\n\n---\n\n"

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(md, encoding="utf-8")
    return out_path


def _main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(
            "Usage: python -m eval.report <v1.json> <v2.json> [out.md]",
            file=sys.stderr,
        )
        return 1
    v1, v2 = argv[1], argv[2]
    out = argv[3] if len(argv) > 3 else DEFAULT_OUT
    written = generate_report(v1, v2, out)
    print(f"Wrote {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
