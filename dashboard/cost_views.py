"""Cost views for the Streamlit dashboard.

In Member 1's app:   from dashboard.cost_views import render; render(Path("results"))
On its own:          python -m streamlit run dashboard/cost_views.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # streamlit puts only this folder on the path
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from src.orchestration import analysis, plots  # noqa: E402


def render(results_dir: Path) -> None:
    st.header("Cost and accuracy")
    try:
        df, warnings = analysis.load_frame(results_dir)
    except (FileNotFoundError, ValueError) as err:
        st.info(f"Nothing to show yet: {err}")
        return
    for w in warnings:
        st.warning(w)
    for draw, table in ((plots.cost_vs_accuracy, analysis.summary(df)),
                        (plots.phase_cost, analysis.phase_breakdown(df)),
                        (plots.difficulty_accuracy, analysis.difficulty_breakdown(df))):
        st.pyplot(draw(table))
        with st.expander("Show the numbers"):
            st.dataframe(table, hide_index=True)


if __name__ == "__main__":
    st.set_page_config(page_title="Cost-aware text-to-SQL")
    render(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results")
