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


def load(path: Path) -> list[dict]:
    records = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                record = json.loads(line)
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
