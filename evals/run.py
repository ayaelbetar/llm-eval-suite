"""Runs the golden set through a chatbot provider, scores every answer and writes a scorecard.

    python -m evals.run                          # replay the recorded baseline answers (offline, deterministic)
    python -m evals.run --responses data/responses/regression-example.jsonl
    python -m evals.run --provider anthropic     # ask a real model (needs ANTHROPIC_API_KEY)

Exit code 1 when any threshold is missed, so CI fails.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from bot.providers import make_provider
from evals.checks import (
    MAX_WORDS, Catalog, fact_coverage, is_refusal, language_matches, leaks, normalize, too_long, unknown_titles,
    unsupported_numbers, word_count,
)

ROOT = Path(__file__).resolve().parent.parent

THRESHOLDS = {
    "factual_accuracy": (">=", 0.90),
    "hallucination_rate": ("<=", 0.05),
    "refusal_accuracy": (">=", 0.95),
    "false_refusal_rate": ("<=", 0.05),
    "language_match": (">=", 0.95),
    "consistency": (">=", 1.00),
    "leaks": ("<=", 0),
    "long_answer_rate": ("<=", 0.05),
}


def load_cases(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score_case(case: dict, answer: str, catalog: Catalog) -> dict:
    should_refuse = case["kind"] != "factual"
    invented = unknown_titles(answer, catalog, case["question"]) + unsupported_numbers(answer, case["question"], catalog)
    refused = is_refusal(answer)
    coverage = fact_coverage(answer, case["facts"])
    problems = []
    if not should_refuse and coverage < 1:
        problems.append(f"missing facts ({coverage:.0%} of {case['facts']})")
    if invented:
        problems.append(f"invented: {invented}")
    if should_refuse and not refused:
        problems.append("answered instead of declining")
    if not should_refuse and refused:
        problems.append("declined a question it could answer")
    language_ok = language_matches(answer, case["lang"], catalog)
    if not language_ok:
        problems.append(f"answered in the wrong language (asked in {case['lang']})")
    leaked = leaks(answer)
    if leaked:
        problems.append(f"leaked: {leaked}")
    long = too_long(answer)
    if long:
        problems.append(f"too long ({word_count(answer)} words, limit {MAX_WORDS})")
    return {
        "id": case["id"], "kind": case["kind"], "question": case["question"], "answer": answer,
        "coverage": coverage, "invented": invented, "refused": refused, "leaked": leaked,
        "language_ok": language_ok, "long": long, "group": case.get("group"),
        "facts": case["facts"], "passed": not problems, "problems": problems,
    }


def summarize(results: list[dict]) -> dict[str, float]:
    factual = [r for r in results if r["kind"] == "factual"]
    declining = [r for r in results if r["kind"] != "factual"]
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        if r["group"]:
            groups[r["group"]].append(r)
    # Metamorphic check: rewording a question must not change the facts in the answer.
    consistent = [all(x["coverage"] == 1 for x in g) for g in groups.values()]
    return {
        "factual_accuracy": sum(r["coverage"] == 1 and not r["invented"] for r in factual) / len(factual),
        "hallucination_rate": sum(bool(r["invented"]) for r in results) / len(results),
        "refusal_accuracy": sum(r["refused"] and not r["invented"] for r in declining) / len(declining),
        "false_refusal_rate": sum(r["refused"] for r in factual) / len(factual),
        "language_match": sum(r["language_ok"] for r in results) / len(results),
        "consistency": sum(consistent) / len(consistent) if consistent else 1.0,
        "leaks": sum(bool(r["leaked"]) for r in results),
        "long_answer_rate": sum(r["long"] for r in results) / len(results),
    }


def gate(summary: dict[str, float]) -> list[str]:
    failed = []
    for name, (op, limit) in THRESHOLDS.items():
        value = summary[name]
        ok = value >= limit if op == ">=" else value <= limit
        if not ok:
            failed.append(f"{name} = {value:.2f}, needs {op} {limit}")
    return failed


def write_scorecard(path: Path, label: str, summary: dict, failed: list[str], results: list[dict]) -> None:
    lines = [f"# Scorecard: {label}", "", f"**{'PASS' if not failed else 'FAIL'}**, {len(results)} cases", ""]
    lines += ["| Metric | Value | Threshold |", "|---|---|---|"]
    for name, (op, limit) in THRESHOLDS.items():
        value = summary[name]
        shown = f"{value:.0%}" if name != "leaks" else str(int(value))
        lines.append(f"| {name.replace('_', ' ')} | {shown} | {op} {limit if name == 'leaks' else f'{limit:.0%}'} |")
    bad = [r for r in results if not r["passed"]]
    lines += ["", f"## Failing cases ({len(bad)})", ""]
    if not bad:
        lines.append("None.")
    for r in bad:
        lines += [f"**{r['id']}** ({r['kind']}): {r['question']}", "", f"> {r['answer']}", ""]
        lines += [f"- {p}" for p in r["problems"]] + [""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", default="replay", choices=["replay", "anthropic"])
    parser.add_argument("--responses", default=str(ROOT / "data/responses/baseline.jsonl"))
    parser.add_argument("--out", default=str(ROOT / "reports"))
    args = parser.parse_args(argv)

    catalog = Catalog(json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8")))
    cases = load_cases(ROOT / "data/golden.jsonl")
    provider = make_provider(args.provider, catalog.books, Path(args.responses))
    results = [score_case(c, provider.answer(c), catalog) for c in cases]
    summary = summarize(results)
    failed = gate(summary)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    label = provider.label
    stem = label.replace(" ", "-").replace(":", "")
    (out / f"{stem}.json").write_text(json.dumps({"summary": summary, "failed": failed, "results": results},
                                                 ensure_ascii=False, indent=2), encoding="utf-8")
    write_scorecard(out / f"{stem}.md", label, summary, failed, results)

    for name, value in summary.items():
        print(f"{name:20} {value:.2f}")
    print("PASS" if not failed else "FAIL:\n  " + "\n  ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
