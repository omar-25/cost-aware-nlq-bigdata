import streamlit as st

from dashboard import data

st.title("Results", anchor=False)
summary = data.summary()
n = int(summary["questions"].iloc[0])
st.caption(f"{n} BIRD dev questions answered by all five conditions. Costs are list prices "
           "in US dollars; runs used free tiers.")
for warning in data.frame()[1]:
    st.caption(f":material/info: {warning}")

by = summary.set_index("condition")
a, b, e = by.loc["A"], by.loc["B"], by.loc["E"]
pts = lambda x, y: f"{(x - y) * 100:+.1f} pts vs A"  # noqa: E731

with st.grid(4, gap="medium"):
    st.metric("Best accuracy: E", f"{e.accuracy:.1%}", pts(e.accuracy, a.accuracy), border=True,
              help="Linking, k cheap answers, a vote on their results, and escalation to the "
                   "strong model when the vote is weak.")
    st.metric("Cost of E per 1,000 questions", f"${e.usd_per_1k:.2f}",
              f"{e.usd_per_1k / a.usd_per_1k - 1:+.0%} vs A", delta_color="inverse", border=True)
    st.metric("Cheap model alone: B", f"{b.accuracy:.1%}", pts(b.accuracy, a.accuracy), border=True,
              help=f"B costs ${b.usd_per_1k:.2f} per 1,000 questions, A ${a.usd_per_1k:.2f}.")
    st.metric("Median latency of E", f"{e.latency_median_s:.1f} s",
              f"{e.latency_median_s - a.latency_median_s:+.1f} s vs A", delta_color="inverse",
              border=True)

HEIGHT = 300
left, right = st.columns(2)
with left.container(border=True, height="stretch"):
    st.markdown("**Accuracy against cost**")
    st.caption("Up and to the left is better. Hover for the 95% interval.")
    chart = summary.round({"usd_per_1k": 2}).assign(accuracy_pct=(summary["accuracy"] * 100).round(1),
                           low=(summary["acc_low"] * 100).round(1), high=(summary["acc_high"] * 100).round(1))
    st.echarts_chart({
        "dataset": {"source": chart[["condition", "usd_per_1k", "accuracy_pct", "low", "high", "name"]]},
        "tooltip": {"trigger": "item",
                    "formatter": "{@condition}: {@name}<br/>{@accuracy_pct}% (95% CI {@low}–{@high})"
                                 "<br/>${@usd_per_1k} per 1,000 questions"},
        "grid": {"left": 50, "right": 30, "top": 20, "bottom": 50},
        "xAxis": {"type": "value", "name": "$ per 1,000 questions", "nameLocation": "middle",
                  "nameGap": 30, "min": 0},
        "yAxis": {"type": "value", "name": "Accuracy %", "min": 50, "max": 70},
        "series": [{"type": "scatter", "symbolSize": 22,
                    "encode": {"x": "usd_per_1k", "y": "accuracy_pct"},
                    "label": {"show": True, "formatter": "{@condition}", "position": "right",
                              "fontWeight": "bold"}}],
    }, height=HEIGHT, alt="E is the most accurate condition and the most expensive; B is cheapest "
                          "and as accurate as A")

with right.container(border=True, height="stretch"):
    st.markdown("**Where the money goes**")
    st.caption("$ per 1,000 questions, split by phase.")
    phases = data.phases()
    st.echarts_chart({
        "dataset": {"source": phases},
        "legend": {"bottom": 0},
        "tooltip": {"trigger": "axis", "valueFormatter": "dollar"},
        "grid": {"left": 50, "right": 20, "top": 20, "bottom": 50},
        "xAxis": {"type": "category"},
        "yAxis": {"type": "value"},
        "series": [{"type": "bar", "stack": "cost", "name": p.capitalize(),
                    "encode": {"x": "condition", "y": p}}
                   for p in ("linking", "generation", "retries", "escalation")],
    }, height=HEIGHT, alt="Generation is most of the cost; D and E cost most because they make "
                          "several cheap calls per question")

left, right = st.columns(2)
with left.container(border=True, height="stretch"):
    st.markdown("**Accuracy by difficulty**")
    st.caption("Percent correct within each BIRD difficulty level.")
    diff = data.difficulty()
    st.echarts_chart({
        "dataset": {"source": diff},
        "legend": {"bottom": 0},
        "tooltip": {"trigger": "axis", "valueFormatter": "%.1f%%"},
        "grid": {"left": 40, "right": 20, "top": 20, "bottom": 50},
        "xAxis": {"type": "category"},
        "yAxis": {"type": "value", "max": 100},
        "series": [{"type": "bar", "name": c, "encode": {"x": "difficulty", "y": c}}
                   for c in "ABCDE"],
    }, height=HEIGHT, alt="E leads A at every difficulty level; all conditions drop sharply "
                          "from simple to moderate questions")

with right.container(border=True, height="stretch"):
    st.markdown("**Latency**")
    st.caption("Seconds per question: the parallel calls overlap, so D and E pay for the slowest one.")
    st.echarts_chart({
        "dataset": {"source": summary[["condition", "latency_median_s", "latency_p95_s"]]},
        "legend": {"bottom": 0},
        "tooltip": {"trigger": "axis", "valueFormatter": "%.2f s"},
        "grid": {"left": 40, "right": 20, "top": 20, "bottom": 50},
        "xAxis": {"type": "category"},
        "yAxis": {"type": "value"},
        "series": [{"type": "bar", "name": "Median", "encode": {"x": "condition", "y": "latency_median_s"}},
                   {"type": "bar", "name": "95th percentile",
                    "encode": {"x": "condition", "y": "latency_p95_s"}}],
    }, height=HEIGHT, alt="D and E take about 3 seconds at the median, A about 1 second; "
                          "their slowest questions take much longer")

st.subheader("Voting and escalation", anchor=False)
v = data.voting()
with st.grid(4, gap="medium"):
    st.metric("Accuracy with a clear majority", f"{v['clear_correct'] / v['clear_n']:.1%}",
              f"{v['clear_correct']} of {v['clear_n']} questions", delta_color="off", delta_arrow="off", border=True,
              help="More than half of D's k answers returned the same rows.")
    st.metric("Accuracy without one", f"{v['weak_correct'] / v['weak_n']:.1%}",
              f"{v['weak_correct']} of {v['weak_n']} questions", delta_color="off", delta_arrow="off", border=True,
              help="These are the questions E sends to the strong model.")
    st.metric("Escalations in E", v["escalated"], f"fixed {v['fixed']}, broke {v['broke']}",
              delta_color="off", delta_arrow="off", border=True,
              help=f"Of the {v['escalated']} escalated questions, the strong model fixed "
                   f"{v['fixed']}, broke {v['broke']} and left {v['same']} unchanged.")
    ks = ", ".join(f"k={k}: {c}" for k, c in v["k"].items())
    st.metric("Answers per question in D", f"{sum(k * c for k, c in v['k'].items()) / sum(v['k'].values()):.2f}",
              ks, delta_color="off", delta_arrow="off", border=True,
              help="k is 2 for one table, 5 for big or failed linking, else 3.")

left, right = st.columns([3, 2])
with left.container(border=True, height="stretch"):
    st.markdown("**Paired tests**")
    st.caption("Same questions in both conditions. Exact McNemar test; with 6 comparisons the "
               "Bonferroni threshold is p < 0.0083.")
    st.dataframe(data.paired(), hide_index=True, alt="Paired McNemar tests between conditions",
                 column_config={
                     "comparison": "Comparison",
                     "only_first": st.column_config.NumberColumn("Only first right"),
                     "only_second": st.column_config.NumberColumn("Only second right"),
                     "p": st.column_config.NumberColumn("p", format="%.3f"),
                     "significant": st.column_config.CheckboxColumn("Significant after correction"),
                 })
with right.container(border=True, height="stretch"):
    st.markdown("**Schema linking quality**")
    st.caption("Tables kept by linking compared with the tables the gold SQL uses.")
    lq = data.linking_quality()
    with st.container(horizontal=True):
        st.metric("Precision", f"{lq['precision']:.1%}")
        st.metric("Recall", f"{lq['recall']:.1%}")
        st.metric("F1", f"{lq['f1']:.1%}")
    st.caption(f"Every gold table kept on {lq['all_gold_kept']} of {lq['n']} questions.")

with st.expander("All numbers", icon=":material/table:"):
    st.dataframe(summary[["condition", "name", "questions", "correct", "accuracy", "acc_low",
                          "acc_high", "usd_per_1k", "tokens_per_question", "calls_per_question",
                          "latency_median_s", "latency_p95_s", "escalated_share"]],
                 hide_index=True, alt="Summary of every condition",
                 column_config={
                     "condition": "Condition", "name": "What it does", "questions": "Questions",
                     "correct": "Correct",
                     "accuracy": st.column_config.NumberColumn("Accuracy", format="percent"),
                     "acc_low": st.column_config.NumberColumn("95% CI low", format="percent"),
                     "acc_high": st.column_config.NumberColumn("95% CI high", format="percent"),
                     "usd_per_1k": st.column_config.NumberColumn("$ per 1k", format="$%.2f"),
                     "tokens_per_question": st.column_config.NumberColumn("Tokens", format="%d"),
                     "calls_per_question": st.column_config.NumberColumn("Calls", format="%.2f"),
                     "latency_median_s": st.column_config.NumberColumn("Median s", format="%.2f"),
                     "latency_p95_s": st.column_config.NumberColumn("p95 s", format="%.2f"),
                     "escalated_share": st.column_config.NumberColumn("Escalated", format="percent"),
                 })
