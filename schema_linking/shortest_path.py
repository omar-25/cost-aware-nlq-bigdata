
import networkx as nx


def get_shortest_path_subgraph(graph, source_tables, destination_tables):
    """
    Keep the union of all shortest paths between
    selected source and destination tables.
    """

    selected_nodes = set()
    paths = []

    for source in source_tables:
        for destination in destination_tables:

            if source not in graph or destination not in graph:
                continue

            try:
                shortest_paths = nx.all_shortest_paths(
                    graph,
                    source=source,
                    target=destination
                )

                for path in shortest_paths:
                    paths.append(path)
                    selected_nodes.update(path)

            except nx.NetworkXNoPath:
                continue

    reduced_graph = graph.subgraph(selected_nodes).copy()

    return reduced_graph, paths
