"""Schema-linking quality on the scored questions, using Member 3's own metric code.

Compares the tables linking kept (`linked_tables` in condition D's records; C, D and
E share the same linking call) with the tables the gold SQL uses. No API calls.
Writes results/figures/linking_quality.md. Run:  python -m experiments.linking_quality
"""
import json
from collections import Counter
from pathlib import Path

import networkx as nx

from schema_linking.gold_table_extractor import extract_gold_tables
from schema_linking.graph_builder import build_schema_graph
from schema_linking.schema_extractor import extract_schema
from src.orchestration.analysis import load_frame

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
BIRD = ROOT / "data" / "dev_20240627"


def main() -> None:
    df, _ = load_frame(RESULTS)
    kept = set(df["question_id"])
    gold_sql = {r["question_id"]: r["SQL"] for r in json.loads((BIRD / "dev.json").read_text())}
    linked = {r["question_id"]: r for r in map(json.loads, (RESULTS / "condition_D.jsonl").open())
              if r["question_id"] in kept}
    correct = df.set_index(["condition", "question_id"])["correct"].astype(bool)
    schemas, graphs = {}, {}

    rows = []
    for qid, rec in sorted(linked.items()):
        db = rec["db_id"]
        if db not in schemas:
            schemas[db] = extract_schema(str(BIRD / "dev_databases" / db / f"{db}.sqlite"))
            graphs[db] = build_schema_graph(schemas[db])
        names = {t.lower(): t for t in schemas[db]}
        gold = {names.get(t.lower(), t) for t in extract_gold_tables(gold_sql[qid])}
        pred = set(rec["linked_tables"])
        missed = gold - pred
        # A missed table is a foreign-key problem when the gold tables are not all
        # connected through foreign keys, so no path could have added it.
        g = graphs[db]
        connected = all(t in g for t in gold) and all(nx.has_path(g, a, b) for a in gold for b in gold)
        rows.append(dict(qid=qid, db=db, gold=gold, pred=pred, missed=missed, connected=connected,
                         n_db=len(schemas[db]), **{c: bool(correct[(c, qid)]) for c in "BCD"}))

    n = len(rows)
    tp = sum(len(r["gold"] & r["pred"]) for r in rows)
    fp = sum(len(r["pred"] - r["gold"]) for r in rows)
    fn = sum(len(r["missed"]) for r in rows)
    micro_p, micro_r = tp / (tp + fp), tp / (tp + fn)
    macro_p = sum(len(r["gold"] & r["pred"]) / len(r["pred"]) for r in rows) / n
    macro_r = sum(len(r["gold"] & r["pred"]) / len(r["gold"]) for r in rows) / n
    f1 = lambda p, r: 2 * p * r / (p + r)
    full = [r for r in rows if not r["missed"]]
    part = [r for r in rows if r["missed"]]
    exact = sum(r["gold"] == r["pred"] for r in rows)
    fk_missing = [r for r in part if not r["connected"]]
    acc = lambda rs, c: f"{sum(r[c] for r in rs)}/{len(rs)} ({100 * sum(r[c] for r in rs) / max(len(rs), 1):.1f}%)"

    lines = [
        "# Schema-linking quality", "",
        f"Questions: {n}. Gold tables come from the gold SQL (Member 3's `extract_gold_tables`).", "",
        "| measure | value |", "| --- | --- |",
        f"| precision, micro (pooled over all tables) | {100 * micro_p:.1f}% |",
        f"| recall, micro | {100 * micro_r:.1f}% |",
        f"| F1, micro | {100 * f1(micro_p, micro_r):.1f}% |",
        f"| precision, macro (mean per question) | {100 * macro_p:.1f}% |",
        f"| recall, macro | {100 * macro_r:.1f}% |",
        f"| F1, macro | {100 * f1(macro_p, macro_r):.1f}% |",
        f"| every gold table kept | {len(full)}/{n} ({100 * len(full) / n:.1f}%) |",
        f"| exact table set | {exact}/{n} ({100 * exact / n:.1f}%) |",
        f"| tables kept per question | {sum(len(r['pred']) for r in rows) / n:.2f} |",
        f"| gold tables per question | {sum(len(r['gold']) for r in rows) / n:.2f} |",
        f"| tables per database (mean over questions) | {sum(r['n_db'] for r in rows) / n:.2f} |",
        "", "## Questions where linking missed a gold table", "",
        f"- {len(part)} questions; missing foreign-key path between the gold tables: {len(fk_missing)}",
        f"- by database: {dict(Counter(r['db'] for r in part).most_common())}",
        f"- missed tables: {dict(Counter(t for r in part for t in r['missed']).most_common(10))}",
        "", "## Accuracy by linking outcome", "",
        "| linking | questions | B (full schema) | C (linked) | D (linked + vote) |", "| --- | --- | --- | --- | --- |",
        f"| kept every gold table | {len(full)} | {acc(full, 'B')} | {acc(full, 'C')} | {acc(full, 'D')} |",
        f"| missed a gold table | {len(part)} | {acc(part, 'B')} | {acc(part, 'C')} | {acc(part, 'D')} |",
    ]
    out = RESULTS / "figures" / "linking_quality.md"
    out.write_text("\n".join(lines) + "\n")
    print(out.read_text())
    for r in part:
        print(r["qid"], r["db"], "gold", sorted(r["gold"]), "kept", sorted(r["pred"]), "connected", r["connected"])


if __name__ == "__main__":
    main()
