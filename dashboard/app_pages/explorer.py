import pandas as pd
import streamlit as st

from dashboard import data

st.title("Question explorer", anchor=False)
st.caption("Every scored question, which conditions got it right, and what D and E did. "
           "Open a row for the SQL each condition wrote.")

df, _ = data.frame()
recs, dev = data.records(), data.dev()
wide = df.pivot_table(index="question_id", columns="condition", values="correct",
                      aggfunc="first").astype(bool)
table = pd.DataFrame({
    "id": wide.index,
    "database": [dev[q]["db_id"] for q in wide.index],
    "difficulty": [dev[q]["difficulty"] for q in wide.index],
    "question": [dev[q]["question"] for q in wide.index],
    **{c: wide[c].to_numpy() for c in "ABCDE"},
    "k": [recs[("D", q)]["k"] for q in wide.index],
    "vote": [f"{recs[('D', q)]['votes']}/{recs[('D', q)]['k']}" for q in wide.index],
    "escalated": [recs[("E", q)]["escalated"] for q in wide.index],
    "usd_e": [sum(recs[("E", q)]["cost"].values()) for q in wide.index],
}).reset_index(drop=True)

VIEWS = {
    "All": lambda t: t,
    "Conditions disagree": lambda t: t[t[list("ABCDE")].nunique(axis=1) > 1],
    "E escalated": lambda t: t[t["escalated"]],
    "E right, A wrong": lambda t: t[t["E"] & ~t["A"]],
    "A right, E wrong": lambda t: t[t["A"] & ~t["E"]],
}
with st.container(horizontal=True, vertical_alignment="bottom"):
    view = st.segmented_control("Show", list(VIEWS), default="All", required=True,
                                key="explore_view")
    dbs = st.multiselect("Databases", sorted(table["database"].unique()), key="explore_dbs",
                         placeholder="All databases")
    levels = st.pills("Difficulty", ["simple", "moderate", "challenging"], selection_mode="multi",
                      key="explore_difficulty")

shown = VIEWS[view](table)
if dbs:
    shown = shown[shown["database"].isin(dbs)]
if levels:
    shown = shown[shown["difficulty"].isin(levels)]
shown = shown.reset_index(drop=True).assign(details=":material/visibility: View")
st.caption(f"{len(shown)} of {len(table)} questions. " + " · ".join(
    f"{c} right on {int(shown[c].sum())}" for c in "ABCDE"))


@st.dialog("Question details", width="large", position="right")
def details(qid: int) -> None:
    q = dev[qid]
    st.markdown(f"**q{qid}** · {q['db_id']} · {q['difficulty']}")
    st.markdown(q["question"])
    if q["evidence"]:
        st.caption(f"**Evidence:** {q['evidence']}")
    with st.expander("Reference SQL from BIRD"):
        st.code(q["SQL"], language="sql", wrap_lines=True)
    if st.button("Open in the live pipeline", icon=":material/play_circle:", key="explore_open"):
        st.session_state.live_source = "BIRD dev question"
        st.session_state.live_db = "All databases"
        st.session_state.live_qid = qid
        st.switch_page("app_pages/live.py")
    for tab, c in zip(st.tabs(list("ABCDE")), "ABCDE"):
        r = recs[(c, qid)]
        with tab:
            mark = ":green-badge[:material/check: Correct]" if r["correct"] else \
                f":red-badge[:material/close: Wrong ({r.get('status', '').replace('_', ' ')})]"
            st.markdown(f"{mark} · {data.CONDITIONS[c]}")
            st.caption(f"${sum(r['cost'].values()):.6f} · {r['calls']} calls · "
                       f"{r['latency_s']:.2f} s")
            st.code(r["sql"] or "-- no SQL", language="sql", wrap_lines=True)
            if c in "CDE":
                st.markdown(f"**Linked tables:** {', '.join(r['linked_tables'])}")
            if c in "DE":
                st.markdown(f"**k = {r['k']}** ({r['k_reason']}) · **vote** {r['votes']} of "
                            f"{r['k']}, {r['n_groups']} distinct results")
                st.dataframe(pd.DataFrame([{
                    "Answer": i + 1, "Model": cand["model"].split("/")[-1],
                    "Ran": cand["ok"], "Rows": cand["n_rows"], "SQL": cand["sql"],
                } for i, cand in enumerate(r["candidates"])]), hide_index=True,
                    alt="The cheap answers D and E voted on")
                if r["escalation_reason"]:
                    st.caption(f"Weak vote: {r['escalation_reason']}")
            if c == "E" and r["escalated"]:
                st.markdown("**Strong model's SQL**")
                st.code(r["strong_sql"] or "-- no SQL", language="sql", wrap_lines=True)


st.dataframe(
    shown, hide_index=True, height=560, key="explore_table",
    alt="Scored questions with the correctness of each condition",
    column_config={
        "id": st.column_config.NumberColumn("ID", pinned=True),
        "database": "Database", "difficulty": "Difficulty",
        "question": st.column_config.TextColumn("Question", width="large"),
        **{c: st.column_config.CheckboxColumn(c, help=data.CONDITIONS[c]) for c in "ABCDE"},
        "k": st.column_config.NumberColumn("k", help="Cheap answers D sampled"),
        "vote": st.column_config.TextColumn("Vote", help="Answers in the winning result group"),
        "escalated": st.column_config.CheckboxColumn("Escalated", help="E called the strong model"),
        "usd_e": st.column_config.NumberColumn("E cost", format="$%.6f"),
        "details": st.column_config.ButtonColumn("Details", key="explore_click", type="tertiary"),
    },
)
if (click := st.session_state.get("explore_click")) is not None:
    details(int(shown.iloc[click.row]["id"]))
