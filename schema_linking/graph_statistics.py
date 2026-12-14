
import csv
import statistics
from pathlib import Path


INPUT_PATH = Path("results/graph_analysis.csv")
OUTPUT_PATH = Path("results/graph_statistics.txt")


with INPUT_PATH.open("r", encoding="utf-8") as file:
    rows = list(csv.DictReader(file))


if not rows:
    raise ValueError("Graph analysis CSV is empty.")


numeric_columns = [
    "nodes",
    "edges",
    "connected_components",
    "average_shortest_path",
    "diameter",
    "density"
]


print("========== GRAPH STATISTICS ==========")
print("Databases analyzed:", len(rows))

for column in numeric_columns:

    values = [float(row[column]) for row in rows]

    print(f"\n{column}:")
    print("  Total:", round(sum(values), 3))
    print("  Mean:", round(statistics.mean(values), 3))
    print("  Minimum:", round(min(values), 3))
    print("  Maximum:", round(max(values), 3))


most_connected = max(rows, key=lambda row: int(row["edges"]))
most_disconnected = max(
    rows,
    key=lambda row: int(row["connected_components"])
)

print("\n========== KEY FINDINGS ==========")
print(
    "Most edges:",
    most_connected["database"],
    most_connected["edges"]
)
print(
    "Most connected components:",
    most_disconnected["database"],
    most_disconnected["connected_components"]
)

summary = [
    "GRAPH ANALYSIS STATISTICS",
    f"Databases analyzed: {len(rows)}",
    ""
]

for column in numeric_columns:
    values = [float(row[column]) for row in rows]
    summary.extend([
        column,
        f"Total: {sum(values):.3f}",
        f"Mean: {statistics.mean(values):.3f}",
        f"Minimum: {min(values):.3f}",
        f"Maximum: {max(values):.3f}",
        ""
    ])

summary.extend([
    "KEY FINDINGS",
    f"Most edges: {most_connected['database']} ({most_connected['edges']})",
    f"Most connected components: {most_disconnected['database']} ({most_disconnected['connected_components']})"
])

OUTPUT_PATH.write_text("\n".join(summary), encoding="utf-8")

print("\nStatistics saved to:", OUTPUT_PATH)
