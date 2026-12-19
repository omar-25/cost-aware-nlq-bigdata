"""Adapter around Member 3's `schema_linking` package."""
import json
import re
from dataclasses import dataclass

from schema_linking.graph_builder import build_schema_graph
from schema_linking.llm_schema_linker import run_schema_linking, validate_linking_result
from schema_linking.shortest_path import get_shortest_path_subgraph

from .config import Config
from .coordinator import CallResult, Coordinator
from .interfaces import LLMRequest, Question


@dataclass(frozen=True)
class LinkingOutput:
    tables: tuple
    max_path_length: int  # edges on the longest kept path
    n_columns: int
    call: CallResult
    fallback_reason: str = ""  # set when the full schema had to be used


def _json_object(text: str) -> str:
    """Member 3's validator calls json.loads directly; models often add ``` fences."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    return match.group(0) if match else text


def build_graph_prompt(question: str, evidence: str, schema: dict) -> str:
    """Variant of Member 3's linking prompt, following SchemaGraphSQL (Safdarian et
    al., 2025): source/destination are defined by role, the evidence has its own
    section, and foreign keys are listed. Same JSON reply format, so Member 3's
    validator and path expansion are reused unchanged."""
    blocks = []
    for table, details in schema.items():
        lines = [f"Table: {table}", f"Columns: {', '.join(c['name'] for c in details['columns'])}"]
        fks = [f"{table}.{fk['from_column']} -> {fk['referenced_table']}.{fk['to_column']}"
               for fk in details["foreign_keys"]]
        if fks:
            lines.append(f"Foreign keys: {'; '.join(fks)}")
        blocks.append("\n".join(lines))
    hint = f"\nEvidence (hints that name the columns and values to use):\n{evidence}\n" if evidence else ""
    return f"""You are a database schema linking assistant.

Identify the database tables needed to answer the question.

Database schema:
{(chr(10) * 2).join(blocks)}

Question:
{question}
{hint}
Return ONLY valid JSON in this format:
{{"source_tables": ["table1"], "destination_tables": ["table2"]}}

Definitions:
- source_tables: tables containing columns the question filters, groups, sorts or
  compares on, including every column or value mentioned in the evidence.
- destination_tables: tables containing the columns the question asks to return,
  including counted or aggregated columns.
- A table can appear in both lists. If one table answers everything, put it in
  source_tables and leave destination_tables empty.

Rules:
- Use only table names from the schema above. Do not invent names.
- Name every table whose columns are used, even for a single condition.
- Tables needed only to join two named tables are added automatically.
- Do not generate SQL.
"""


def _expand(reply: str, schema: dict, graph) -> tuple[list, list]:
    """Member 3's validation and shortest-path expansion, as in run_schema_linking."""
    result = validate_linking_result(reply, schema)
    src, dst = result["source_tables"], result["destination_tables"]
    if not src and not dst:
        raise ValueError("The LLM did not select any tables.")
    chosen = sorted(set(src + dst))
    if not dst:
        return chosen, []
    reduced, paths = get_shortest_path_subgraph(graph, src, dst)
    reduced.add_nodes_from(chosen)
    return sorted(reduced.nodes), paths


def link_tables(q: Question, schema: dict, coordinator: Coordinator, config: Config,
                prompt_style: str = "member3") -> LinkingOutput:
    """`prompt_style="graph"` uses `build_graph_prompt`; the default is Member 3's
    prompt, which produced every reported result."""
    calls: list[CallResult] = []

    def llm(prompt: str) -> str:
        request = LLMRequest(config.linking_model, prompt, 0.0, config.max_tokens)
        calls.append(coordinator.call(request, "linking"))
        return _json_object(calls[-1].text)

    # The linking prompt has no evidence slot, so evidence travels with the question.
    question = f"{q.question}\n\nEvidence:\n{q.evidence}" if q.evidence else q.question
    reason, path = "", 0
    try:
        if prompt_style == "graph":
            tables, paths = _expand(llm(build_graph_prompt(q.question, q.evidence, schema)),
                                    schema, build_schema_graph(schema))
            tables = tuple(tables)
        else:
            result = run_schema_linking(question, schema, build_schema_graph(schema), llm)
            tables, paths = tuple(result["graph_expanded_tables"]), result["paths"]
        path = max((len(p) - 1 for p in paths), default=0)
    except ValueError as err:  # invalid JSON, unknown table or empty selection
        tables, reason = tuple(sorted(schema)), str(err)[:200]
    n_columns = sum(len(schema[t]["columns"]) for t in tables)
    return LinkingOutput(tables, path, n_columns, calls[0], reason)
