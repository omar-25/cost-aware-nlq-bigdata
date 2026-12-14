"""Charts and tables for the report.   python -m src.orchestration.plots [results_dir]

Writes PNGs, a CSV per chart and a Markdown summary to <results_dir>/figures/.
"""
import sys
from pathlib import Path

import matplotlib
import pandas as pd
from matplotlib.figure import Figure

from . import analysis
from .cost import PHASES
from .run import ROOT

# Colourblind-checked order; a phase keeps its colour in every chart.
PHASE_COLORS = dict(zip(PHASES, ("#257de0", "#f47230", "#00b894", "#f2a600")))
BLUE, INK, MUTED, GRID, AXIS = "#257de0", "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SETUPS = {"A": "Strong, full schema", "B": "Cheap, full schema", "C": "Cheap + linking",
          "D": "k cheap + voting", "E": "D + escalation"}
matplotlib.rcParams.update({"font.family": "sans-serif", "font.size": 10, "text.color": INK,
                            "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED})


def _style(ax, grid: str) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(AXIS)
    ax.grid(axis=grid, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def _title(ax, title: str, subtitle: str) -> None:
    ax.set_title(title, loc="left", fontsize=13, fontweight="bold", pad=26)
    ax.text(0, 1.03, subtitle, transform=ax.transAxes, color=MUTED, fontsize=9.5)


def cost_vs_accuracy(summary: pd.DataFrame) -> Figure:
    fig = Figure(figsize=(7.5, 5), layout="constrained")
    ax = fig.subplots()
    x, y = summary["usd_per_question"] * 1000, summary["accuracy"] * 100
    errors = [y - summary["acc_low"] * 100, summary["acc_high"] * 100 - y]
    ax.errorbar(x, y, yerr=errors, fmt="none", ecolor=AXIS, elinewidth=1.5, zorder=2)
    ax.scatter(x, y, s=90, color=BLUE, edgecolor="white", linewidth=2, zorder=3)
    right = x.max() * 1.15 or 1
    for c, xi, yi in zip(summary["condition"], x, y):
        ax.annotate(c, (xi, yi), xytext=(9, 7), textcoords="offset points", fontsize=12,
                    fontweight="bold", zorder=4)
    key = "    ".join(f"{c}: {SETUPS[c]}" for c in summary["condition"] if c in SETUPS)
    fig.supxlabel(key, fontsize=8.5, color=MUTED)
    ax.set_xlim(0, right)
    ax.set_ylim(max(0, summary["acc_low"].min() * 100 - 5), min(100, summary["acc_high"].max() * 100 + 5))
    ax.set_xlabel("List-price cost per 1,000 questions (USD)")
    ax.set_ylabel("Execution accuracy (%)")
    _style(ax, "both")
    _title(ax, "Cost versus accuracy",
           f"{int(summary['questions'].iloc[0])} questions per condition, bars show 95% intervals")
    return fig


def phase_cost(phases: pd.DataFrame) -> Figure:
    wide = phases.pivot(index="condition", columns="phase", values="usd_per_question")[list(PHASES)] * 1000
    fig = Figure(figsize=(7.5, 0.6 * len(wide) + 2.2), layout="constrained")
    ax = fig.subplots()
    left = pd.Series(0.0, index=wide.index)
    for p in PHASES:
        ax.barh(wide.index, wide[p], left=left, height=0.5, color=PHASE_COLORS[p],
                edgecolor="white", linewidth=1.5, label=p.capitalize())
        left += wide[p]
    for c, total in left.items():
        ax.annotate(f"${total:.2f}", (total, c), xytext=(5, 0), textcoords="offset points", va="center")
    ax.invert_yaxis()
    ax.set_xlim(0, left.max() * 1.15 or 1)
    ax.set_xlabel("List-price cost per 1,000 questions (USD)")
    _style(ax, "x")
    _title(ax, "Where the money goes", "Mean cost by pipeline phase")
    fig.legend(*ax.get_legend_handles_labels(), loc="outside lower center", ncols=4, frameon=False)
    return fig


def difficulty_accuracy(difficulty: pd.DataFrame) -> Figure:
    levels = [d for d in analysis.DIFFICULTIES if d in set(difficulty["difficulty"])]
    fig = Figure(figsize=(9, 3.8), layout="constrained")
    axes = fig.subplots(1, len(levels), sharey=True, squeeze=False)[0]
    for ax, level in zip(axes, levels):
        g = difficulty[difficulty["difficulty"] == level]
        y = g["accuracy"] * 100
        ax.bar(g["condition"], y, width=0.5, color=BLUE, zorder=2)
        ax.errorbar(g["condition"], y, yerr=[y - g["acc_low"] * 100, g["acc_high"] * 100 - y],
                    fmt="none", ecolor=MUTED, elinewidth=1.2, zorder=3)
        ax.set_title(f"{level.capitalize()} (n={int(g['questions'].iloc[0])})", loc="left", fontsize=10.5)
        ax.set_ylim(0, 100)
        _style(ax, "y")
    axes[0].set_ylabel("Execution accuracy (%)")
    fig.suptitle("Accuracy by question difficulty, with 95% intervals", x=0.01, ha="left",
                 fontsize=13, fontweight="bold")
    return fig


def markdown_table(df: pd.DataFrame) -> str:
    def cell(v):
        return f"{v:.4g}" if isinstance(v, float) else str(v)
    rows = [list(df.columns), ["---"] * len(df.columns), *(map(cell, r) for r in df.itertuples(index=False))]
    return "\n".join("| " + " | ".join(r) + " |" for r in rows)


def write_all(results_dir: Path) -> list[str]:
    df, warnings = analysis.load_frame(results_dir)
    out = results_dir / "figures"
    out.mkdir(exist_ok=True)
    report = ["# Numbers for the report", "", "Generated from the JSONL files by `plots.py`.", "",
              *(f"**Warning:** {w}" for w in warnings)]
    for name, table, draw in (
            ("cost_vs_accuracy", analysis.summary(df), cost_vs_accuracy),
            ("phase_cost", analysis.phase_breakdown(df), phase_cost),
            ("difficulty_accuracy", analysis.difficulty_breakdown(df), difficulty_accuracy)):
        draw(table).savefig(out / f"{name}.png", dpi=200)
        table.to_csv(out / f"{name}.csv", index=False)
        report += ["", f"## {name}", "", markdown_table(table)]
    (out / "numbers.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    return warnings


def main() -> None:
    results = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results"
    try:
        warnings = write_all(results)
    except (FileNotFoundError, ValueError) as err:
        sys.exit(f"ERROR: {err}")
    for w in warnings:
        print("WARNING:", w)
    print("wrote", results / "figures")


if __name__ == "__main__":
    main()
