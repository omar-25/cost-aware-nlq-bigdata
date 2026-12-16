"""Contracts between the orchestration code and Member 2's pipeline core.

`member2_adapter.py` implements them with Member 2's `src/pipeline`; the tests
use in-memory doubles.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class LLMRequest:
    model: str
    prompt: str
    temperature: float
    max_tokens: int
    # Separates repeated samples of one prompt. Without it in the cache key,
    # every sample would return the same cached answer and voting is pointless.
    sample_index: int = 0


@dataclass(frozen=True)
class LLMResponse:
    text: str
    tokens_in: int
    tokens_out: int  # includes hidden reasoning tokens, which are billed as output
    latency_s: float


@dataclass(frozen=True)
class ExecResult:
    ok: bool
    rows: tuple = ()
    error: str = ""
    latency_s: float = 0.0


class TransientError(Exception):
    """Timeout, connection error or 5xx: worth retrying."""


class RateLimitError(TransientError):
    """HTTP 429. `daily` means waiting a minute will not help."""

    def __init__(self, message: str, retry_after: float | None = None, daily: bool = False):
        super().__init__(message)
        self.retry_after = retry_after
        self.daily = daily


class FatalError(Exception):
    """Bad key, unknown model, malformed request: stop the run, do not score it."""


class ModelClient(Protocol):
    def complete(self, request: LLMRequest, timeout_s: float) -> LLMResponse:
        """One HTTP call, no internal retries (the coordinator counts them).

        Must give up after `timeout_s` and raise TransientError.
        """


class ResponseCache(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def put(self, key: str, value: dict[str, Any]) -> None: ...


class SQLExecutor(Protocol):
    def path(self, db_id: str) -> Path: ...
    def execute(self, db_id: str, sql: str) -> ExecResult: ...
    def score(self, question: "Question", sql: str) -> tuple[str, bool]:
        """(status, correct), scored exactly as conditions A and B."""


@dataclass(frozen=True)
class Question:
    question_id: int
    db_id: str
    question: str
    evidence: str
    difficulty: str
    gold_sql: str = field(repr=False, default="")  # scoring only, never prompted
