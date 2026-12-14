"""Plumbing check on the real BIRD databases with FAKE models and no network.

    python -m tests.offline_smoke [N]

Uses Member 3's real linking code, the real executor and real gold SQL, but the
"models" return the gold SQL or a broken variant on a fixed pattern. Accuracy
and cost printed here are MEANINGLESS. Output goes to outputs/offline_smoke/,
which is git-ignored and never read by the analysis.
"""
import json
import shutil
import sys

from schema_linking.gold_table_extractor import extract_gold_tables
from src.orchestration import records
from src.orchestration.config import Config
from src.orchestration.run import ROOT, build_pipeline, load_questions, run, spread
from tests.fakes import ScriptedClient, unthrottled


def main(n: int) -> None:
    bird = ROOT / "data" / "dev_20240627"
    questions = spread(load_questions(bird, ROOT / "subset_ids.json"), n)
    out = ROOT / "outputs" / "offline_smoke"
    shutil.rmtree(out, ignore_errors=True)
    config = unthrottled(Config())
    clients = {}
    pipeline = build_pipeline(config, clients, bird, out / "cache", questions)
    pipeline.executor.gold_cache.root = ROOT / ".cache" / "gold"  # real gold results, reusable

    def script(r):
        i, q = next((i, q) for i, q in enumerate(questions) if q.question in r.prompt)
        if "schema linking assistant" in r.prompt:
            names = {t.lower(): t for t in pipeline.schemas[q.db_id]}
            tables = [names[t.lower()] for t in extract_gold_tables(q.gold_sql)]
            return f"```json\n{json.dumps({'source_tables': tables[:1], 'destination_tables': tables[1:]})}\n```"
        if r.model == config.strong_model or i % 3 == 0 or (i % 3 == 1 and r.sample_index != 1):
            return f"```sql\n{q.gold_sql}\n```"
        return "SELECT broken" if i % 3 == 2 and r.sample_index == 0 else f"SELECT {r.sample_index}"

    clients.update(groq=ScriptedClient(script), gemini=ScriptedClient(script))
    assert run(pipeline, questions, ["D", "E"], out)
    rows = records.load_all(out)
    assert len(rows) == 2 * len(questions)
    print("\nFAKE MODELS: plumbing only, not results.", len(rows), "records,",
          sum(r["escalated"] for r in rows), "escalated,", {r["k"] for r in rows}, "values of k")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 10)
