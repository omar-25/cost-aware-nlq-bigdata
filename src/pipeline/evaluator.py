"""Evaluate predicted SQL against the BIRD reference on the same SQLite file."""

from .contracts import BirdExample, EvaluationResult, EvaluationStatus, ExecutionStatus
from .result_comparator import ComparisonMode, compare_results
from .sql_executor import DEFAULT_TIMEOUT_SECONDS, execute_sql


def evaluate_prediction(
    example: BirdExample,
    predicted_sql: str,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    order_sensitive: bool = False,
    comparison_mode: ComparisonMode | None = None,
) -> EvaluationResult:
    """Execute both queries with the same per-query budget and compare outcomes.

    A failed reference makes the example unevaluable. Both execution outcomes
    are retained, including when both queries fail.
    """
    prediction = execute_sql(
        example.database_path, predicted_sql, timeout_seconds=timeout_seconds
    )
    reference = execute_sql(
        example.database_path, example.gold_sql, timeout_seconds=timeout_seconds
    )

    if reference.status != ExecutionStatus.SUCCESS:
        status = EvaluationStatus.REFERENCE_FAILED
    elif prediction.status != ExecutionStatus.SUCCESS:
        status = EvaluationStatus.PREDICTION_FAILED
    elif compare_results(
        prediction, reference, order_sensitive=order_sensitive, comparison_mode=comparison_mode
    ):
        status = EvaluationStatus.CORRECT
    else:
        status = EvaluationStatus.INCORRECT

    return EvaluationResult(
        question_id=example.generation.question_id,
        db_id=example.generation.db_id,
        status=status,
        prediction=prediction,
        reference=reference,
    )
