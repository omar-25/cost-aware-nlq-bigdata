"""Run the baseline dashboard from a checkout with the integration code or point it there."""

import argparse
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import streamlit as st

BASELINE_FILES = ("condition_a.jsonl", "condition_b.jsonl")
RESULT_LABELS = {
    "correct": "Correct",
    "incorrect": "Incorrect",
    "prediction_failed": "Generated SQL failed",
    "generation_failed": "Generation failed",
}


def render_questions(questions, difficulty_levels):
    """Filter the comparable baseline records and inspect their generated SQL."""
    database_column, difficulty_column = st.columns(2)
    databases = database_column.multiselect(
        "Database", sorted(questions["Database"].unique())
    )
    difficulties = difficulty_column.multiselect(
        "Difficulty", [level for level in difficulty_levels
                       if level in questions["Difficulty"].values]
    )

    visible = questions
    if databases:
        visible = visible[visible["Database"].isin(databases)]
    if difficulties:
        visible = visible[visible["Difficulty"].isin(difficulties)]
    if visible.empty:
        st.info("No comparable questions match these filters.")
        return

    display_columns = [
        "Question ID", "Database", "Difficulty", "Condition", "Model",
        "Result", "Input tokens", "Output tokens", "Estimated cost (USD)",
    ]
    st.dataframe(
        visible[display_columns],
        hide_index=True,
        column_config={
            "Estimated cost (USD)": st.column_config.NumberColumn(format="$%.6f")
        },
    )

    question_id = st.selectbox(
        "Inspect a question", sorted(visible["Question ID"].unique())
    )
    columns = st.columns(2)
    question = visible[visible["Question ID"] == question_id].sort_values("Condition")
    for column, row in zip(columns, question.to_dict("records")):
        with column:
            st.subheader(f"Condition {row['Condition']}")
            st.text(f"{row['Model']} · {row['Result']}")
            if row["SQL"]:
                st.code(row["SQL"], language="sql")
            else:
                st.info("The run has no generated SQL for this question.")


def run_dashboard(integration_dir: Path):
    st.set_page_config(page_title="Text-to-SQL baselines", layout="wide")
    st.title("Text-to-SQL baselines")

    integration_dir = integration_dir.expanduser().resolve()
    cost_views_path = integration_dir / "dashboard" / "cost_views.py"
    if not cost_views_path.is_file():
        st.error(f"Could not find {cost_views_path}. Point --integration-dir at Member 4's checkout.")
        return

    files = [integration_dir / "results" / name for name in BASELINE_FILES]
    missing = [path.name for path in files if not path.is_file()]
    if missing:
        st.error(f"Missing baseline logs in results/: {', '.join(missing)}")
        return

    if sys.path[0] != str(integration_dir):
        sys.path.insert(0, str(integration_dir))
    try:
        from dashboard.cost_views import render as render_cost_views
        from src.orchestration import analysis, records
    except ImportError as error:
        st.error(f"Could not load the integration modules. {error}")
        return

    # The shared renderer reads every JSONL file in its directory.
    # Give it a snapshot containing exactly the two requested baseline logs.
    with TemporaryDirectory(prefix="text-to-sql-baselines-") as snapshot:
        baseline_dir = Path(snapshot)
        try:
            for path, condition in zip(files, ("A", "B")):
                copied = baseline_dir / path.name
                shutil.copyfile(path, copied)
                file_records = records.load(copied)
                if not file_records or any(r["condition"] != condition for r in file_records):
                    raise ValueError(f"{path.name} must contain Condition {condition} results.")

            baseline_records = records.load_all(baseline_dir)
            comparison, _ = analysis.load_frame(baseline_dir)
        except (OSError, ValueError, KeyError) as error:
            st.error(f"Could not read the baseline comparison. {error}")
            return

        summary = analysis.summary(comparison).set_index("condition")
        shared_count = len(
            {r["question_id"] for r in baseline_records if r["condition"] == "A"}
            & {r["question_id"] for r in baseline_records if r["condition"] == "B"}
        )
        cohort, condition_a, condition_b = st.columns(3)
        cohort.metric("Comparable questions", f"{int(summary.at['A', 'questions']):,}")
        condition_a.metric("Condition A accuracy", f"{summary.at['A', 'accuracy']:.2%}")
        condition_b.metric("Condition B accuracy", f"{summary.at['B', 'accuracy']:.2%}")
        st.caption(
            f"A and B share {shared_count:,} logged questions. The comparison excludes "
            "questions whose reference SQL failed in either condition."
        )

        cost_tab, question_tab = st.tabs(["Cost and accuracy", "Per-question results"])
        with cost_tab:
            render_cost_views(baseline_dir)

        with question_tab:
            # Use the same question cohort as the cost view, with SQL and model details.
            comparison_keys = set(zip(comparison["condition"], comparison["question_id"]))
            rows = [
                {
                    "Question ID": record["question_id"],
                    "Database": record["db_id"],
                    "Difficulty": record["difficulty"],
                    "Condition": record["condition"],
                    "Model": ", ".join(record["models"]),
                    "Result": RESULT_LABELS.get(record["status"], record["status"]),
                    "Input tokens": sum(phase["in"] for phase in record["tokens"].values()),
                    "Output tokens": sum(phase["out"] for phase in record["tokens"].values()),
                    "Estimated cost (USD)": sum(record["cost"].values()),
                    "SQL": record["sql"],
                }
                for record in baseline_records
                if (record["condition"], record["question_id"]) in comparison_keys
            ]
            questions = pd.DataFrame(rows).sort_values(["Question ID", "Condition"])
            render_questions(questions, analysis.DIFFICULTIES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Show the A and B text-to-SQL results.")
    parser.add_argument(
        "--integration-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Checkout containing Member 4's cost views and the A/B JSONL logs.",
    )
    run_dashboard(parser.parse_args().integration_dir)
