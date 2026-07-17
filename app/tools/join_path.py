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


async def _find_shared_target_edge(table_a: str, table_b: str) -> Dict[str, str] | None:
    """
    Look for an indirect join between two tables that each have a Link
    field pointing at the same third doctype (e.g. `tabItem.custom_employee_
    email_id_` and `tabEmployee.user_id` both link to `tabUser`) — a
    relationship shape the direct A->B BFS in find_join_path never
    considers, since neither table links to the other directly, only to a
    shared target. When such a pair of fields exists, the two columns can
    be equated directly without actually joining through the shared target
    table.

    Args:
        table_a: First table name (e.g. "tabItem")
        table_b: Second table name (e.g. "tabEmployee")

    Returns:
        A join edge dict if a shared-target link exists, else None. When
        more than one such pair exists, the first found is returned — this
        is inherently ambiguous without business context, so callers that
        need a specific one should express that via table rules instead.
    """
    rels_a = await get_relationships_impl(table_a)
    rels_b = await get_relationships_impl(table_b)

    targets_b: Dict[str, list] = {}
    for rel in rels_b:
        target = rel["references_table"]
        if target.startswith("("):
            continue  # unresolved Dynamic Link placeholder
        targets_b.setdefault(target, []).append(rel)

    for rel_a in rels_a:
        target = rel_a["references_table"]
        if target.startswith("(") or target == table_b:
            continue  # dynamic/unresolved, or a direct edge (handled by BFS)
        for rel_b in targets_b.get(target, []):
            return {
                "from_table": table_a,
                "to_table": table_b,
                "from_column": rel_a["column"],
                "to_column": rel_b["column"],
            }

    return None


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

    # Some required tables aren't connected via any direct A->B Link edge,
    # but each links to the same third doctype (e.g. `tabItem.custom_
    # employee_email_id_` and `tabEmployee.user_id` both link to `tabUser`)
    # — a relationship shape the BFS above can't see, since neither table
    # links to the other directly. Before giving up, try resolving each
    # still-unreached required table this way against any table already
    # reachable.
    fallback_edges = []
    if remaining:
        resolved = required - remaining
        for table in list(remaining):
            for other in resolved:
                edge = await _find_shared_target_edge(table, other)
                if edge:
                    logger.info(
                        "Join path resolved via shared-target fallback",
                        table=table, via=other
                    )
                    fallback_edges.append(edge)
                    remaining.discard(table)
                    break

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

    join_edges.extend(fallback_edges)

    logger.info("Join path found", edges=len(join_edges), tables=required_tables)
    return join_edges
