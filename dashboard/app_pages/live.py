import queue
import time
from typing import Any

import pandas as pd
import streamlit as st

from dashboard import data
from dashboard.live_runner import Player, Run
from src.orchestration.config import Config
from src.orchestration.interfaces import Question

CFG = Config()
SPEEDS = {"As recorded": 1.0, "4× faster": 0.25, "Instant": 0.0}
DEMO = {3: "Clear 5 of 5 vote", 56: "Escalation fixes it", 141: "Escalation fixes it",
        1317: "Never run before"}
dev = data.dev()
recorded = data.recorded_ids()


def short(model: str) -> str:
    return model.split("/")[-1]


def pick_demo() -> None:
    choice = st.session_state.live_demo
    if choice is not None:
        st.session_state.live_source = "BIRD dev question"
        st.session_state.live_db = "All databases"
        st.session_state.live_qid = int(choice)
        st.session_state.live_demo = None  # a one-shot shortcut, not a filter


st.title("Live pipeline", anchor=False)
st.caption("One question through schema linking, k cheap answers in parallel, a vote on "
           "their results and, in E, escalation to the strong model.")

# ---------------------------------------------------------------- input
with st.container(border=True):
    st.pills("Demo questions", list(DEMO), key="live_demo", on_change=pick_demo,
             format_func=lambda q: f"q{q} · {DEMO[q]}")
    st.session_state.setdefault("live_source", "BIRD dev question")  # also set by other pages
    source = st.segmented_control("Question source", ["BIRD dev question", "Your own question"],
                                  required=True, key="live_source",
                                  label_visibility="collapsed")
    if source == "BIRD dev question":
        dbs = ["All databases", *data.databases()]
        left, right = st.columns([1, 3])
        db = left.selectbox("Database", dbs, key="live_db")
        ids = [q for q, r in dev.items() if db == "All databases" or r["db_id"] == db]
        if st.session_state.get("live_qid") not in ids:
            st.session_state.live_qid = next((q for q in ids if q in recorded), ids[0])
        qid = right.selectbox(
            "Question", ids, key="live_qid",
            format_func=lambda q: f"q{q} · {dev[q]['db_id']} · {dev[q]['difficulty']} · "
                                  f"{dev[q]['question']}")
        question = data.question(qid)
        if question.evidence:
            st.caption(f"**Evidence:** {question.evidence}")
        replay = qid in recorded
    else:
        left, right = st.columns([1, 3])
        db = left.selectbox("Database", data.databases(), key="live_own_db")
        text = right.text_input("Question", key="live_own_q",
                                placeholder="For example: How many schools are in Fresno?")
        evidence = st.text_input("Evidence (optional)", key="live_own_evidence",
                                 placeholder="Hints about columns or values, as in BIRD")
        question = Question(-1, db, text.strip(), evidence.strip(), "custom", "")
        replay = False

    with st.container(horizontal=True, vertical_alignment="bottom"):
        condition = st.segmented_control(
            "Condition", ["C", "D", "E"], default="E", required=True, key="live_condition",
            format_func=lambda c: f"{c}: {data.CONDITIONS[c]}")
        speed = st.segmented_control("Replay speed", list(SPEEDS), default="As recorded",
                                     required=True, key="live_speed",
                                     help="Saved answers return instantly; this replays them "
                                          "with the timing of the original run.")
        start = st.button("Run", type="primary", icon=":material/play_arrow:", key="live_run",
                          disabled=not question.question)
    if replay:
        st.caption(":green-badge[:material/history: Replay] Answers for this question are saved, "
                   "so no API calls are made.")
    else:
        st.caption(":orange-badge[:material/bolt: Live] No saved answers: this makes real calls "
                   "to Groq and Gemini on the free tier (linking, k answers, maybe escalation).")


# ---------------------------------------------------------------- timeline
class Timeline:
    """Draws the run as a step timeline, one event at a time."""

    def __init__(self, box, q: Question, condition: str):
        self.q, self.condition = q, condition
        self.stats = box.empty()
        self.steps = box.container()
        self.events: list[tuple[str, dict]] = []
        self.calls = self.tokens = 0
        self.usd = 0.0
        self.samples: dict[int, dict] = {}
        self.slots: dict[int, Any] = {}  # st.empty slots; no public type
        self.executed: dict[int, dict] = {}
        self.status: dict[str, Any] = {}  # st.status containers
        self.vote: dict = {}

    # ------------------------------------------------------------ helpers
    def count(self, d: dict, model: str) -> None:
        self.calls += 1 + d.get("failed_attempts", 0)
        self.tokens += d["tokens_in"] + d["tokens_out"]
        self.usd += data.call_cost(model, d["tokens_in"], d["tokens_out"])

    def tick(self, elapsed: float) -> None:
        with self.stats.container(horizontal=True):
            st.metric("Elapsed", f"{elapsed:.1f} s", border=True)
            st.metric("Model calls", self.calls, border=True)
            st.metric("Tokens", f"{self.tokens:,}", border=True)
            st.metric("Cost", f"${self.usd:.5f}", border=True,
                      help="List price of the calls so far.")

    def schema_graph(self, slot, kept=None) -> None:
        schema = data.schema(self.q.db_id)
        names = {"kept": "Kept by linking", "dropped": "Left out", "all": "Table"}
        cats = ["kept", "dropped"] if kept is not None else ["all"]
        nodes = [{"name": t, "category": 0 if kept is None or t in kept else 1,
                  "symbolSize": 34 if kept and t in kept else 24} for t in schema]
        links = [{"source": t, "target": fk["referenced_table"]} for t, d in schema.items()
                 for fk in d["foreign_keys"] if fk["referenced_table"] in schema]
        categories: list[dict[str, Any]] = [{"name": names[c]} for c in cats]
        if kept is not None:
            categories[1]["itemStyle"] = {"color": "#94A3B8"}
        slot.echarts_chart({
            "legend": {"bottom": 0, "data": [c["name"] for c in categories]},
            "tooltip": {},
            "series": [{"type": "graph", "layout": "force", "roam": True, "draggable": True,
                        "force": {"repulsion": 260, "edgeLength": 90},
                        "label": {"show": True, "position": "right"},
                        "categories": categories, "data": nodes, "links": links,
                        "lineStyle": {"opacity": 0.6}}],
        }, height=260, alt=f"Foreign-key graph of {self.q.db_id}"
                           + (f": linking kept {', '.join(kept)}" if kept else ""))

    def step(self, name: str, label: str, state: str = "running", expanded: bool = True):
        s = self.steps.status(label, type="step", state=state, expanded=expanded)
        self.status[name] = s
        return s

    # ------------------------------------------------------------ events
    def handle(self, step: str, d: dict) -> None:
        self.events.append((step, d))
        getattr(self, f"on_{step}")(d)

    def on_linking_start(self, d):
        s = self.step("linking", f":shimmer[Schema linking] · {short(d['model'])} picks the "
                                 f"tables, out of {len(d['tables'])}")
        self.graph = s.empty()
        self.schema_graph(self.graph)

    def on_linking_done(self, d):
        self.count(d, CFG.linking_model)
        kept = d["tables"]
        label = (f"Schema linking · kept {len(kept)} of {len(data.schema(self.q.db_id))} tables · "
                 f"{d['latency_s']:.2f} s")
        s = self.status["linking"]
        s.update(label=label, state="complete")
        self.schema_graph(self.graph, set(kept))
        if d["fallback"]:
            s.warning(f"Linking failed ({d['fallback']}), so the full schema is used.")
        else:
            s.caption(f"Foreign-key paths added the join tables. {d['n_columns']} columns kept; "
                      f"longest join path {d['max_path_length']}.")

    def on_k(self, d):
        if self.condition != "C":
            s = self.step("k", f"Choose k · k = {d['k']} because {d['reason']}", "complete",
                          expanded=False)
            s.caption("k = 2 for one table; 5 when linking failed, or for 4+ tables, a join "
                      "path of 3+ or 60+ columns; otherwise 3.")
        self.k = d["k"]
        s = self.step("generate", f":shimmer[Generating {d['k']} answer"
                                  f"{'s in parallel' if d['k'] > 1 else ''}]")
        s.caption(f"Prompt: the question, evidence and the linked tables "
                  f"({d['prompt_chars']:,} characters).")
        self.progress = s.progress(0.0, text=f"0 of {d['k']} answers")
        cols = s.columns(min(d["k"], 3))
        for i, sample in enumerate(d["samples"]):
            with cols[i % len(cols)].container(border=True):
                st.markdown(f"**Answer {i + 1}** · {short(sample['model'])}")
                st.caption(f"temperature {sample['temperature']:g}")
                self.slots[sample["index"]] = st.empty()
                self.slots[sample["index"]].markdown(":shimmer[Writing SQL…]")

    def on_sample_done(self, d):
        self.count(d, d["model"])
        self.samples[d["index"]] = d
        with self.slots[d["index"]].container():
            st.caption(f":material/timer: {d['latency_s']:.2f} s · {d['tokens_in']:,} in / "
                       f"{d['tokens_out']:,} out tokens")
            if d["sql"]:
                st.code(d["sql"], language="sql", wrap_lines=True)
            else:
                st.error("No SQL in the reply.")
        done = len(self.samples)
        self.progress.progress(done / self.k, text=f"{done} of {self.k} answers")
        if done == self.k:
            lat = [s["latency_s"] for s in self.samples.values()]
            label = f"Generated {self.k} answer{'s' if self.k > 1 else ''}"
            if self.k > 1:
                label += f" in parallel · slowest {max(lat):.2f} s, one after another {sum(lat):.2f} s"
            else:
                label += f" · {lat[0]:.2f} s"
            self.status["generate"].update(label=label, state="complete")

    def on_executed(self, d):
        if "vote" not in self.status:
            title = "Run each answer and vote on the results" if self.k > 1 else "Run the answer"
            s = self.step("vote", f":shimmer[{title}]")
            self.table = s.empty()
            self.vote_note = s.container()
        self.executed[d["index"]] = d
        self.draw_table()

    def draw_table(self, groups=None, winner=None):
        rows = []
        for i, e in sorted(self.executed.items()):
            group = next((g + 1 for g, members in enumerate(groups or []) if i in members), None)
            rows.append({"Answer": i + 1, "Model": short(self.samples[i]["model"]),
                         "Ran": "yes" if e["ok"] else "no", "Rows": e["n_rows"] if e["ok"] else None,
                         "Result group": group, "Winner": i == winner if groups is not None else None,
                         "First rows / error": str(e["rows"][:3]) if e["ok"] else e["error"][:120]})
        self.table.dataframe(pd.DataFrame(rows), hide_index=True,
                             alt="Each answer, whether it ran, and which result group it is in")

    def on_vote(self, d):
        self.vote = d
        self.draw_table(d["groups"], d["winner"])
        s, box = self.status["vote"], self.vote_note
        if self.k == 1:
            s.update(label="Ran the answer" + ("" if d["winner"] is not None else " · it failed"),
                     state="complete" if d["winner"] is not None else "error")
        else:
            clear = d["clear_majority"]
            badge = ":green-badge[Clear majority]" if clear else ":orange-badge[No clear majority]"
            agree = f"{d['votes']} of {d['n_candidates']} answers return the same rows"
            s.update(label=f"Vote · {agree} · {'clear majority' if clear else 'weak'}",
                     state="complete")
            box.markdown(f"{badge} {agree}. A clear majority needs more than half "
                         f"({d['n_candidates'] // 2 + 1}).")
            if d["groups"]:
                votes = pd.DataFrame({"group": [f"Group {g + 1}" for g in range(len(d["groups"]))],
                                      "votes": [len(m) for m in d["groups"]]})
                box.echarts_chart({
                    "dataset": {"source": votes}, "tooltip": {},
                    "grid": {"left": 70, "right": 30, "top": 10, "bottom": 30},
                    "xAxis": {"type": "value", "max": d["n_candidates"], "minInterval": 1},
                    "yAxis": {"type": "category", "inverse": True},
                    "series": [{"type": "bar", "encode": {"x": "votes", "y": "group"},
                                "label": {"show": True, "position": "right"}}],
                }, height=60 + 30 * len(votes), alt=f"Votes per result group: {agree}")
            if self.condition == "D" and d["reason"]:
                box.caption(f":material/info: E would escalate this question ({d['reason']}).")
        if self.condition == "E" and not d["escalate"]:
            self.step("escalate", "No escalation · the cheap answers agree", "complete",
                      expanded=False).caption("E only calls the strong model when the vote is weak.")

    def on_escalation_start(self, d):
        s = self.step("escalate", f":shimmer[Escalating to {short(d['model'])}] with the full schema")
        s.caption(f"Why: {self.vote['reason']}")
        self.esc_slot = s.empty()

    def on_escalation_done(self, d):
        self.count(d, d["model"])
        self.esc = d
        with self.esc_slot.container():
            st.code(d["sql"] or "-- no SQL in the reply", language="sql", wrap_lines=True)
            st.caption(f"{d['latency_s']:.2f} s · {d['tokens_in']:,} in / {d['tokens_out']:,} out "
                       f"tokens · {'ran, ' + str(d['n_rows']) + ' rows' if d['ok'] else 'failed: ' + d['error'][:100]}")
        used = "its answer is used" if d["used"] else "its SQL failed, so the vote's answer is kept"
        self.status["escalate"].update(
            label=f"Escalated to {short(d['model'])} · {d['latency_s']:.2f} s · {used}",
            state="complete")

    def on_scored(self, d):
        status = d["status"]
        if d["correct"] is None:
            badge, state = ":gray-badge[Not scored: no reference SQL]", "complete"
        elif d["correct"]:
            badge, state = ":green-badge[:material/check: Correct]", "complete"
        else:
            badge, state = f":red-badge[:material/close: Wrong ({status.replace('_', ' ')})]", "error"
        s = self.step("final", f"Final answer · {badge}", state)
        s.code(d["sql"] or "-- no SQL", language="sql", wrap_lines=True)
        rows = self.final_rows(d["sql"])
        if rows is not None:
            s.dataframe(pd.DataFrame(rows), hide_index=True, alt="Rows returned by the final answer")
        if self.q.gold_sql:
            with s.expander("Reference SQL from BIRD"):
                st.code(self.q.gold_sql, language="sql", wrap_lines=True)

    def final_rows(self, sql):
        if getattr(self, "esc", None) and self.esc["used"]:
            return self.esc["rows"] if self.esc["ok"] else None
        for i, s in self.samples.items():
            if s["sql"] == sql and self.executed.get(i, {}).get("ok"):
                return self.executed[i]["rows"]
        return None

    def on_finished(self, d):
        r = d["record"]
        with self.steps.container(border=True):
            st.markdown("**Where the time went**")
            lanes, bars, t = [], [], 0.0
            link = next(e for s, e in self.events if s == "linking_done")
            lanes.append("Linking")
            bars.append(("Linking", 0.0, link["latency_s"]))
            t = link["latency_s"]
            for i, s in sorted(self.samples.items()):
                lane = f"Answer {i + 1} ({short(s['model'])})"
                lanes.append(lane)
                bars.append((lane, t, t + s["latency_s"]))
            t += max(s["latency_s"] for s in self.samples.values())
            if getattr(self, "esc", None):
                lanes.append("Escalation")
                bars.append(("Escalation", t, t + self.esc["latency_s"]))
                t += self.esc["latency_s"]
            st.echarts_chart({
                "tooltip": {"formatter": "{b}"},
                "grid": {"left": 160, "right": 30, "top": 10, "bottom": 40},
                "xAxis": {"type": "value", "min": 0, "max": round(t * 1.05, 2), "name": "seconds",
                          "nameLocation": "middle", "nameGap": 25},
                "yAxis": {"type": "category", "data": lanes, "inverse": True},
                "series": [{"type": "lines", "coordinateSystem": "cartesian2d",
                            "lineStyle": {"width": 16, "opacity": 1},
                            "data": [{"name": f"{lane}: {end - start:.2f} s",
                                      "coords": [[start, lane], [end, lane]]}
                                     for lane, start, end in bars]}],
            }, height=60 + 34 * len(lanes),
                alt="Timeline of the model calls: the answers run at the same time")
            seq = sum(end - start for _, start, end in bars)
            st.caption(f"API time {t:.2f} s on the critical path; the same calls one after another "
                       f"would take {seq:.2f} s. Recorded latency including SQL: {r['latency_s']:.2f} s.")
        self.compare(r)

    def compare(self, r):
        """How the recorded baselines did on the same question."""
        recs = data.records()
        base = [(c, recs.get((c, self.q.question_id))) for c in "AB"]
        base = [(c, b) for c, b in base if b]
        if not base:
            return
        with self.steps.container(border=True):
            st.markdown("**Same question in the baselines (recorded runs)**")
            rows = [{"Condition": c, "What it does": data.CONDITIONS[c],
                     "Correct": b["correct"], "Cost $": sum(b["cost"].values()),
                     "Latency s": b["latency_s"]} for c, b in base]
            rows.append({"Condition": f"{self.condition} (this run)",
                         "What it does": data.CONDITIONS[self.condition], "Correct": r["correct"],
                         "Cost $": sum(r["cost"].values()), "Latency s": r["latency_s"]})
            st.dataframe(pd.DataFrame(rows), hide_index=True, alt="This run next to A and B",
                         column_config={"Cost $": st.column_config.NumberColumn(format="$%.6f"),
                                        "Latency s": st.column_config.NumberColumn(format="%.2f")})

    def on_failed(self, d):
        self.steps.error(d["message"], title="The run stopped")


def play(q: Question, condition: str, speed: float) -> None:
    timeline = Timeline(st.container(), q, condition)
    run = Run(data.pipeline(), q, condition)
    player = Player(speed=speed)
    shown_start = time.monotonic()
    finished = False
    while not finished:
        try:
            while True:
                player.add(run.events.get_nowait())
        except queue.Empty:
            pass
        for e in player.ready(time.monotonic()):
            timeline.handle(e.step, e.data)
            finished = finished or e.step in ("finished", "failed")
        timeline.tick(time.monotonic() - shown_start)
        time.sleep(0.08)
    st.session_state.live_last = {"question": q, "condition": condition,
                                  "events": timeline.events,
                                  "elapsed": time.monotonic() - shown_start}


def redraw(last: dict) -> None:
    timeline = Timeline(st.container(), last["question"], last["condition"])
    for step, d in last["events"]:
        timeline.handle(step, d)
    timeline.tick(last["elapsed"])


if start:
    play(question, condition, SPEEDS[speed])
elif last := st.session_state.get("live_last"):
    st.caption(f":material/history: Last run: q{last['question'].question_id if last['question'].question_id >= 0 else ' (your own)'} "
               f"· condition {last['condition']}")
    redraw(last)
