"""The dashboard's live view: trace events, and questions without a gold query."""
from dataclasses import replace

from tests.test_pipeline import Q, make


def traced(answers, condition="E", q=Q):
    events = []
    record = make(answers)[0].run(q, condition, trace=lambda step, data: events.append((step, data)))
    return record, events


def test_trace_does_not_change_the_record():
    answers = ["SELECT 2", "SELECT 3", "broken"]
    plain = make(answers)[0].run(Q, "E")
    record, _ = traced(answers)
    assert record == plain


def test_trace_reports_every_phase_in_order():
    record, events = traced(["SELECT 2", "SELECT 3", "broken"])
    steps = [s for s, _ in events]
    assert steps[:3] == ["linking_start", "linking_done", "k"]
    assert steps.count("sample_done") == 3 and steps.count("executed") == 3
    assert steps[-4:] == ["vote", "escalation_start", "escalation_done", "scored"]
    data = dict(events)
    assert data["linking_done"]["tables"] == record["linked_tables"]
    assert [s["index"] for s in data["k"]["samples"]] == [0, 1, 2]
    assert data["vote"]["groups"] == [[0], [1]] and data["vote"]["escalate"]
    assert data["escalation_done"]["used"] and data["scored"]["correct"] is True


def test_clear_vote_is_not_escalated_and_c_makes_one_sample():
    _, events = traced(["SELECT 1", "SELECT 1", "SELECT 2"])
    assert "escalation_start" not in [s for s, _ in events]
    _, events = traced(["SELECT 1"], condition="C")
    assert [s for s, _ in events].count("sample_done") == 1


def test_question_without_gold_is_executed_but_not_scored():
    record, events = traced(["SELECT 1", "SELECT 1", "SELECT 2"], q=replace(Q, gold_sql=""))
    assert record["status"] == "no_reference" and record["correct"] is None
    assert [d["rows"] for s, d in events if s == "executed"] == [[[1]], [[1]], [[2]]]
