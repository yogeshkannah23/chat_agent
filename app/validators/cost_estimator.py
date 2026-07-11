"""Query cost estimation using EXPLAIN."""
from typing import Dict, Any
import structlog

from app.database.executor import execute_query
from app.config import settings

logger = structlog.get_logger()


class QueryCostError(Exception):
    """Query cost estimation error."""
    pass


async def estimate_query_cost(sql: str) -> Dict[str, Any]:
    """
    Estimate query cost using EXPLAIN.

    Args:
        sql: SQL query to estimate

    Returns:
        Dictionary with cost information:
        - cost_score: Estimated cost score
        - rows_examined: Number of rows to examine
        - uses_index: Whether query uses indexes
        - table_scans: Number of full table scans
        - details: EXPLAIN output

    Raises:
        QueryCostError: If cost estimation fails
    """
    logger.info("Estimating query cost")

    try:
        # Execute EXPLAIN
        explain_sql = f"EXPLAIN {sql}"
        results = await execute_query(explain_sql)

        if not results:
            raise QueryCostError("EXPLAIN returned no results")

        # Parse EXPLAIN output
        total_rows = 0
        uses_index = False
        table_scans = 0
        details = []

        for row in results:
            rows = int(row.get("rows") or 0)
            total_rows += rows

            # Check if using index
            key = row.get("key")
            if key and key != "NULL":
                uses_index = True

            # Check for table scan (type = ALL)
            select_type = row.get("type", "")
            if select_type == "ALL":
                table_scans += 1

            details.append({
                "table": row.get("table"),
                "type": select_type,
                "possible_keys": row.get("possible_keys"),
                "key": key,
                "rows": rows,
                "Extra": row.get("Extra")
            })

        # Calculate cost score
        cost_score = total_rows

        # Penalize table scans
        if table_scans > 0:
            cost_score *= (1 + table_scans)

        # Bonus for using indexes
        if uses_index:
            cost_score = cost_score * 0.5

        result = {
            "cost_score": int(cost_score),
            "rows_examined": total_rows,
            "uses_index": uses_index,
            "table_scans": table_scans,
            "details": details
        }

        logger.info(
            "Query cost estimated",
            cost_score=result["cost_score"],
            rows_examined=total_rows,
            uses_index=uses_index,
            table_scans=table_scans
        )

        return result

    except Exception as e:
        logger.error("Failed to estimate query cost", error=str(e))
        raise QueryCostError(f"Cost estimation failed: {str(e)}")


async def validate_query_cost(sql: str) -> None:
    """
    Validate query cost is within acceptable limits.

    Args:
        sql: SQL query to validate

    Raises:
        QueryCostError: If cost exceeds threshold
    """
    cost_info = await estimate_query_cost(sql)
    cost_score = cost_info["cost_score"]

    if cost_score > settings.max_query_cost:
        logger.warning(
            "Query cost exceeds threshold",
            cost_score=cost_score,
            max_cost=settings.max_query_cost
        )
        raise QueryCostError(
            f"Query cost ({cost_score}) exceeds maximum allowed ({settings.max_query_cost}). "
            f"Please refine your query or add WHERE clauses to reduce the number of rows."
        )

    logger.info("Query cost validation passed", cost_score=cost_score)


async def analyze_query_performance(sql: str) -> Dict[str, Any]:
    """
    Analyze query performance and provide recommendations.

    Args:
        sql: SQL query to analyze

    Returns:
        Dictionary with performance analysis and recommendations
    """
    cost_info = await estimate_query_cost(sql)

    recommendations = []

    # Check for table scans
    if cost_info["table_scans"] > 0:
        recommendations.append(
            "Query performs full table scan(s). Consider adding indexes or WHERE clauses."
        )

    # Check if not using indexes
    if not cost_info["uses_index"]:
        recommendations.append(
            "Query is not using indexes. Consider adding appropriate indexes."
        )

    # Check for high row count
    if cost_info["rows_examined"] > 10000:
        recommendations.append(
            f"Query examines {cost_info['rows_examined']} rows. "
            "Consider adding filters to reduce data volume."
        )

    # Check for high cost
    if cost_info["cost_score"] > settings.max_query_cost * 0.7:
        recommendations.append(
            "Query cost is high. Consider optimizing the query or adding pagination."
        )

    return {
        **cost_info,
        "recommendations": recommendations,
        "is_optimal": len(recommendations) == 0
    }
