import unittest

from src.pipeline import ExecutionResult, ExecutionStatus, compare_results
from src.pipeline.contracts import Row


def successful(rows: tuple[Row, ...], columns: tuple[str, ...] = ("value",)) -> ExecutionResult:
    return ExecutionResult(ExecutionStatus.SUCCESS, latency_ms=0, columns=columns, rows=rows)


class ResultComparatorTests(unittest.TestCase):
    def test_bird_mode_ignores_duplicates_and_row_order(self):
        prediction = successful(((2,), (2,), (1,)))
        reference = successful(((1,), (2,)))
        self.assertTrue(compare_results(prediction, reference, comparison_mode="bird"))
        self.assertFalse(compare_results(prediction, reference))
        self.assertFalse(compare_results(prediction, successful(((1,),)), comparison_mode="bird"))

    def test_bird_mode_matches_empty_results_without_a_column_count_check(self):
        self.assertTrue(compare_results(successful(()), successful((), ("a", "b")), comparison_mode="bird"))
        error = ExecutionResult(ExecutionStatus.ERROR, latency_ms=1, error="failed")
        self.assertFalse(compare_results(error, successful(()), comparison_mode="bird"))

    def test_duplicate_counts_must_match(self):
        prediction = successful(((1,), (1,), (2,)))
        self.assertTrue(compare_results(prediction, successful(((2,), (1,), (1,)))))
        self.assertFalse(compare_results(prediction, successful(((1,), (2,), (2,)))))

    def test_nulls_match_nulls_in_the_same_column(self):
        columns = ("first", "second")
        prediction = successful(((None, 1), (None, 1)), columns)
        self.assertTrue(compare_results(prediction, successful(((None, 1), (None, 1)), columns)))
        self.assertFalse(compare_results(prediction, successful(((None, 1), (1, None)), columns)))
        self.assertFalse(compare_results(successful(((None,),)), successful((("NULL",),))))

    def test_empty_results_must_have_matching_column_counts(self):
        empty = successful(())
        self.assertTrue(compare_results(empty, successful((), ("alias",))))
        self.assertFalse(compare_results(empty, successful((), ("first", "second"))))
        self.assertFalse(compare_results(empty, successful(((None,),))))

    def test_row_order_can_be_enforced(self):
        ascending = successful(((1,), (2,)))
        descending = successful(((2,), (1,)))
        self.assertTrue(compare_results(ascending, descending))
        self.assertFalse(compare_results(ascending, descending, order_sensitive=True))
        self.assertTrue(compare_results(ascending, ascending, order_sensitive=True))

    def test_column_labels_are_ignored_and_positions_matter(self):
        result = successful(((1, 2),), ("a", "b"))
        self.assertTrue(compare_results(result, successful(((1, 2),), ("c", "d"))))
        self.assertFalse(compare_results(result, successful(((2, 1),), ("b", "a"))))

    def test_values_use_exact_python_equality(self):
        self.assertTrue(compare_results(successful(((1,),)), successful(((1.0,),))))
        self.assertFalse(compare_results(successful(((1,),)), successful((("1",),))))
        self.assertFalse(compare_results(successful(((1.0,),)), successful(((1.000001,),))))

    def test_failed_executions_never_match(self):
        for status in (ExecutionStatus.ERROR, ExecutionStatus.TIMEOUT):
            with self.subTest(status=status):
                failed = ExecutionResult(status, latency_ms=0, error="query failed")
                self.assertFalse(compare_results(failed, failed))
                self.assertFalse(compare_results(failed, successful(())))
                self.assertFalse(compare_results(successful(()), failed))
