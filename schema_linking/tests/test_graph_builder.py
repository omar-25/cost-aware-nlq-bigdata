
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from schema_linking.schema_extractor import extract_schema
from schema_linking.graph_builder import build_schema_graph

# Load our test database
db_path = PROJECT_ROOT / "data" / "test.db"

schema = extract_schema(db_path)

# Build graph
graph = build_schema_graph(schema)

# Display graph information
print("Nodes:", list(graph.nodes()))
print("Edges:", list(graph.edges(data=True)))
print("Number of nodes:", graph.number_of_nodes())
print("Number of edges:", graph.number_of_edges())
