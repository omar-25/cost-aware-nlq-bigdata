"""Run paired full-schema baselines on the team-approved BIRD Dev subset."""

from collections import Counter
from collections.abc import Callable
import csv
from dataclasses import asdict
from hashlib import sha256
from io import StringIO
import json
from math import isfinite
import os
from pathlib import Path
import re
from time import sleep
from typing import Any

from src.pipeline import BirdExample, build_prompt, evaluate_prediction, load_schema
from src.pipeline.llm_client import LLMClient, ModelConfig
from src.pipeline.response_cache import ResponseCache, atomic_write_text


_DEV_SIZE = 1534
_SUBSET_SIZE = 500
SHARED_SUBSET_PATH = Path(__file__).with_name("subset_ids.json")
_CONDITIONS = ("A", "B")
_PAUSE_STATUSES = {"configuration_error", "rate_limited", "network_error", "service_unavailable"}


class ExperimentPaused(RuntimeError):
    """A provider configuration or quota issue stopped an incomplete run."""


def _read_subset(path: Path) -> list[int]:
    ids = json.loads(path.read_text(encoding="utf-8-sig"))
    if (
        not isinstance(ids, list) or len(ids) != _SUBSET_SIZE
        or any(type(question_id) is not int for question_id in ids)
        or len(set(ids)) != _SUBSET_SIZE
    ):
        raise ValueError(f"{path.name} must contain exactly {_SUBSET_SIZE} unique integer question IDs")
    return ids


def _load_inputs(
    dataset_path: Path, database_root: Path, ids: list[int], limit: int | None
) -> tuple[str, list[tuple[BirdExample, str]]]:
    raw = dataset_path.read_bytes()
    records = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(records, list) or len(records) != _DEV_SIZE:
        raise ValueError(f"Expected the full BIRD Dev JSON with {_DEV_SIZE} records")
    by_id = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Expected BIRD Dev question records as JSON objects")
        question_id = record.get("question_id")
        if type(question_id) is not int or question_id in by_id:
            raise ValueError("Every BIRD Dev record must have a unique integer question_id")
        by_id[question_id] = record

    missing = [question_id for question_id in ids if question_id not in by_id]
    if missing:
        raise ValueError(f"{len(missing)} shared question IDs missing from BIRD Dev: {missing[:10]}")

    chosen = []
    for question_id in ids[:limit]:
        record = by_id[question_id]
        db_id = record.get("db_id")
        if not isinstance(db_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", db_id):
            raise ValueError(f"Invalid database ID for question {question_id!r}")
        for field in ("question", "SQL", "difficulty"):
            if not isinstance(record.get(field), str) or not record[field].strip():
                raise ValueError(f"Missing BIRD {field} for question {question_id!r}")
        if record.get("evidence") is not None and not isinstance(record["evidence"], str):
            raise ValueError(f"Invalid BIRD evidence for question {question_id!r}")
        database = database_root / db_id / f"{db_id}.sqlite"
        if not database.is_file():
            raise FileNotFoundError(f"Missing BIRD Dev database file: {database}")
        chosen.append((BirdExample.from_bird(record, database), record["difficulty"]))
    return sha256(raw).hexdigest(), chosen


def _read_journal(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r+b") as stream:
        data = stream.read()
        # A killed writer may leave one incomplete final record.
        end = data.rfind(b"\n") + 1
        records = [json.loads(line) for line in data[:end].splitlines()]
        if end < len(data):
            stream.truncate(end)
    return records


def _append_result(path: Path, result: dict[str, Any]) -> None:
    with path.open("ab") as stream:
        stream.write((json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())


def _run_question(
    condition: str, example: BirdExample, difficulty: str, prompt: str,
    client: LLMClient, sql_timeout: float,
) -> dict[str, Any]:
    reply = client.generate_sql(prompt)
    config = client.config
    outcome = (
        evaluate_prediction(example, reply.sql, timeout_seconds=sql_timeout, comparison_mode="bird")
        if reply.status == "success" and reply.sql is not None else None
    )
    return {
        "question_id": example.generation.question_id,
        "condition": condition,
        "db_id": example.generation.db_id,
        "difficulty": difficulty,
        "prompt_sha256": sha256(prompt.encode("utf-8")).hexdigest(),
        "generated_sql": reply.sql,
        "correct": outcome.is_correct if outcome is not None else False,
        "status": outcome.status.value if outcome is not None else reply.status,
        "generation_status": reply.status,
        "generation_error": reply.error,
        "prediction_error": outcome.prediction.error if outcome is not None else None,
        "reference_error": outcome.reference.error if outcome is not None else None,
        "provider": config.provider,
        "model": reply.reported_model or config.model,
        "requested_model": config.model,
        "reported_model": reply.reported_model,
        "input_tokens": reply.input_tokens,
        "output_tokens": reply.output_tokens,
        "estimated_list_cost_usd": config.estimate_cost(reply.input_tokens, reply.output_tokens),
        "actual_charge_usd": None,
        "llm_latency_ms": reply.latency_ms if reply.api_calls else None,
        "prediction_latency_ms": outcome.prediction.latency_ms if outcome is not None else None,
        "reference_latency_ms": outcome.reference.latency_ms if outcome is not None else None,
        "api_call_count": reply.api_calls,
        "live_api_call_count": 0 if reply.cache_hit else reply.api_calls,
        "cache_hit": reply.cache_hit,
    }


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _observed_total(rows: list[dict[str, Any]], field: str) -> int | float | None:
    known = [row[field] for row in rows if row[field] is not None]
    return sum(known) if known else None


def _summarize(
    results: dict[str, list[dict[str, Any]]], models: dict[str, ModelConfig], expected: int,
    paused_calls: Counter[tuple[str, int | str]],
    pause_reason: str | None,
) -> list[dict[str, Any]]:
    summaries = []
    for condition, rows in results.items():
        correct = sum(row["correct"] for row in rows)
        failures = sum(row["status"] not in ("correct", "incorrect") for row in rows)
        latency = [row["llm_latency_ms"] for row in rows if row["llm_latency_ms"] is not None]
        observed_tokens = [
            value for row in rows for value in (row["input_tokens"], row["output_tokens"])
            if value is not None
        ]
        paused = sum(count for (which, _), count in paused_calls.items() if which == condition)
        pending = expected - len(rows)
        summaries.append({
            "condition": condition,
            "provider": models[condition].provider,
            "requested_model": models[condition].model,
            "run_mode": "smoke" if expected < _SUBSET_SIZE else "full",
            "run_status": "incomplete" if pending else "complete",
            "pause_reason": pause_reason if pending else None,
            "shared_subset_questions": _SUBSET_SIZE,
            "expected_questions": expected,
            "completed_questions": len(rows),
            "pending_questions": pending,
            "correct_questions": correct,
            "execution_accuracy": correct / len(rows) if rows else None,
            "failures": failures,
            "failure_rate": failures / len(rows) if rows else None,
            "generation_failures": sum(row["generation_status"] != "success" for row in rows),
            "prediction_failures": sum(row["status"] == "prediction_failed" for row in rows),
            "reference_failures": sum(row["status"] == "reference_failed" for row in rows),
            "total_observed_input_tokens": _observed_total(rows, "input_tokens"),
            "total_observed_output_tokens": _observed_total(rows, "output_tokens"),
            "total_observed_tokens": sum(observed_tokens) if observed_tokens else None,
            "rows_with_missing_usage": sum(
                row["input_tokens"] is None or row["output_tokens"] is None for row in rows
            ),
            "total_estimated_list_cost_usd": _observed_total(rows, "estimated_list_cost_usd"),
            "rows_with_missing_cost_estimate": sum(row["estimated_list_cost_usd"] is None for row in rows),
            "actual_charge_usd": None,
            "average_llm_latency_ms": _mean(latency),
            "api_call_count": sum(row["api_call_count"] for row in rows) + paused,
            "live_api_call_count": sum(row["live_api_call_count"] for row in rows) + paused,
            "paused_api_call_count": paused,
            "cache_hits": sum(row["cache_hit"] for row in rows),
        })
    return summaries


def run_baselines(
    *,
    dataset_path: str | Path,
    database_root: str | Path,
    output_dir: str | Path,
    cache_dir: str | Path,
    strong: ModelConfig,
    cheap: ModelConfig,
    subset_path: str | Path | None = None,
    sql_timeout: float = 30.0,
    limit: int | None = None,
    delay_after_call: float = 0.0,
    client_factory: Callable[[ModelConfig, ResponseCache], LLMClient] | None = None,
) -> list[dict[str, Any]]:
    """Run A (strong) and B (cheap) on identical BIRD Dev inputs and resume in place.

    The repository's shared 500 IDs are always validated against explicit BIRD
    question IDs before a smoke limit is applied. An optional subset_path must
    contain those same IDs in the same order. Use a separate output directory
    for a smoke run. Only one process should write
    to an output directory. A provider outage, quota or configuration error raises
    ExperimentPaused. The affected question remains pending and its attempts are logged.
    """
    if (strong.provider, strong.model) == (cheap.provider, cheap.model):
        raise ValueError("Choose distinct models for Conditions A and B")
    if limit is not None and (type(limit) is not int or not 1 <= limit <= _SUBSET_SIZE):
        raise ValueError(f"limit must be an integer from 1 to {_SUBSET_SIZE}")
    if not isfinite(sql_timeout) or sql_timeout <= 0:
        raise ValueError("sql_timeout must be finite and positive")
    if not isfinite(delay_after_call) or delay_after_call < 0:
        raise ValueError("delay_after_call must be finite and nonnegative")

    shared_ids = _read_subset(SHARED_SUBSET_PATH)
    if subset_path is not None and _read_subset(Path(subset_path)) != shared_ids:
        raise ValueError("subset_path must match the shared IDs and order in experiments/subset_ids.json")
    dataset_hash, chosen = _load_inputs(Path(dataset_path), Path(database_root), shared_ids, limit)
    models = {"A": strong, "B": cheap}
    ids = [example.generation.question_id for example, _ in chosen]
    databases = {example.generation.db_id: example.database_path for example, _ in chosen}
    database_stats = {db_id: path.stat() for db_id, path in databases.items()}
    manifest = {
        "version": 2,
        "dataset": "bird_dev",
        "dataset_sha256": dataset_hash,
        "shared_subset_sha256": sha256(json.dumps(shared_ids).encode("utf-8")).hexdigest(),
        "database_files": {
            db_id: {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
            for db_id, stat in database_stats.items()
        },
        "question_ids": ids,
        "models": {condition: asdict(model) for condition, model in models.items()},
        "sql_timeout": sql_timeout,
        "comparison_mode": "bird",
    }
    output = Path(output_dir)
    paths = {condition: output / f"condition_{condition.lower()}.jsonl" for condition in _CONDITIONS}
    manifest_path = output / "run_manifest.json"
    if manifest_path.exists():
        if json.loads(manifest_path.read_text(encoding="utf-8")) != manifest:
            raise ValueError("Run inputs changed. Use a new output directory or restore the original settings.")
    else:
        if any(path.exists() for path in (*paths.values(), output / "paused_attempts.jsonl")):
            raise ValueError("Found experiment results without a run manifest")
        atomic_write_text(manifest_path, json.dumps(manifest, indent=2) + "\n")

    results = {}
    for condition, path in paths.items():
        records = _read_journal(path)
        if len(records) > len(ids) or any(
            row["condition"] != condition or row["question_id"] != question_id
            for row, question_id in zip(records, ids)
        ):
            raise ValueError(f"Results do not match the configured subset: {path}")
        results[condition] = records
        if not path.exists():
            path.touch()

    pause_path = output / "paused_attempts.jsonl"
    paused_calls: Counter[tuple[str, int | str]] = Counter()
    for attempt in _read_journal(pause_path):
        paused_calls[attempt["condition"], attempt["question_id"]] += attempt["live_api_call_count"]
    cache = ResponseCache(cache_dir)
    clients = {
        condition: (client_factory(model, cache) if client_factory else LLMClient(model, cache=cache))
        for condition, model in models.items()
    }
    schemas = {}
    pause_reason = None
    try:
        for index, (example, difficulty) in enumerate(chosen):
            pending = [condition for condition in _CONDITIONS if index >= len(results[condition])]
            if not pending:
                continue
            db_path = example.database_path
            if db_path not in schemas:
                schemas[db_path] = load_schema(db_path)
            prompt = build_prompt(example.generation, schemas[db_path])
            for condition in pending:
                row = _run_question(condition, example, difficulty, prompt, clients[condition], sql_timeout)
                question_key = (condition, example.generation.question_id)
                if row["status"] in _PAUSE_STATUSES:
                    if row["live_api_call_count"]:
                        _append_result(pause_path, row)
                        paused_calls[question_key] += row["live_api_call_count"]
                    pause_reason = f"Condition {condition} paused: {row['generation_error']}"
                    raise ExperimentPaused(pause_reason)
                row["prior_paused_api_call_count"] = paused_calls[question_key]
                _append_result(paths[condition], row)
                results[condition].append(row)
                if delay_after_call and row["live_api_call_count"]:
                    sleep(delay_after_call)
    except KeyboardInterrupt:
        pause_reason = "Run interrupted"
        raise
    finally:
        summaries = _summarize(results, models, len(ids), paused_calls, pause_reason)
        csv_text = StringIO(newline="")
        writer = csv.DictWriter(csv_text, fieldnames=list(summaries[0]))
        writer.writeheader()
        writer.writerows(summaries)
        atomic_write_text(output / "baseline_summary.csv", csv_text.getvalue())
    return summaries
