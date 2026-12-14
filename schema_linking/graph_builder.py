
import networkx as nx


def build_schema_graph(schema):
    graph = nx.Graph()

    # Add database tables as nodes
    for table_name in schema:
        graph.add_node(table_name)

    # Create case-insensitive table name mapping
    table_lookup = {
        table_name.lower(): table_name
        for table_name in schema
    }

    # Add foreign key relationships as edges
    for table_name, details in schema.items():
        for fk in details["foreign_keys"]:
            referenced_table = fk["referenced_table"]

            # Match referenced table with actual schema name
            actual_table = table_lookup.get(
                referenced_table.lower()
            )

            if actual_table is None:
                print(
                    f"Warning: Referenced table "
                    f"'{referenced_table}' not found in schema."
                )
                continue

            graph.add_edge(
                table_name,
                actual_table,
                from_column=fk["from_column"],
                to_column=fk["to_column"]
            )

    return graph
