"""Public interfaces for the provider-independent SQLite pipeline."""

from .contracts import (
    BirdExample,
    BirdRecord,
    EvaluationResult,
    EvaluationStatus,
    ExecutionResult,
    ExecutionStatus,
    GenerationInput,
)
from .evaluator import evaluate_prediction
from .llm_client import LLMClient, LLMResult, ModelConfig, extract_sql, get_api_key
from .prompt_builder import build_prompt
from .result_comparator import ComparisonMode, compare_results
from .response_cache import ResponseCache
from .schema_loader import ColumnSchema, ForeignKey, TableSchema, load_schema
from .sql_executor import execute_sql

__all__ = [
    "BirdExample",
    "BirdRecord",
    "ColumnSchema",
    "ComparisonMode",
    "EvaluationResult",
    "EvaluationStatus",
    "ExecutionResult",
    "ExecutionStatus",
    "ForeignKey",
    "GenerationInput",
    "LLMClient",
    "LLMResult",
    "ModelConfig",
    "ResponseCache",
    "TableSchema",
    "build_prompt",
    "compare_results",
    "evaluate_prediction",
    "execute_sql",
    "extract_sql",
    "get_api_key",
    "load_schema",
]
