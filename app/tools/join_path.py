"""Join-path discovery across ERPNext Link-field relationships.

Adapted from the BFS algorithm in the ss_custom_erpnext chat_agent API
(find_join_path), but instead of requiring a precomputed graph passed in,
edges are fetched on-demand per table via get_relationships_impl (forward
links) and get_reverse_relationships_impl (reverse links) — this app has
direct DB access, so there's no need to build the full ~1300-table graph
upfront or hop through an HTTP call to ERPNext for pathfinding.
"""
from collections import deque
from typing import Dict, List
import structlog

from app.tools.schema_explorer import get_relationships_impl, get_reverse_relationships_impl

logger = structlog.get_logger()


class JoinPathError(Exception):
    """Raised when no join path connects the required tables."""
    pass


async def find_join_path(required_tables: List[str]) -> List[Dict[str, str]]:
    """
    Find an ordered list of join edges connecting all required_tables.

    BFS outward from the first required table, tracking a parent pointer for
    EVERY visited node (not just required ones) so the full edge chain can be
    reconstructed once a required table is reached — including edges through
    intermediate tables that aren't themselves required. (A naive version that
    only records an edge when the newly-discovered node is itself required
    silently drops those intermediate hops, producing a disconnected/broken
    join chain whenever the shortest path passes through a non-required table,
    e.g. Employee -> Company <- GL Entry, where Company isn't required.)

    Args:
        required_tables: Table names (e.g. ["tabEmployee", "tabThree Month General Evaluation"]),
            typically the tables chosen by table_selector_node.

    Returns:
        Ordered list of join edges: [{from_table, to_table, from_column, to_column}, ...]
        Empty list if 0 or 1 tables are required (nothing to join).

    Raises:
        JoinPathError: If some required tables aren't reachable from the others
            via any Link/Dynamic Link relationship.
    """
    if len(required_tables) <= 1:
        return []

    required = set(required_tables)
    start = required_tables[0]
    visited = {start}
    # parent[node] = (previous_node, from_table, to_table, from_column, to_column)
    parent: Dict[str, tuple] = {}

    queue = deque([start])
    remaining = required - visited

    while queue and remaining:
        current = queue.popleft()

        # Forward edges: Link fields on `current` pointing to other tables
        forward = await get_relationships_impl(current)
        for rel in forward:
            neighbor = rel["references_table"]
            if neighbor.startswith("("):
                continue  # unresolved Dynamic Link placeholder
            if neighbor not in visited:
                visited.add(neighbor)
                parent[neighbor] = (current, current, neighbor, rel["column"], rel["references_column"])
                queue.append(neighbor)
                remaining.discard(neighbor)

        # Reverse edges: other tables' Link fields pointing at `current`
        reverse = await get_reverse_relationships_impl(current)
        for rel in reverse:
            neighbor = rel["from_table"]
            if neighbor not in visited:
                visited.add(neighbor)
                parent[neighbor] = (current, neighbor, current, rel["column"], rel["references_column"])
                queue.append(neighbor)
                remaining.discard(neighbor)

    if remaining:
        logger.warning("No join path found", unreachable=list(remaining), required_tables=required_tables)
        raise JoinPathError(f"No join path found connecting: {remaining}")

    # Reconstruct the full edge chain from `start` to each required table by
    # walking parent pointers backward, deduplicating shared prefixes.
    join_edges = []
    seen_edges = set()
    for table in required:
        if table == start:
            continue
        node = table
        chain = []
        while node in parent:
            prev_node, from_table, to_table, from_column, to_column = parent[node]
            edge_key = (from_table, to_table, from_column, to_column)
            chain.append((edge_key, {
                "from_table": from_table,
                "to_table": to_table,
                "from_column": from_column,
                "to_column": to_column
            }))
            node = prev_node
        for edge_key, edge in reversed(chain):
            if edge_key not in seen_edges:
                seen_edges.add(edge_key)
                join_edges.append(edge)

    logger.info("Join path found", edges=len(join_edges), tables=required_tables)
    return join_edges
