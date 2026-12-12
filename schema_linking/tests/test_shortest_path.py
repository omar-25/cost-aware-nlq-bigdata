
from pathlib import Path

from schema_linking.schema_extractor import extract_schema
from schema_linking.graph_builder import build_schema_graph
from schema_linking.shortest_path import get_shortest_path_subgraph


# Load European Football database
db_path = Path(
    r"D:\MSA\4th Year\First Term\big data\project\minidev_0703\minidev\MINIDEV\dev_databases\european_football_2\european_football_2.sqlite"
)

# Step 1: Extract schema
schema = extract_schema(str(db_path))

# Step 2: Build graph
graph = build_schema_graph(schema)

# Step 3: Select example source and destination tables
source_tables = ["Player"]
destination_tables = ["League"]

# Step 4: Get shortest paths
reduced_graph, paths = get_shortest_path_subgraph(
    graph,
    source_tables,
    destination_tables
)

# Step 5: Display results
print("Original Graph Nodes:", graph.number_of_nodes())
print("Reduced Graph Nodes:", reduced_graph.number_of_nodes())

print("\nShortest Paths:")

for path in paths:
    print(" -> ".join(path))

print("\nSelected Tables:")
print(sorted(reduced_graph.nodes))

print("\nReduced Graph Edges:")

for source, target in reduced_graph.edges():
    print(f"{source} -- {target}")
