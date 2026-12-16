"""Data passed between question generation, SQLite execution, and evaluation."""

from dataclasses import dataclass, field
from enum import Enum
from os import PathLike
from pathlib import Path
from typing import NotRequired, TypedDict


DatabasePath = str | PathLike[str]
QuestionId = int | str
SQLiteValue = int | float | str | bytes | None
Row = tuple[SQLiteValue, ...]


class BirdRecord(TypedDict):
    """Fields consumed from a BIRD JSON record."""

    question_id: QuestionId
    db_id: str
    question: str
    evidence: NotRequired[str | None]
    SQL: str


@dataclass(frozen=True)
class GenerationInput:
    """Question metadata and text available to the generation stage."""

    question_id: QuestionId
    db_id: str
    question: str
    evidence: str | None = None


@dataclass(frozen=True)
class BirdExample:
    """A generation input paired with its database and evaluation reference."""

    generation: GenerationInput
    database_path: Path
    gold_sql: str = field(repr=False)

    @classmethod
    def from_bird(cls, record: BirdRecord, database_path: DatabasePath) -> "BirdExample":
        """Adapt one BIRD record using the SQLite file supplied by the caller."""
        return cls(
            generation=GenerationInput(
                question_id=record["question_id"],
                db_id=record["db_id"],
                question=record["question"],
                evidence=record.get("evidence"),
            ),
            database_path=Path(database_path),
            gold_sql=record["SQL"],
        )


class ExecutionStatus(str, Enum):
    SUCCESS = "success"
    ERROR = "error"
    TIMEOUT = "timeout"


@dataclass(frozen=True)
class ExecutionResult:
    """A SQLite query's column labels, complete rows, and execution outcome."""

    status: ExecutionStatus
    latency_ms: float
    columns: tuple[str, ...] = ()
    rows: tuple[Row, ...] = ()
    error: str | None = None


class EvaluationStatus(str, Enum):
    CORRECT = "correct"
    INCORRECT = "incorrect"
    PREDICTION_FAILED = "prediction_failed"
    REFERENCE_FAILED = "reference_failed"


@dataclass(frozen=True)
class EvaluationResult:
    """A per-question verdict with the outcomes of both query executions."""

    question_id: QuestionId
    db_id: str
    status: EvaluationStatus
    prediction: ExecutionResult
    reference: ExecutionResult

    @property
    def is_correct(self) -> bool:
        """Whether both executions succeeded and their rows matched."""
        return self.status == EvaluationStatus.CORRECT
