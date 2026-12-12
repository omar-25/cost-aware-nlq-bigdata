
import networkx as nx


def get_shortest_path_subgraph(graph, source_tables, destination_tables):
    """
    Keep the union of all shortest paths between
    selected source and destination tables.
    """

    reduced_graph = nx.Graph()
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

                    # Add only nodes and edges belonging to this path
                    reduced_graph.add_nodes_from(path)

                    for i in range(len(path) - 1):
                        edge_data = graph.get_edge_data(
                            path[i],
                            path[i + 1]
                        )

                        reduced_graph.add_edge(
                            path[i],
                            path[i + 1],
                            **edge_data
                        )

            except nx.NetworkXNoPath:
                continue

    return reduced_graph, paths
