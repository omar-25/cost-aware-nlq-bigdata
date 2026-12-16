"""Synthetic records only: these numbers are not results."""
import json
import random

import pytest

from src.orchestration import analysis, plots, records
from src.orchestration.cost import PHASES


def fake(qid, condition, correct, cost, difficulty="simple"):
    return {"question_id": qid, "condition": condition, "sql": "S", "correct": correct,
            "difficulty": difficulty, "tokens": {p: {"in": 10, "out": 1} for p in cost},
            "cost": cost, "latency_s": 1.0, "calls": len(cost), "models": ["m"]}


def write(path, rows):
    for r in rows:
        records.append(path, r)


def synthetic(folder, n=60):
    rng = random.Random(0)
    shape = {"A": (.6, {"generation": 9e-4}), "B": (.4, {"generation": 1e-4}),
             "C": (.43, {"linking": 1.5e-4, "generation": 7e-5}),
             "D": (.5, {"linking": 1.5e-4, "generation": 3e-4, "retries": 2e-5}),
             "E": (.57, {"linking": 1.5e-4, "generation": 3e-4, "retries": 2e-5, "escalation": 2.5e-4})}
    for c, (p, cost) in shape.items():
        write(folder / f"condition_{c}.jsonl", [
            fake(i, c, rng.random() < p, cost, analysis.DIFFICULTIES[i % 3]) for i in range(n)])


def test_summary_and_phase_costs_add_up(tmp_path):
    write(tmp_path / "x.jsonl", [fake(1, "D", True, {"linking": 1.0, "generation": 2.0}),
                                 fake(2, "D", False, {"linking": 1.0, "generation": 4.0})])
    df, warnings = analysis.load_frame(tmp_path)
    s = analysis.summary(df).iloc[0]
    assert (s.accuracy, s.usd_per_question, s.usd_total, s.questions) == (0.5, 4.0, 8.0, 2)
    ph = analysis.phase_breakdown(df)
    assert list(ph.phase) == list(PHASES) and ph.usd_per_question.sum() == 4.0
    assert "A, B, C, E" in warnings[0]


def test_conditions_are_compared_on_shared_questions_only(tmp_path):
    cost = {"generation": 1.0}
    write(tmp_path / "x.jsonl", [fake(1, "D", True, cost), fake(2, "D", True, cost), fake(1, "E", True, cost)])
    df, warnings = analysis.load_frame(tmp_path)
    assert set(df.question_id) == {1} and any("only the 1" in w for w in warnings)


def test_duplicates_and_bad_records_are_rejected(tmp_path):
    r = fake(1, "D", True, {"generation": 1.0})
    write(tmp_path / "x.jsonl", [r, r])
    with pytest.raises(ValueError, match="duplicate"):
        records.load_all(tmp_path)
    with pytest.raises(ValueError, match="missing"):
        records.validate({"question_id": 1})


def test_wilson_matches_known_value():
    assert analysis.wilson(50, 100) == pytest.approx((0.4038, 0.5962), abs=1e-4)


def test_plots_are_written(tmp_path):
    synthetic(tmp_path)
    assert plots.write_all(tmp_path) == []
    assert {p.name for p in (tmp_path / "figures").iterdir()} == {
        f"{n}.{e}" for n in ("cost_vs_accuracy", "phase_cost", "difficulty_accuracy") for e in ("png", "csv")
    } | {"numbers.md"}


def test_dashboard_renders_with_and_without_data(tmp_path):
    from streamlit.testing.v1 import AppTest
    app = "from pathlib import Path\nfrom dashboard.cost_views import render\nrender(Path({!r}))"
    empty = AppTest.from_string(app.format(str(tmp_path)), default_timeout=30).run()
    assert not empty.exception and len(empty.info) == 1
    synthetic(tmp_path)
    full = AppTest.from_string(app.format(str(tmp_path)), default_timeout=30).run()
    assert not full.exception and len(full.dataframe) == 3


def member2_row(qid, condition, status):
    return {"question_id": qid, "condition": condition, "db_id": "db", "difficulty": "simple",
            "prompt_sha256": "h", "generated_sql": "SELECT 1", "correct": status == "correct",
            "status": status, "requested_model": "m", "input_tokens": 900, "output_tokens": 300,
            "estimated_list_cost_usd": 0.0002, "llm_latency_ms": 800.0, "prediction_latency_ms": 20.0,
            "api_call_count": 2, "prior_paused_api_call_count": 1}


def write_raw(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_member2_rows_are_read_as_they_are(tmp_path):
    write_raw(tmp_path / "condition_a.jsonl", [member2_row(1, "A", "correct")])
    (r,) = records.load_all(tmp_path)
    assert r["tokens"]["generation"] == {"in": 900, "out": 300} and r["cost"]["generation"] == 0.0002
    assert r["calls"] == 3 and r["calls_by_phase"]["retries"] == 2 and r["latency_s"] == 0.82


def test_gold_failure_in_any_condition_removes_the_question_everywhere(tmp_path):
    write_raw(tmp_path / "condition_a.jsonl", [member2_row(1, "A", "reference_failed"),
                                           member2_row(2, "A", "correct")])
    write(tmp_path / "condition_D.jsonl", [{**fake(1, "D", True, {"generation": 0.1}), "status": "correct"},
                                           {**fake(2, "D", True, {"generation": 0.1}), "status": "correct"}])
    df, warnings = analysis.load_frame(tmp_path)
    assert set(df["question_id"]) == {2} and any("question(s) 1;" in w for w in warnings)
