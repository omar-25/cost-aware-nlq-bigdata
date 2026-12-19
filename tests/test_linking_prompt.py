"""The SchemaGraphSQL-style linking prompt variant (experiments/linking_prompt_test.py)."""
from src.orchestration.linking import _expand, build_graph_prompt
from schema_linking.graph_builder import build_schema_graph

SCHEMA = {
    "a": {"columns": [{"name": "id"}, {"name": "b_id"}], "foreign_keys": [
        {"from_column": "b_id", "referenced_table": "b", "to_column": "id"}]},
    "b": {"columns": [{"name": "id"}, {"name": "c_id"}], "foreign_keys": [
        {"from_column": "c_id", "referenced_table": "c", "to_column": "id"}]},
    "c": {"columns": [{"name": "id"}, {"name": "name"}], "foreign_keys": []},
}


def test_prompt_lists_foreign_keys_and_separates_evidence():
    p = build_graph_prompt("How many?", "name refers to c.name", SCHEMA)
    assert "Foreign keys: a.b_id -> b.id" in p
    assert "Evidence" in p and "name refers to c.name" in p
    assert "source_tables" in p and "destination_tables" in p


def test_no_evidence_section_when_there_is_none():
    assert "Evidence" not in build_graph_prompt("How many?", "", SCHEMA)


def test_expansion_adds_the_joining_table():
    tables, paths = _expand('{"source_tables": ["a"], "destination_tables": ["c"]}',
                            SCHEMA, build_schema_graph(SCHEMA))
    assert tables == ["a", "b", "c"] and paths == [["a", "b", "c"]]
