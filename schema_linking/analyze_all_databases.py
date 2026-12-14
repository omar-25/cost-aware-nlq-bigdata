
from pathlib import Path
import csv
import networkx as nx

from schema_linking.schema_extractor import extract_schema
from schema_linking.graph_builder import build_schema_graph


DATABASES_PATH = Path(
    r"D:\MSA\4th Year\First Term\big data\project\minidev_0703\minidev\MINIDEV\dev_databases"
)

OUTPUT_PATH = Path("results/graph_analysis.csv")
OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

results = []

for db_folder in sorted(DATABASES_PATH.iterdir()):

    if not db_folder.is_dir():
        continue

    db_files = list(db_folder.glob("*.sqlite"))

    if not db_files:
        continue

    db_path = db_files[0]

    schema = extract_schema(str(db_path))
    graph = build_schema_graph(schema)

    components = list(nx.connected_components(graph))

    largest_component = max(components, key=len)
    largest_subgraph = graph.subgraph(largest_component)

    if len(largest_component) > 1:
        avg_path = nx.average_shortest_path_length(largest_subgraph)
        diameter = nx.diameter(largest_subgraph)
    else:
        avg_path = 0
        diameter = 0

    row = {
        "database": db_folder.name,
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "connected_components": len(components),
        "largest_component": len(largest_component),
        "average_shortest_path": round(avg_path, 3),
        "diameter": diameter,
        "density": round(nx.density(graph), 3)
    }

    results.append(row)

    print(
        f"{db_folder.name}: "
        f"Nodes={row['nodes']}, "
        f"Edges={row['edges']}, "
        f"Components={row['connected_components']}"
    )


fieldnames = list(results[0].keys())

with OUTPUT_PATH.open("w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(file, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(results)

print("\nAnalysis completed!")
print(f"Results saved to: {OUTPUT_PATH}")
print(f"Databases analyzed: {len(results)}")
