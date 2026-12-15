"""Compare successful SQLite results by their returned values."""

from collections import Counter
from typing import Literal

from .contracts import ExecutionResult, ExecutionStatus

ComparisonMode = Literal["multiset", "ordered", "bird"]


def compare_results(
    prediction: ExecutionResult,
    reference: ExecutionResult,
    *,
    order_sensitive: bool = False,
    comparison_mode: ComparisonMode | None = None,
) -> bool:
    """Compare successful results using the selected row comparison policy.

    Column positions matter and column labels are ignored. The default compares
    multisets of rows. Use order_sensitive=True to compare row sequences.
    An explicit comparison_mode overrides order_sensitive. The BIRD mode uses
    sets of row tuples without a separate column-count check.
    A failed or timed-out execution always returns False.
    """
    if comparison_mode is None:
        comparison_mode = "ordered" if order_sensitive else "multiset"
    if comparison_mode not in ("multiset", "ordered", "bird"):
        raise ValueError(f"Unknown comparison mode: {comparison_mode}")
    if (
        prediction.status != ExecutionStatus.SUCCESS
        or reference.status != ExecutionStatus.SUCCESS
    ):
        return False
    if comparison_mode == "bird":
        return set(prediction.rows) == set(reference.rows)
    if len(prediction.columns) != len(reference.columns):
        return False
    if comparison_mode == "ordered":
        return prediction.rows == reference.rows
    return Counter(prediction.rows) == Counter(reference.rows)
