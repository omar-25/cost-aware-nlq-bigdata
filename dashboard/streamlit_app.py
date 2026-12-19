"""Cost-aware text-to-SQL dashboard.   streamlit run dashboard/streamlit_app.py

Results: accuracy, cost, latency and the statistics behind them.
Live pipeline: one question through linking, parallel sampling, voting and escalation.
Question explorer: every recorded question and what each condition did with it.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # streamlit puts only this folder on the path
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

page = st.navigation(
    [
        st.Page("app_pages/results.py", title="Results", icon=":material/insights:",
                help="Accuracy, cost per 1,000 questions, latency and paired tests for "
                     "conditions A to E on the 296 scored BIRD questions."),
        st.Page("app_pages/live.py", title="Live pipeline", icon=":material/play_circle:",
                help="Run one question through schema linking, parallel cheap calls, "
                     "voting and escalation, and watch each phase happen."),
        st.Page("app_pages/explorer.py", title="Question explorer", icon=":material/table_view:",
                help="Every recorded question: which conditions got it right, the vote, "
                     "and the SQL each one wrote."),
    ],
    position="top",
)
page.run()
