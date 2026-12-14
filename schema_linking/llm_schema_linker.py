
import json


def build_schema_linking_prompt(question, schema):
    """
    Build a provider-independent prompt for selecting
    relevant source and destination tables.
    """

    schema_description = []

    for table_name, details in schema.items():
        columns = [
            column["name"]
            for column in details["columns"]
        ]

        schema_description.append(
            f"Table: {table_name}\n"
            f"Columns: {', '.join(columns)}"
        )

    schema_text = "\n\n".join(schema_description)

    prompt = f"""
You are a database schema linking assistant.

Your task is to identify the database tables
needed to answer the user's question.

Database Schema:
{schema_text}

User Question:
{question}

Return ONLY valid JSON in this format:

{{
    "source_tables": ["table1"],
    "destination_tables": ["table2"]
}}

Rules:
- Use only table names from the provided schema.
- Do not invent table names.
- Include all tables needed to answer the question.
- If the question needs only one table, use that table
  in source_tables and leave destination_tables empty.
- Do not generate SQL.
"""

    return prompt


def validate_linking_result(result, schema):
    """
    Validate table names returned by the LLM.
    """

    if isinstance(result, str):
        result = json.loads(result)

    if not isinstance(result, dict):
        raise ValueError("LLM response must be a JSON object.")

    source_tables = result.get("source_tables", [])
    destination_tables = result.get("destination_tables", [])

    if not isinstance(source_tables, list):
        raise ValueError("source_tables must be a list.")

    if not isinstance(destination_tables, list):
        raise ValueError("destination_tables must be a list.")

    valid_tables = set(schema.keys())

    selected_tables = source_tables + destination_tables

    invalid_tables = [
        table for table in selected_tables
        if not isinstance(table, str) or table not in valid_tables
    ]

    if invalid_tables:
        raise ValueError(
            f"Unknown tables returned: {invalid_tables}"
        )

    return {
        "source_tables": list(dict.fromkeys(source_tables)),
        "destination_tables": list(dict.fromkeys(destination_tables))
    }


def run_schema_linking(question, schema, graph, llm_function):
    """
    Run schema linking and graph expansion.

    Separates tables selected directly by the LLM
    from tables added through shortest paths.
    """

    from schema_linking.shortest_path import (
        get_shortest_path_subgraph
    )

    # 1. Build prompt
    prompt = build_schema_linking_prompt(question, schema)

    # 2. Call the LLM
    llm_response = llm_function(prompt)

    # 3. Validate response
    linking_result = validate_linking_result(
        llm_response,
        schema
    )

    source_tables = linking_result["source_tables"]
    destination_tables = linking_result["destination_tables"]

    if not source_tables and not destination_tables:
        raise ValueError("The LLM did not select any tables.")

    # Tables selected directly by the LLM
    llm_selected_tables = sorted(
        set(source_tables + destination_tables)
    )

    # 4. Build graph-expanded result
    if not destination_tables:

        reduced_graph = graph.subgraph(
            llm_selected_tables
        ).copy()

        paths = []

    else:

        reduced_graph, paths = get_shortest_path_subgraph(
            graph,
            source_tables,
            destination_tables
        )

        reduced_graph.add_nodes_from(llm_selected_tables)

    # Tables after shortest-path expansion
    graph_expanded_tables = sorted(reduced_graph.nodes)

    # Identify intermediate tables added by the graph
    intermediate_tables = sorted(
        set(graph_expanded_tables) - set(llm_selected_tables)
    )

    return {
        "prompt": prompt,
        "linking_result": linking_result,
        "llm_selected_tables": llm_selected_tables,
        "intermediate_tables": intermediate_tables,
        "graph_expanded_tables": graph_expanded_tables,

        # Backward compatibility
        "selected_tables": graph_expanded_tables,

        "paths": paths,
        "reduced_graph": reduced_graph
    }
