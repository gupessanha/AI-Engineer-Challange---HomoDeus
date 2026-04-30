"""Comparative markdown report between eval JSON outputs.

Usage:
    # 2-way (legacy)
    python -m eval.report v1.json v2.json [out.md]

    # N-way with labels (each run is "label:path")
    python -m eval.report v1-flash:run1.json v2-flash:run2.json v2-pro:run3.json [out.md]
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


def generate_report_multi(
    runs: list[tuple[str, str]], out_path: str = DEFAULT_OUT
) -> str:
    """N-way comparison. `runs` is a list of (label, json_path).

    Useful to separate orthogonal effects — e.g. (v1+Flash, v2+Flash, v2+Pro)
    isolates the prompt-version effect from the model-tier effect.
    """
    loaded: list[tuple[str, dict]] = []
    for label, path in runs:
        with open(path, encoding="utf-8") as f:
            loaded.append((label, json.load(f)))

    if not loaded:
        raise ValueError("no runs provided")

    metric_names = list(loaded[0][1]["summary"]["pass_rate_per_metric"].keys())
    categories = list(loaded[0][1]["summary"]["category_breakdown"].keys())
    case_count = loaded[0][1]["summary"]["total_cases"]

    md = f"""# HomoDeus Eval Report

Generated: {datetime.now().isoformat()}

Comparing {len(loaded)} runs over {case_count} cases:

"""
    for label, data in loaded:
        s = data["summary"]
        md += (
            f"- **{label}**: prompt hash `{s['prompt_hash']}` · "
            f"errored {s.get('errored_cases', 0)} · "
            f"judge correct {s['judge_correct_rate']:.0%}\n"
        )

    md += "\n## Summary — pass rate per metric\n\n"
    headers = ["Metric"] + [label for label, _ in loaded]
    md += "| " + " | ".join(headers) + " |\n"
    md += "|" + "|".join(["---"] * len(headers)) + "|\n"
    for m in metric_names:
        row = [m]
        for _, data in loaded:
            row.append(f"{data['summary']['pass_rate_per_metric'][m]:.0%}")
        md += "| " + " | ".join(row) + " |\n"

    judge_row = ["**factual correctness (LLM-judge)**"]
    for _, data in loaded:
        judge_row.append(f"**{data['summary']['judge_correct_rate']:.0%}**")
    md += "| " + " | ".join(judge_row) + " |\n"

    md += "\n## Category breakdown\n\n"
    md += "| Category | " + " | ".join(label for label, _ in loaded) + " |\n"
    md += "|" + "|".join(["---"] * (len(loaded) + 1)) + "|\n"
    for cat in categories:
        row = [cat]
        for _, data in loaded:
            row.append(f"{data['summary']['category_breakdown'].get(cat, 0):.0%}")
        md += "| " + " | ".join(row) + " |\n"

    md += "\n## Per-case verdicts\n\n"
    md += "| Case | Question (truncated) | " + " | ".join(label for label, _ in loaded) + " |\n"
    md += "|" + "|".join(["---"] * (len(loaded) + 2)) + "|\n"
    case_ids = [r["case_id"] for r in loaded[0][1]["results"]]
    for cid in case_ids:
        question = ""
        cells: list[str] = []
        for _, data in loaded:
            r = next((x for x in data["results"] if x["case_id"] == cid), None)
            if r is None:
                cells.append("—")
                continue
            if not question:
                question = r["question"][:55] + "…" if len(r["question"]) > 55 else r["question"]
            mark = "✅" if r["judgment"]["correct"] else "❌"
            if "error" in r:
                mark = "⚠️"
            cells.append(mark)
        md += f"| {cid} | {question} | " + " | ".join(cells) + " |\n"

    md += "\n## Per-case detail\n\n"
    for cid in case_ids:
        md += f"### {cid}\n\n"
        for label, data in loaded:
            r = next((x for x in data["results"] if x["case_id"] == cid), None)
            if r is None:
                continue
            jc = r["judgment"]["correct"]
            mark = "✅" if jc else "❌"
            tools = ", ".join(tc["name"] for tc in r["tool_calls"]) or "—"
            reason = r["judgment"].get("reasoning", "")
            md += f"**{label}** {mark} — tools: `{tools}`\n\n"
            md += f"> {reason}\n\n"
        md += "---\n\n"

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(md, encoding="utf-8")
    return out_path


def _parse_run_arg(arg: str) -> tuple[str, str] | None:
    """Return (label, path) if `arg` is `label:path`, else None."""
    if ":" not in arg:
        return None
    label, _, path = arg.partition(":")
    if not label or not path:
        return None
    if path.endswith(".md"):
        return None
    return label, path


def _main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(
            "Usage:\n"
            "  python -m eval.report <v1.json> <v2.json> [out.md]\n"
            "  python -m eval.report <label1:run1.json> ... <labelN:runN.json> [out.md]",
            file=sys.stderr,
        )
        return 1

    args = argv[1:]
    out = DEFAULT_OUT
    if args[-1].endswith(".md"):
        out = args[-1]
        args = args[:-1]

    labelled = [_parse_run_arg(a) for a in args]
    if all(p is not None for p in labelled):
        runs = [p for p in labelled if p is not None]
        written = generate_report_multi(runs, out)
    elif len(args) == 2:
        written = generate_report(args[0], args[1], out)
    else:
        print(
            "Mixed mode not supported. Either all args are `label:path` "
            "or exactly two unlabeled JSON paths.",
            file=sys.stderr,
        )
        return 1

    print(f"Wrote {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
