"""Bounded, read-only execution of a single SQLite query."""

from contextlib import closing
from math import isfinite
from pathlib import Path
import sqlite3
from time import perf_counter

from .contracts import DatabasePath, ExecutionResult, ExecutionStatus, Row


DEFAULT_TIMEOUT_SECONDS = 30.0
_READ_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
}


def _connect_read_only(
    database_path: DatabasePath, *, timeout: float = 5.0
) -> sqlite3.Connection:
    uri = Path(database_path).absolute().as_uri()
    return sqlite3.connect(f"{uri}?mode=ro", uri=True, timeout=timeout)


def _authorize_read(
    action: int,
    _argument: str | None,
    function_name: str | None,
    _database: str | None,
    _source: str | None,
) -> int:
    if action == sqlite3.SQLITE_FUNCTION and function_name == "load_extension":
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in _READ_ACTIONS else sqlite3.SQLITE_DENY


def execute_sql(
    database_path: DatabasePath,
    sql: str,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> ExecutionResult:
    """Fetch all rows from one read-only SQL statement within a time budget.

    A failed query has an error message and no partial results. Pass a finite,
    positive timeout in seconds. The result reports wall-clock latency in ms.
    """
    if not isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be finite and positive")

    started = perf_counter()
    deadline = started + timeout_seconds
    columns: tuple[str, ...] = ()
    rows: tuple[Row, ...] = ()
    error = None
    try:
        with closing(_connect_read_only(database_path, timeout=timeout_seconds)) as conn:
            conn.execute("PRAGMA trusted_schema = OFF")
            conn.set_authorizer(_authorize_read)
            conn.set_progress_handler(lambda: perf_counter() >= deadline, 1000)
            cursor = conn.execute(sql)
            if cursor.description is None:
                raise sqlite3.ProgrammingError("Expected one SQL query that returns rows")
            columns = tuple(column[0] for column in cursor.description)
            rows = tuple(cursor)
    except (sqlite3.Error, OSError, ValueError) as exc:
        error = str(exc)

    finished = perf_counter()
    latency_ms = (finished - started) * 1000
    if finished >= deadline:
        return ExecutionResult(
            ExecutionStatus.TIMEOUT,
            latency_ms,
            error=f"Query exceeded the {timeout_seconds:g}-second timeout",
        )
    if error is not None:
        return ExecutionResult(ExecutionStatus.ERROR, latency_ms, error=error)
    return ExecutionResult(ExecutionStatus.SUCCESS, latency_ms, columns, rows)
