"""Paired comparisons and vote/escalation breakdown for the report.

Reads the same JSONL files and exclusions as `src.orchestration.plots` and writes
results/figures/paired.md. Run:  python -m experiments.paired_analysis
"""
import json
from collections import Counter
from math import comb
from pathlib import Path

from src.orchestration.analysis import load_frame

RESULTS = Path("results")
PAIRS = [("E", "A"), ("D", "A"), ("E", "B"), ("D", "B"), ("C", "B"), ("E", "D")]


def mcnemar_exact(only_a: int, only_b: int) -> float:
    """Two-sided exact McNemar p-value (binomial test on the discordant pairs)."""
    n, k = only_a + only_b, min(only_a, only_b)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def main() -> None:
    df, warnings = load_frame(RESULTS)
    wide = df.pivot_table(index="question_id", columns="condition", values="correct",
                          aggfunc="first").astype(bool)
    kept = set(wide.index)
    lines = ["# Paired analysis", "", f"Questions: {len(wide)}", *[f"Warning: {w}" for w in warnings], "",
             "| A | B | only A right | only B right | exact McNemar p |", "| --- | --- | --- | --- | --- |"]
    for a, b in PAIRS:
        x, y = int((wide[a] & ~wide[b]).sum()), int((~wide[a] & wide[b]).sum())
        lines.append(f"| {a} | {b} | {x} | {y} | {mcnemar_exact(x, y):.3f} |")

    d = {r["question_id"]: r for r in map(json.loads, (RESULTS / "condition_D.jsonl").open())
         if r["question_id"] in kept}
    e = {r["question_id"]: r for r in map(json.loads, (RESULTS / "condition_E.jsonl").open())
         if r["question_id"] in kept}
    clear = [r for r in d.values() if not r["escalation_reason"]]
    weak = [r for r in d.values() if r["escalation_reason"]]
    esc = [q for q, r in e.items() if r["escalated"]]
    lines += ["", "## Voting and escalation (D, E)", "",
              f"- k: {dict(sorted(Counter(r['k'] for r in d.values()).items()))}",
              f"- linking fallbacks: {sum(bool(r.get('linking_fallback')) for r in d.values())}",
              f"- clear majority: {len(clear)} questions, {sum(r['correct'] for r in clear)} correct",
              f"- no clear majority: {len(weak)} questions, {sum(r['correct'] for r in weak)} correct",
              f"- reasons: {dict(Counter(r['escalation_reason'].split(':')[0] for r in weak))}",
              f"- E escalated {len(esc)}: fixed {sum(e[q]['correct'] and not d[q]['correct'] for q in esc)}, "
              f"broke {sum(d[q]['correct'] and not e[q]['correct'] for q in esc)}"]
    out = RESULTS / "figures" / "paired.md"
    out.write_text("\n".join(lines) + "\n")
    print(out.read_text())


if __name__ == "__main__":
    main()
