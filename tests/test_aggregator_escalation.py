import itertools

from src.orchestration.aggregator import Candidate, aggregate
from src.orchestration.escalation import escalation_reason
from src.orchestration.interfaces import ExecResult


def cand(i, rows, family="a"):
    result = ExecResult(False, error="boom") if rows is None else ExecResult(True, tuple(rows))
    return Candidate(i, f"model-{family}", family, f"sql {i}", result)


def test_majority_wins_and_is_not_escalated():
    v = aggregate([cand(0, [(9,)]), cand(1, [(1,)]), cand(2, [(1,)])])
    assert (v.winner.index, v.votes, v.n_groups) == (1, 2, 2)
    assert escalation_reason(v) is None


def test_results_are_compared_not_sql_text():
    v = aggregate([cand(0, [(1, "x"), (2, "y")]), cand(1, [(2, "y"), (1, "x")])])
    assert v.votes == 2 and v.winner.sql == "sql 0"


def test_int_and_float_rows_agree_but_column_order_matters():
    assert aggregate([cand(0, [(1,)]), cand(1, [(1.0,)])]).n_groups == 1
    assert aggregate([cand(0, [(1, 2)]), cand(1, [(2, 1)])]).n_groups == 2


def test_failures_are_dropped_before_voting():
    v = aggregate([cand(0, None), cand(1, [(1,)]), cand(2, [(1,)])])
    assert (v.winner.index, v.n_valid) == (1, 2)
    assert escalation_reason(v) is None


def test_all_fail():
    v = aggregate([cand(0, None), cand(1, None)])
    assert v.winner is None and v.votes == 0
    assert escalation_reason(v).startswith("all_failed")


def test_no_candidates_counts_as_all_failed():
    assert escalation_reason(aggregate([])).startswith("all_failed")


def test_tie_prefers_non_empty_result():
    assert aggregate([cand(0, []), cand(1, [(1,)])]).winner.index == 1


def test_tie_then_prefers_more_families():
    v = aggregate([cand(0, [(1,)], "a"), cand(1, [(2,)], "a"),
                   cand(2, [(1,)], "a"), cand(3, [(2,)], "b")])
    assert v.winner.index == 1


def test_tie_then_prefers_lowest_index_whatever_the_input_order():
    cands = [cand(0, [(1,)]), cand(1, [(2,)]), cand(2, [(3,)])]
    assert {aggregate(list(p)).winner.index for p in itertools.permutations(cands)} == {0}


def test_tie_escalates_as_disagreement():
    reason = escalation_reason(aggregate([cand(0, [(1,)]), cand(1, [(2,)])]))
    assert reason.startswith("disagreement") and "1 of 2" in reason


def test_exactly_half_is_not_a_clear_majority():
    v = aggregate([cand(0, [(1,)]), cand(1, [(1,)]), cand(2, [(2,)]), cand(3, [(3,)])])
    assert v.votes == 2 and escalation_reason(v).startswith("disagreement")


def test_single_survivor_is_unconfirmed():
    reason = escalation_reason(aggregate([cand(0, [(1,)]), cand(1, None), cand(2, None)]))
    assert reason.startswith("unconfirmed")


def test_agreeing_on_an_empty_result_is_accepted():
    assert escalation_reason(aggregate([cand(0, []), cand(1, [])])) is None
