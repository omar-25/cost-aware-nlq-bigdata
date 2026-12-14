"""Adapter around Member 3's `schema_linking` package."""
import json
import re
from dataclasses import dataclass

from schema_linking.graph_builder import build_schema_graph
from schema_linking.llm_schema_linker import run_schema_linking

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


def link_tables(q: Question, schema: dict, coordinator: Coordinator, config: Config) -> LinkingOutput:
    calls: list[CallResult] = []

    def llm(prompt: str) -> str:
        request = LLMRequest(config.linking_model, prompt, 0.0, config.max_tokens)
        calls.append(coordinator.call(request, "linking"))
        return _json_object(calls[-1].text)

    # The linking prompt has no evidence slot, so evidence travels with the question.
    question = f"{q.question}\n\nEvidence:\n{q.evidence}" if q.evidence else q.question
    reason, path = "", 0
    try:
        result = run_schema_linking(question, schema, build_schema_graph(schema), llm)
        tables = tuple(result["graph_expanded_tables"])
        path = max((len(p) - 1 for p in result["paths"]), default=0)
    except ValueError as err:  # invalid JSON, unknown table or empty selection
        tables, reason = tuple(sorted(schema)), str(err)[:200]
    n_columns = sum(len(schema[t]["columns"]) for t in tables)
    return LinkingOutput(tables, path, n_columns, calls[0], reason)
