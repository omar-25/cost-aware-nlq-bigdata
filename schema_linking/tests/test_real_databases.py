
from pathlib import Path

from schema_linking.schema_extractor import extract_schema
from schema_linking.graph_builder import build_schema_graph

db_path = Path(
    r"D:\MSA\4th Year\First Term\big data\project\minidev_0703\minidev\MINIDEV\dev_databases\formula_1\formula_1.sqlite"
)

# Step 1: Extract database schema
schema = extract_schema(str(db_path))

# Step 2: Build graph
graph = build_schema_graph(schema)

# Step 3: Display graph statistics
print("Database: formula_1")
print("Number of Nodes:", graph.number_of_nodes())
print("Number of Edges:", graph.number_of_edges())

print("\nGraph Edges:")

for source, target, data in graph.edges(data=True):
    print(
        f"{source} -- {target} "
        f"({data['from_column']} -> {data['to_column']})"
    )

# Step 4: Connected components
components = list(__import__("networkx").connected_components(graph))

print("\nNumber of Connected Components:", len(components))

for i, component in enumerate(components, start=1):
    print(f"Component {i}: {sorted(component)}")
