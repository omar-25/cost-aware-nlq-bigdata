"""Data for the dashboard pages. Reads results/*.jsonl and the BIRD dev set; the
pipeline is built once per server and shared by every session."""
import json
import os
from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

from experiments.paired_analysis import PAIRS, mcnemar_exact
from schema_linking.gold_table_extractor import extract_gold_tables
from schema_linking.schema_extractor import extract_schema
from src.orchestration import analysis
from src.orchestration.config import Config
from src.orchestration.records import load_all
from src.orchestration.run import ROOT, build_pipeline, load_env
from src.orchestration.interfaces import Question

RESULTS = ROOT / "results"
BIRD = Path(os.environ.get("BIRD_DIR", ROOT / "data" / "dev_20240627"))
CONDITIONS = {
    "A": "Strong model, full schema",
    "B": "Cheap model, full schema",
    "C": "Linking + 1 cheap call",
    "D": "Linking + k cheap calls + vote",
    "E": "D + escalation when the vote is weak",
}


@st.cache_data(show_spinner="Loading results…")
def frame() -> tuple[pd.DataFrame, list[str]]:
    return analysis.load_frame(RESULTS)


@st.cache_data(show_spinner=False)
def records() -> dict[tuple[str, int], dict]:
    return {(r["condition"], r["question_id"]): r for r in load_all(RESULTS)}


@st.cache_data(show_spinner=False)
def dev() -> dict[int, dict]:
    return {r["question_id"]: r for r in json.loads((BIRD / "dev.json").read_text("utf-8"))}


def summary() -> pd.DataFrame:
    s = analysis.summary(frame()[0])
    s["name"] = s["condition"].map(CONDITIONS)
    s["usd_per_1k"] = s["usd_per_question"] * 1000
    s["tokens_per_question"] = s["tokens_in_per_question"] + s["tokens_out_per_question"]
    return s


def phases() -> pd.DataFrame:
    """$ per 1,000 questions, one column per phase."""
    p = analysis.phase_breakdown(frame()[0])
    wide = p.pivot(index="condition", columns="phase", values="usd_per_question") * 1000
    return wide[["linking", "generation", "retries", "escalation"]].reset_index()


def difficulty() -> pd.DataFrame:
    d = analysis.difficulty_breakdown(frame()[0])
    wide = d.pivot(index="difficulty", columns="condition", values="accuracy") * 100
    return wide.reindex(analysis.DIFFICULTIES).reset_index()


def paired() -> pd.DataFrame:
    df = frame()[0]
    wide = df.pivot_table(index="question_id", columns="condition", values="correct",
                          aggfunc="first").astype(bool)
    rows = []
    for a, b in PAIRS:
        x, y = int((wide[a] & ~wide[b]).sum()), int((~wide[a] & wide[b]).sum())
        p = mcnemar_exact(x, y)
        rows.append({"comparison": f"{a} vs {b}", "only_first": x, "only_second": y,
                     "p": p, "significant": p < 0.05 / len(PAIRS)})
    return pd.DataFrame(rows)


def voting() -> dict:
    """How D's vote and E's escalation behaved, on the scored questions."""
    kept = set(frame()[0]["question_id"])
    recs = records()
    d = {q: r for (c, q), r in recs.items() if c == "D" and q in kept}
    e = {q: r for (c, q), r in recs.items() if c == "E" and q in kept}
    clear = [r for r in d.values() if not r["escalation_reason"]]
    weak = [r for r in d.values() if r["escalation_reason"]]
    esc = [q for q, r in e.items() if r["escalated"]]
    fixed = sum(e[q]["correct"] and not d[q]["correct"] for q in esc)
    broke = sum(d[q]["correct"] and not e[q]["correct"] for q in esc)
    return {
        "clear_n": len(clear), "clear_correct": sum(r["correct"] for r in clear),
        "weak_n": len(weak), "weak_correct": sum(r["correct"] for r in weak),
        "k": dict(sorted(Counter(r["k"] for r in d.values()).items())),
        "escalated": len(esc), "fixed": fixed, "broke": broke,
        "same": len(esc) - fixed - broke,
    }


@st.cache_data(show_spinner="Comparing linked tables with the gold SQL…")
def linking_quality() -> dict:
    """Micro precision/recall of the tables linking kept against the gold SQL's
    tables (same method as experiments/linking_quality.py)."""
    kept = set(frame()[0]["question_id"])
    questions = dev()
    tp = fp = fn = full = 0
    names: dict[str, dict] = {}
    for (c, q), r in records().items():
        if c != "D" or q not in kept:
            continue
        db = r["db_id"]
        if db not in names:
            names[db] = {t.lower(): t for t in schema(db)}
        gold = {names[db].get(t.lower(), t) for t in extract_gold_tables(questions[q]["SQL"])}
        pred = set(r["linked_tables"])
        tp, fp, fn = tp + len(gold & pred), fp + len(pred - gold), fn + len(gold - pred)
        full += not (gold - pred)
    precision, recall = tp / (tp + fp), tp / (tp + fn)
    return {"precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall), "all_gold_kept": full,
            "n": sum(1 for (c, q) in records() if c == "D" and q in kept)}


@st.cache_data(show_spinner=False)
def schema(db_id: str) -> dict:
    return extract_schema(str(BIRD / "dev_databases" / db_id / f"{db_id}.sqlite"))


def databases() -> list[str]:
    return sorted(p.name for p in (BIRD / "dev_databases").iterdir() if p.is_dir())


@st.cache_data(show_spinner=False)
def recorded_ids() -> set[int]:
    """Questions with an E record: their model answers are saved, so they replay
    without API calls."""
    return {q for (c, q) in records() if c == "E"}


@st.cache_resource(show_spinner="Starting the pipeline…")
def pipeline():
    """One pipeline for every session. Live calls use the keys in .env and save
    their answers to .cache/, like the experiment runs; nothing is written to
    results/."""
    load_env(ROOT / ".env")
    from src.orchestration.member2_adapter import make_clients
    config = Config()
    questions = [Question(0, db, "", "", "") for db in databases()]
    return build_pipeline(config, make_clients(config.models), BIRD, ROOT / ".cache", questions)


def question(qid: int) -> Question:
    r = dev()[qid]
    return Question(qid, r["db_id"], r["question"], r["evidence"], r["difficulty"], r["SQL"])


def call_cost(model: str, tokens_in: int, tokens_out: int) -> float:
    spec = Config().models[model]
    return (tokens_in * spec.usd_in + tokens_out * spec.usd_out) / 1e6
