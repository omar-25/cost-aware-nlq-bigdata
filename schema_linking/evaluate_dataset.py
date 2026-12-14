
import csv
import json
from pathlib import Path

from schema_linking.schema_extractor import extract_schema
from schema_linking.graph_builder import build_schema_graph
from schema_linking.llm_schema_linker import run_schema_linking
from schema_linking.gold_table_extractor import extract_gold_tables
from schema_linking.linking_metrics import calculate_linking_metrics


DATABASES_PATH = Path(
    r"D:\MSA\4th Year\First Term\big data\project\minidev_0703\minidev\MINIDEV\dev_databases"
)

DATASET_PATH = Path(
    r"D:\MSA\4th Year\First Term\big data\project\minidev_0703\minidev\MINIDEV\mini_dev_sqlite.json"
)

OUTPUT_PATH = Path("results/schema_linking_evaluation.csv")


def calculate_micro_metrics(tp, fp, fn):
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0
    )

    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4)
    }


def evaluate_dataset(llm_function, limit=None):

    with DATASET_PATH.open("r", encoding="utf-8") as file:
        records = json.load(file)

    if limit is not None:
        records = records[:limit]

    database_cache = {}
    results = []

    llm_totals = {"tp": 0, "fp": 0, "fn": 0}
    graph_totals = {"tp": 0, "fp": 0, "fn": 0}

    for index, record in enumerate(records, start=1):

        db_id = record["db_id"]
        question = record["question"]

        try:

            if db_id not in database_cache:

                db_path = DATABASES_PATH / db_id / f"{db_id}.sqlite"

                schema = extract_schema(str(db_path))
                graph = build_schema_graph(schema)

                database_cache[db_id] = {
                    "schema": schema,
                    "graph": graph
                }

            schema = database_cache[db_id]["schema"]
            graph = database_cache[db_id]["graph"]

            # LLM prediction: Gold SQL is NOT passed to this function
            result = run_schema_linking(
                question,
                schema,
                graph,
                llm_function
            )

            llm_tables = result["llm_selected_tables"]
            graph_tables = result["graph_expanded_tables"]

            # Gold SQL is used only for evaluation
            gold_tables = extract_gold_tables(record["SQL"])

            llm_metrics = calculate_linking_metrics(
                llm_tables,
                gold_tables
            )

            graph_metrics = calculate_linking_metrics(
                graph_tables,
                gold_tables
            )

            for key, metric_key in [
                ("tp", "true_positives"),
                ("fp", "false_positives"),
                ("fn", "false_negatives")
            ]:
                llm_totals[key] += llm_metrics[metric_key]
                graph_totals[key] += graph_metrics[metric_key]

            results.append({
                "question_id": record["question_id"],
                "db_id": db_id,
                "difficulty": record["difficulty"],
                "llm_tables": ", ".join(llm_tables),
                "intermediate_tables": ", ".join(
                    result["intermediate_tables"]
                ),
                "graph_tables": ", ".join(graph_tables),
                "gold_tables": ", ".join(gold_tables),
                "llm_precision": llm_metrics["precision"],
                "llm_recall": llm_metrics["recall"],
                "llm_f1": llm_metrics["f1"],
                "graph_precision": graph_metrics["precision"],
                "graph_recall": graph_metrics["recall"],
                "graph_f1": graph_metrics["f1"],
                "status": "success"
            })

            print(
                f"[{index}/{len(records)}] "
                f"Question {record['question_id']}: "
                f"LLM F1={llm_metrics['f1']}, "
                f"Graph F1={graph_metrics['f1']}"
            )

        except Exception as error:

            results.append({
                "question_id": record["question_id"],
                "db_id": db_id,
                "difficulty": record["difficulty"],
                "llm_tables": "",
                "intermediate_tables": "",
                "graph_tables": "",
                "gold_tables": "",
                "llm_precision": 0,
                "llm_recall": 0,
                "llm_f1": 0,
                "graph_precision": 0,
                "graph_recall": 0,
                "graph_f1": 0,
                "status": f"error: {error}"
            })

            print(
                f"[{index}/{len(records)}] "
                f"Question {record['question_id']}: ERROR - {error}"
            )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "question_id", "db_id", "difficulty",
        "llm_tables", "intermediate_tables",
        "graph_tables", "gold_tables",
        "llm_precision", "llm_recall", "llm_f1",
        "graph_precision", "graph_recall", "graph_f1",
        "status"
    ]

    with OUTPUT_PATH.open(
        "w", newline="", encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    llm_summary = calculate_micro_metrics(**llm_totals)
    graph_summary = calculate_micro_metrics(**graph_totals)

    print("\n========== EVALUATION SUMMARY ==========")
    print("Total questions:", len(records))
    print("Successful:", sum(r["status"] == "success" for r in results))
    print("Failed:", sum(r["status"] != "success" for r in results))

    print("\nLLM Linking Metrics:")
    print(llm_summary)

    print("\nGraph-expanded Metrics:")
    print(graph_summary)

    print("\nResults saved to:", OUTPUT_PATH)

    return results
