"""The shared results format: one JSONL record per question per condition."""
import json
from pathlib import Path

from .cost import PHASES

REQUIRED = ("question_id", "condition", "sql", "correct", "tokens", "cost", "latency_s",
            "calls", "models")


def validate(record: dict) -> None:
    missing = [k for k in REQUIRED if k not in record]
    if missing:
        raise ValueError(f"record is missing {missing}")
    for name in ("tokens", "cost"):
        unknown = set(record[name]) - set(PHASES)
        if unknown:
            raise ValueError(f"unknown phases in {name}: {sorted(unknown)}")


def append(path: Path, record: dict) -> None:
    validate(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def from_member2(row: dict) -> dict:
    """A row of Member 2's condition_a/b.jsonl in our format. Values are copied, not
    recomputed: tokens and cost are theirs. Their single call counts as generation;
    extra attempts and calls paused by a 429 count as retries.
    """
    attempts = row["api_call_count"] + row.get("prior_paused_api_call_count", 0)
    generation = min(row["api_call_count"], 1)
    zero = {p: {"in": 0, "out": 0} for p in PHASES}
    ms = (row["llm_latency_ms"] or 0) + (row["prediction_latency_ms"] or 0)
    return {
        "question_id": row["question_id"], "condition": row["condition"], "db_id": row["db_id"],
        "difficulty": row["difficulty"], "sql": row["generated_sql"], "correct": row["correct"],
        "status": row["status"],
        "tokens": {**zero, "generation": {"in": row["input_tokens"] or 0, "out": row["output_tokens"] or 0}},
        "cost": {**dict.fromkeys(PHASES, 0.0), "generation": row["estimated_list_cost_usd"] or 0.0},
        "calls": attempts,
        "calls_by_phase": {**dict.fromkeys(PHASES, 0), "generation": generation,
                           "retries": attempts - generation},
        "latency_s": round(ms / 1000, 4), "models": [row["requested_model"]],
        "escalated": False, "source": "member2",
    }


def load(path: Path) -> list[dict]:
    records = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                record = json.loads(line)
                if "prompt_sha256" in record:  # Member 2's baseline format
                    record = from_member2(record)
                validate(record)
            except ValueError as err:
                raise ValueError(f"{path}:{n}: {err}") from err
            records.append(record)
    return records


def load_all(results_dir: Path) -> list[dict]:
    """Every record in results_dir/*.jsonl (subfolders such as smoke/ are ignored)."""
    records = [r for p in sorted(Path(results_dir).glob("*.jsonl")) for r in load(p)]
    seen = set()
    for r in records:
        key = (r["question_id"], r["condition"])
        if key in seen:
            raise ValueError(f"duplicate record for question {key[0]}, condition {key[1]}")
        seen.add(key)
    return records
