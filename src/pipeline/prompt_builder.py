"""Prompt construction using generation inputs and SQLite schema metadata."""

from collections.abc import Mapping

from .contracts import GenerationInput
from .schema_loader import TableSchema, _quote_identifier


def _render_table(name: str, table: TableSchema) -> str:
    definitions = [
        f"{_quote_identifier(column.name)} {column.data_type}".rstrip()
        for column in table.columns
    ]
    primary_key = table.primary_key
    if primary_key:
        key_columns = ", ".join(map(_quote_identifier, primary_key))
        definitions.append(f"PRIMARY KEY ({key_columns})")

    for fk in table.foreign_keys:
        columns = ", ".join(map(_quote_identifier, fk.columns))
        target = _quote_identifier(fk.referenced_table)
        referenced = [
            _quote_identifier(column) for column in fk.referenced_columns if column is not None
        ]
        if referenced:
            target += f" ({', '.join(referenced)})"
        definitions.append(f"FOREIGN KEY ({columns}) REFERENCES {target}")

    body = ",\n  ".join(definitions)
    return f"CREATE TABLE {_quote_identifier(name)} (\n  {body}\n);"


def build_prompt(request: GenerationInput, schema: Mapping[str, TableSchema]) -> str:
    """Build a provider-independent prompt from a question, evidence, and schema."""
    schema_text = "\n\n".join(_render_table(name, table) for name, table in schema.items())
    return (
        "Answer the question using the SQLite schema and any BIRD evidence below.\n"
        "Return exactly one valid, read-only SQLite SELECT query. A WITH clause "
        "is allowed. Return only SQL, without Markdown fences or explanation.\n\n"
        f"Database: {request.db_id}\n"
        f"Question: {request.question}\n"
        f"BIRD evidence: {request.evidence or '(none provided)'}\n\n"
        f"SQLite schema:\n{schema_text or '(no tables supplied)'}"
    )
