"""Tables behind the plots, the dashboard and the report. Reads only the JSONL files."""
import math
from pathlib import Path

import pandas as pd

from .cost import PHASES
from .records import load_all

DIFFICULTIES = ("simple", "moderate", "challenging")


def load_frame(results_dir: Path) -> tuple[pd.DataFrame, list[str]]:
    """One row per record, plus warnings the reader must see.

    Conditions are compared only on questions that all of them answered.
    """
    records = load_all(results_dir)
    if not records:
        raise FileNotFoundError(f"no records in {results_dir}/*.jsonl")
    df = pd.DataFrame([{
        "question_id": r["question_id"], "condition": r["condition"],
        "difficulty": r.get("difficulty", "unknown"), "correct": bool(r["correct"]),
        "latency_s": r["latency_s"], "calls": r["calls"],
        "tokens_in": sum(t["in"] for t in r["tokens"].values()),
        "tokens_out": sum(t["out"] for t in r["tokens"].values()),
        "usd": sum(r["cost"].values()), "escalated": bool(r.get("escalated", False)),
        "status": r.get("status", ""),
        **{f"usd_{p}": r["cost"].get(p, 0.0) for p in PHASES},
        **{f"tokens_{p}": sum(r["tokens"].get(p, {}).values()) for p in PHASES},
        **{f"calls_{p}": r["calls_by_phase"].get(p, 0) if "calls_by_phase" in r else float("nan")
           for p in PHASES},
    } for r in records])

    warnings = []
    present = sorted(df["condition"].unique())
    if absent := [c for c in "ABCDE" if c not in present]:
        warnings.append(f"No results for condition(s) {', '.join(absent)}.")
    ids = df.groupby("condition")["question_id"].agg(set)
    common = set.intersection(*ids)
    if any(len(s) != len(common) for s in ids):
        counts = ", ".join(f"{c}: {len(s)}" for c, s in ids.items())
        warnings.append(f"Conditions cover different questions ({counts}); "
                        f"comparing only the {len(common)} they share.")
        df = df[df["question_id"].isin(common)]
    # The 30 s gold limit depends on the machine: on Member 2's Colab run gold timed
    # out for 575, 577 and 701; here only 701 does. A question whose gold failed in
    # any condition is not scorable for all of them, so it leaves the comparison.
    bad = sorted(set(df.loc[df["status"] == "reference_failed", "question_id"]))
    if bad:
        warnings.append(f"Gold SQL failed (timeout) in at least one condition for question(s) "
                        f"{', '.join(map(str, bad))}; excluded from every condition.")
        df = df[~df["question_id"].isin(bad)]
    if df.empty:
        raise ValueError("the conditions have no question in common")
    return df.reset_index(drop=True), warnings


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for a proportion."""
    p = successes / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return mid - half, mid + half


def _accuracy(g: pd.DataFrame) -> dict:
    low, high = wilson(int(g["correct"].sum()), len(g))
    return {"questions": len(g), "correct": int(g["correct"].sum()),
            "accuracy": g["correct"].mean(), "acc_low": low, "acc_high": high}


def summary(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame([{
        "condition": c, **_accuracy(g),
        "usd_per_question": g["usd"].mean(), "usd_total": g["usd"].sum(),
        "tokens_in_per_question": g["tokens_in"].mean(),
        "tokens_out_per_question": g["tokens_out"].mean(),
        "calls_per_question": g["calls"].mean(),
        "latency_median_s": g["latency_s"].median(), "latency_p95_s": g["latency_s"].quantile(0.95),
        "escalated_share": g["escalated"].mean(),
    } for c, g in df.groupby("condition")])


def phase_breakdown(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame([{
        "condition": c, "phase": p, "usd_per_question": g[f"usd_{p}"].mean(),
        "tokens_per_question": g[f"tokens_{p}"].mean(), "calls_per_question": g[f"calls_{p}"].mean(),
    } for c, g in df.groupby("condition") for p in PHASES])


def difficulty_breakdown(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame([{
        "difficulty": d, "condition": c, **_accuracy(g), "usd_per_question": g["usd"].mean(),
        "escalated_share": g["escalated"].mean(),
    } for d in DIFFICULTIES for c, g in df[df["difficulty"] == d].groupby("condition")])
