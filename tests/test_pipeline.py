import json
import sqlite3
import tempfile
from pathlib import Path

import pytest

from src.orchestration import records
from src.orchestration.config import Config
from src.orchestration.coordinator import Coordinator, StopRun
from src.orchestration.interfaces import FatalError, Question, TransientError
from src.orchestration.pipeline import Pipeline
from src.orchestration.run import run
from tests.fakes import DictCache, ScriptedClient, TableExecutor, unthrottled


def table(*cols, fks=()):
    return {"columns": [{"name": c, "type": "TEXT", "primary_key": False} for c in cols],
            "foreign_keys": [{"referenced_table": t, "from_column": c, "to_column": c} for t, c in fks]}


SCHEMA = {"a": table("x", "b_id", fks=[("b", "b_id")]), "b": table("b_id", "c_id", fks=[("c", "c_id")]),
          "c": table("c_id")}
Q = Question(7, "db", "How many?", "EVIDENCE-TEXT", "simple", "GOLD-SECRET")
CFG = unthrottled(Config())
DB = Path(tempfile.mkdtemp()) / "db.sqlite"
with sqlite3.connect(DB) as _c:
    _c.executescript("""CREATE TABLE c (c_id TEXT PRIMARY KEY);
        CREATE TABLE b (b_id TEXT PRIMARY KEY, c_id TEXT REFERENCES c (c_id));
        CREATE TABLE a (x TEXT, b_id TEXT REFERENCES b (b_id));""")
ROWS = {"SELECT 1": ((1,),), "SELECT 2": ((2,),), "SELECT 3": ((3,),)}


def make(cheap, strong="SELECT 1", linking='```json\n{"source_tables": ["a"], "destination_tables": ["c"]}\n```',
         cache=None):
    """`cheap` lists the answer for each sample index."""
    def script(r):
        if r.model == CFG.strong_model:
            return strong
        if "schema linking assistant" in r.prompt:
            return linking
        return cheap[r.sample_index]
    client = ScriptedClient(script)
    coord = Coordinator(CFG, {"groq": client, "gemini": client},
                        DictCache() if cache is None else cache, sleep=lambda s: None)
    return Pipeline(CFG, coord, TableExecutor(ROWS, ((1,),), DB), {"db": SCHEMA}), client


def test_agreement_is_not_escalated_and_every_call_is_counted():
    p, client = make(["SELECT 1", "SELECT 1", "SELECT 2"])
    r = p.run(Q, "E")
    records.validate(r)
    assert r["correct"] and not r["escalated"]
    assert r["linked_tables"] == ["a", "b", "c"] and r["k"] == 3  # b added by the graph
    assert r["calls"] == len(client.requests) == 4
    assert r["calls_by_phase"] == {"linking": 1, "generation": 3, "retries": 0, "escalation": 0}
    assert r["tokens"]["generation"] == {"in": 300, "out": 30}
    json.dumps(r)


def test_disagreement_escalates_in_e_only():
    answers = ["SELECT 2", "SELECT 3", "broken"]
    d = make(answers)[0].run(Q, "D")
    e = make(answers)[0].run(Q, "E")
    assert d["sql"] == "SELECT 2" and not d["correct"] and d["calls_by_phase"]["escalation"] == 0
    assert e["sql"] == "SELECT 1" and e["correct"] and e["escalated"]
    assert e["escalation_reason"].startswith("disagreement")
    strong = CFG.models[CFG.strong_model]
    assert e["cost"]["escalation"] == pytest.approx((100 * strong.usd_in + 10 * strong.usd_out) / 1e6)
    assert {p: c for p, c in e["cost"].items() if p != "escalation"} \
        == {p: c for p, c in d["cost"].items() if p != "escalation"}


def test_all_candidates_fail():
    d = make(["x", "y", "z"])[0].run(Q, "D")
    assert not d["correct"] and d["votes"] == 0
    e = make(["x", "y", "z"])[0].run(Q, "E")
    assert e["correct"] and e["escalation_reason"].startswith("all_failed")


def test_strong_failure_keeps_the_cheap_answer():
    r = make(["SELECT 1", "SELECT 2", "SELECT 3"], strong="broken")[0].run(Q, "E")
    assert r["escalated"] and r["sql"] == "SELECT 1" and r["correct"]


def test_evidence_in_every_prompt_and_gold_in_none():
    p, client = make(["SELECT 2", "SELECT 3", "broken"])
    p.run(Q, "E")
    assert len(client.requests) == 5
    assert all("EVIDENCE-TEXT" in r.prompt and "GOLD-SECRET" not in r.prompt for r in client.requests)


def test_prompts_are_member2s_with_linked_or_full_schema():
    from src.pipeline import GenerationInput, build_prompt, load_schema
    p, client = make(["SELECT 2", "SELECT 3", "broken"], linking='{"source_tables": ["b"]}')
    p.run(Q, "E")
    generation = GenerationInput(Q.question_id, Q.db_id, Q.question, Q.evidence)
    linked = build_prompt(generation, load_schema(DB, table_names=["b"]))
    full = build_prompt(generation, load_schema(DB))
    by_phase = {r.model == CFG.strong_model: r.prompt for r in client.requests
                if "schema linking assistant" not in r.prompt}
    assert by_phase == {False: linked, True: full}


def test_fenced_or_chatty_replies_follow_member2s_extraction():
    r = make(["```sql\nSELECT 1\n```", "Here you go: SELECT 1", "SELECT 1"])[0].run(Q, "D")
    assert [c["sql"] for c in r["candidates"]] == ["SELECT 1", "", "SELECT 1"]
    assert r["votes"] == 2 and r["status"] == "correct"


def test_bad_linking_output_falls_back_to_full_schema():
    r = make(["SELECT 1"] * 5, linking='{"source_tables": ["nope"]}')[0].run(Q, "D")
    assert r["linking_fallback"] and r["linked_tables"] == ["a", "b", "c"] and r["k"] == CFG.k_large


def test_e_reuses_d_calls_from_the_cache():
    cache = DictCache()
    make(["SELECT 1"] * 3, cache=cache)[0].run(Q, "D")
    p, client = make(["SELECT 1"] * 3, cache=cache)
    p.run(Q, "E")
    assert client.requests == []


def test_run_resumes_and_refuses_mixed_settings(tmp_path):
    p, client = make(["SELECT 1"] * 3)
    assert run(p, [Q], ["D"], tmp_path) and run(p, [Q], ["D"], tmp_path)
    path = tmp_path / "condition_D.jsonl"
    assert len(records.load(path)) == 1 and len(client.requests) == 4
    path.write_text(path.read_text().replace(CFG.config_id(), "other"))
    with pytest.raises(FatalError):
        run(p, [Q], ["D"], tmp_path)


def test_infrastructure_failure_is_never_scored_as_a_wrong_answer(tmp_path):
    p, _ = make([TransientError("down")] * 3)
    assert run(p, [Q], ["D"], tmp_path) is False
    assert not (tmp_path / "condition_D.jsonl").exists()
    with pytest.raises(StopRun):
        run(p, [Q] * 3, ["D"], tmp_path)


def test_c_is_linking_plus_one_cheap_call_and_shares_ds_cache():
    cache = DictCache()
    p, client = make(["SELECT 1", "SELECT 2", "SELECT 3"], cache=cache)
    c = p.run(Q, "C")
    assert c["k"] == 1 and c["sql"] == "SELECT 1" and c["correct"] and not c["escalated"]
    assert c["calls_by_phase"] == {"linking": 1, "generation": 1, "retries": 0, "escalation": 0}
    assert client.requests[-1].model == CFG.voting_pool[0] and client.requests[-1].temperature == 0
    p.run(Q, "D")
    assert len(client.requests) == 2 + 2  # D adds only samples 1 and 2


def test_runner_keeps_conditions_aligned_when_a_question_fails(tmp_path):
    q2 = Question(8, "db", "Other?", "", "simple", "G")
    def script(r):
        if "schema linking assistant" in r.prompt:
            return '{"source_tables": ["a"]}'
        return TransientError("down") if "Other?" in r.prompt else "SELECT 1"
    client = ScriptedClient(script)
    coord = Coordinator(CFG, {"groq": client, "gemini": client}, DictCache(), sleep=lambda s: None)
    p = Pipeline(CFG, coord, TableExecutor(ROWS, ((1,),), DB), {"db": SCHEMA})
    assert run(p, [Q, q2], ["C", "D", "E"], tmp_path) is False
    for c in "CDE":
        assert [r["question_id"] for r in records.load(tmp_path / f"condition_{c}.jsonl")] == [7]


def test_interleave_alternates_databases_and_keeps_every_question():
    from src.orchestration.run import interleave
    qs = [Question(i, db, "q", "", "simple") for i, db in enumerate("aaabbc")]
    out = interleave(qs)
    assert [q.db_id for q in out] == list("abcaba") and sorted(q.question_id for q in out) == list(range(6))
