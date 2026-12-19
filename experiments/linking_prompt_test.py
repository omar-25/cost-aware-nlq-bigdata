"""Compare Member 3's linking prompt with the SchemaGraphSQL-style variant.

Runs only the linking step (gemini-3.1-flash-lite, temperature 0) with the variant
prompt on the scored questions, through the same coordinator, keys and cache as the
main run. Member 3's prompt is not re-run: its tables are in condition D's records.
Writes results/linking/graph_prompt.jsonl and results/figures/linking_prompt_test.md.
Run:  python -m experiments.linking_prompt_test   (resumable; cached calls are free)
"""
import json
import sys
from pathlib import Path

from schema_linking.gold_table_extractor import extract_gold_tables
from src.orchestration.analysis import load_frame
from src.orchestration.config import Config
from src.orchestration.coordinator import StopRun
from src.orchestration.interfaces import FatalError
from src.orchestration.linking import link_tables
from src.orchestration.member2_adapter import make_clients
from src.orchestration.run import ROOT, build_pipeline, load_env, load_questions

RESULTS = ROOT / "results"
BIRD = ROOT / "data" / "dev_20240627"
OUT = RESULTS / "linking" / "graph_prompt.jsonl"
OUT.parent.mkdir(exist_ok=True)


def metrics(pairs: list[tuple[set, set]]) -> dict:
    """pairs of (gold, predicted) table sets."""
    n = len(pairs)
    tp = sum(len(g & p) for g, p in pairs)
    fp = sum(len(p - g) for g, p in pairs)
    fn = sum(len(g - p) for g, p in pairs)
    prec, rec = tp / (tp + fp), tp / (tp + fn)
    return {"precision (micro)": prec, "recall (micro)": rec, "F1 (micro)": 2 * prec * rec / (prec + rec),
            "every gold table kept": sum(g <= p for g, p in pairs) / n,
            "exact table set": sum(g == p for g, p in pairs) / n,
            "tables kept per question": sum(len(p) for _, p in pairs) / n}


def main() -> int:
    load_env(ROOT / ".env")
    df, _ = load_frame(RESULTS)
    kept = set(df["question_id"])
    old = {r["question_id"]: r for r in map(json.loads, (RESULTS / "condition_D.jsonl").open())
           if r["question_id"] in kept}
    questions = [q for q in load_questions(BIRD, ROOT / "experiments" / "completed_subset_ids.json")
                 if q.question_id in kept]
    done = {r["question_id"]: r for r in map(json.loads, OUT.open())} if OUT.exists() else {}

    config = Config()
    pipeline = build_pipeline(config, make_clients(config.models), BIRD, ROOT / ".cache", questions)
    try:
        with OUT.open("a") as f:
            for q in questions:
                if q.question_id in done:
                    continue
                link = link_tables(q, pipeline.schemas[q.db_id], pipeline.coordinator, config, "graph")
                ev = link.call.events[-1]
                row = {"question_id": q.question_id, "tables": list(link.tables),
                       "fallback": link.fallback_reason, "tokens_in": ev.tokens_in, "tokens_out": ev.tokens_out}
                f.write(json.dumps(row) + "\n")
                done[q.question_id] = row
    except (StopRun, FatalError) as err:
        print(f"STOPPED after {len(done)} questions, rerun to continue: {err}", file=sys.stderr)
        return 2

    gold_sql = {r["question_id"]: r["SQL"] for r in json.loads((BIRD / "dev.json").read_text())}
    gold = {}
    for q in questions:
        names = {t.lower(): t for t in pipeline.schemas[q.db_id]}
        gold[q.question_id] = {names.get(t.lower(), t) for t in extract_gold_tables(gold_sql[q.question_id])}
    ids = sorted(done)
    a = metrics([(gold[i], set(old[i]["linked_tables"])) for i in ids])
    b = metrics([(gold[i], set(done[i]["tables"])) for i in ids])
    tok = lambda key: sum(r[key] for r in done.values()) / len(done)
    old_tok = sum(old[i]["tokens"]["linking"]["in"] for i in ids) / len(ids)
    fixed = sum(not gold[i] <= set(old[i]["linked_tables"]) and gold[i] <= set(done[i]["tables"]) for i in ids)
    broke = sum(gold[i] <= set(old[i]["linked_tables"]) and not gold[i] <= set(done[i]["tables"]) for i in ids)
    lines = ["# Linking prompt: Member 3's against the SchemaGraphSQL-style variant", "",
             f"Questions: {len(ids)}. Same model (gemini-3.1-flash-lite), temperature 0, same path expansion.", "",
             "| measure | Member 3's prompt | variant |", "| --- | --- | --- |"]
    for k in a:
        fmt = (lambda v: f"{v:.2f}") if "per question" in k else (lambda v: f"{100 * v:.1f}%")
        lines.append(f"| {k} | {fmt(a[k])} | {fmt(b[k])} |")
    lines += [f"| linking input tokens per question | {old_tok:.0f} | {tok('tokens_in'):.0f} |",
              f"| fallbacks to full schema | {sum(bool(old[i]['linking_fallback']) for i in ids)} "
              f"| {sum(bool(done[i]['fallback']) for i in ids)} |", "",
              f"Questions where the variant newly kept every gold table: {fixed}; newly missed one: {broke}."]
    out = RESULTS / "figures" / "linking_prompt_test.md"
    out.write_text("\n".join(lines) + "\n")
    print(out.read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
