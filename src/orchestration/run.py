"""Run conditions D and E.   python -m src.orchestration.run --help

Safe to stop and repeat: finished questions are skipped and cached responses
are reused, so a run that hits a daily limit continues where it stopped.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from schema_linking.schema_extractor import extract_schema

from . import records
from .config import Config
from .coordinator import CallExhausted, Coordinator, StopRun
from .interfaces import FatalError, Question
from .cache import FileCache
from .member2_adapter import Member2Executor, make_clients
from .pipeline import CONDITIONS, Pipeline

ROOT = Path(__file__).resolve().parents[2]
MAX_CONSECUTIVE_FAILURES = 3


def load_env(path: Path) -> None:
    if path.exists():
        for line in path.read_text().splitlines():
            name, sep, value = line.partition("=")
            if sep and not name.strip().startswith("#") and value.strip():
                os.environ.setdefault(name.strip(), value.strip().strip("'\""))


def load_questions(bird_dir: Path, subset: Path) -> list[Question]:
    by_id = {r["question_id"]: r for r in json.loads((bird_dir / "dev.json").read_text("utf-8"))}
    return [Question(i, by_id[i]["db_id"], by_id[i]["question"], by_id[i]["evidence"],
                     by_id[i]["difficulty"], by_id[i]["SQL"])
            for i in json.loads(subset.read_text())]


def spread(items: list, n: int) -> list:
    """n items evenly spaced over the list, so a smoke test covers several databases."""
    return items if n >= len(items) else [items[i * len(items) // n] for i in range(n)]


def interleave(questions: list[Question]) -> list[Question]:
    """Round-robin over databases, keeping file order within each one.

    The free tier allows ~50 questions a day; this way any prefix of the run
    covers every database instead of the first one or two in the file.
    """
    by_db: dict[str, list[Question]] = {}
    for q in questions:
        by_db.setdefault(q.db_id, []).append(q)
    queues = list(by_db.values())
    return [queue[i] for i in range(max(map(len, queues))) for queue in queues if i < len(queue)]


def run(pipeline: Pipeline, questions: list[Question], conditions: list[str], out_dir: Path) -> bool:
    """Return True when every question has a record for every condition.

    Question by question, every condition in turn: if a daily limit stops the run,
    the conditions still cover the same questions.
    """
    paths = {c: out_dir / f"condition_{c}.jsonl" for c in conditions}
    done = {}
    for c, path in paths.items():
        existing = records.load(path) if path.exists() else []
        if stale := {r.get("config_id") for r in existing} - {pipeline.config.config_id()}:
            raise FatalError(f"{path} was made with other settings ({stale}); move it away first")
        done[c] = {r["question_id"] for r in existing}
    complete, failures = True, 0
    for n, q in enumerate(questions, 1):
        for condition in conditions:
            if q.question_id in done[condition]:
                continue
            try:
                record = pipeline.run(q, condition)
            except CallExhausted as err:
                complete, failures = False, failures + 1
                print(f"{condition} {n}/{len(questions)} q{q.question_id}: skipped, {err}")
                if failures == MAX_CONSECUTIVE_FAILURES:
                    raise StopRun("several questions in a row failed after all retries") from err
                break  # leave the other conditions of this question for the rerun too
            failures = 0
            records.append(paths[condition], record)
            print(f"{condition} {n}/{len(questions)} q{q.question_id}: correct={record['correct']} "
                  f"k={record['k']} votes={record['votes']} escalated={record['escalated']} "
                  f"${sum(record['cost'].values()):.6f}", flush=True)
    return complete


def build_pipeline(config: Config, clients: dict, bird_dir: Path, cache_dir: Path,
                   questions: list[Question]) -> Pipeline:
    databases = bird_dir / "dev_databases"
    schemas = {d: extract_schema(str(databases / d / f"{d}.sqlite"))
               for d in sorted({q.db_id for q in questions})}
    executor = Member2Executor(databases, config.sql_timeout_s)
    return Pipeline(config, Coordinator(config, clients, FileCache(cache_dir / "llm")),
                    executor, schemas)


def main() -> int:
    load_env(ROOT / ".env")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--conditions", nargs="+", choices=CONDITIONS, default=list(CONDITIONS))
    p.add_argument("--smoke", type=int, metavar="N",
                   help="only N questions spread over the subset, written to results/smoke/")
    p.add_argument("--subset", type=Path, default=ROOT / "experiments" / "subset_ids.json")
    p.add_argument("--interleave", action="store_true",
                   help="alternate databases so a partial run is spread over all of them")
    p.add_argument("--bird-dir", type=Path,
                   default=Path(os.environ.get("BIRD_DIR", ROOT / "data" / "dev_20240627")))
    p.add_argument("--results", type=Path, default=ROOT / "results")
    p.add_argument("--cache", type=Path, default=ROOT / ".cache")
    a = p.parse_args()

    questions = load_questions(a.bird_dir, a.subset)
    if a.interleave:
        questions = interleave(questions)
    out = a.results
    if a.smoke:
        questions, out = spread(questions, a.smoke), a.results / "smoke"
    config = Config()
    try:
        pipeline = build_pipeline(config, make_clients(config.models), a.bird_dir, a.cache, questions)
        complete = run(pipeline, questions, a.conditions, out)
    except StopRun as err:
        print(f"\nSTOPPED, progress saved. Run the same command again later.\n{err}", file=sys.stderr)
        return 2
    except FatalError as err:
        print(f"\nERROR: {err}", file=sys.stderr)
        return 1
    print("\nAll questions recorded." if complete
          else "\nSome questions were skipped. Run the same command again to fill them in.")
    return 0 if complete else 2


if __name__ == "__main__":
    sys.exit(main())
