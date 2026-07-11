"""SQL query execution service."""
from typing import List, Dict, Any, Optional
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError, OperationalError, DatabaseError
import structlog
import asyncio
import time

from app.database.connection import get_connection
from app.config import settings

logger = structlog.get_logger()


class QueryExecutionError(Exception):
    """Custom exception for query execution errors."""
    pass


async def execute_query(
    sql: str,
    params: Optional[Dict[str, Any]] = None,
    timeout: Optional[int] = None
) -> List[Dict[str, Any]]:
    """
    Execute read-only SQL query with timeout and error handling.

    Args:
        sql: SQL query string
        params: Optional query parameters
        timeout: Query timeout in seconds (defaults to settings.query_timeout)

    Returns:
        List of dictionaries representing query results

    Raises:
        QueryExecutionError: If query execution fails
    """
    if timeout is None:
        timeout = settings.query_timeout

    # Validate query is read-only (basic check)
    sql_upper = sql.strip().upper()
    if not sql_upper.startswith(('SELECT', 'WITH', 'EXPLAIN')):
        raise QueryExecutionError("Only SELECT, WITH, and EXPLAIN queries are allowed")

    logger.info(
        "Executing query",
        sql=sql[:200],  # Log first 200 chars
        has_params=params is not None,
        timeout=timeout
    )

    start_time = time.time()

    try:
        conn = await get_connection()

        with conn:
            # Set query timeout
            conn.execute(text(f"SET SESSION max_statement_time = {timeout}"))

            # Execute query
            if params:
                result = conn.execute(text(sql), params)
            else:
                result = conn.execute(text(sql))

            # Fetch results
            rows = result.fetchall()

            # Convert to list of dictionaries
            columns = result.keys()
            results = [dict(zip(columns, row)) for row in rows]

            execution_time = time.time() - start_time

            logger.info(
                "Query executed successfully",
                row_count=len(results),
                execution_time_ms=round(execution_time * 1000, 2)
            )

            # Apply row limit
            if len(results) > settings.max_result_rows:
                logger.warning(
                    "Query result exceeded max rows, truncating",
                    total_rows=len(results),
                    max_rows=settings.max_result_rows
                )
                results = results[:settings.max_result_rows]

            return results

    except OperationalError as e:
        execution_time = time.time() - start_time
        logger.error(
            "Query execution timeout or operational error",
            error=str(e),
            execution_time_ms=round(execution_time * 1000, 2)
        )
        raise QueryExecutionError(f"Query execution failed: {str(e)}")

    except DatabaseError as e:
        execution_time = time.time() - start_time
        logger.error(
            "Database error during query execution",
            error=str(e),
            execution_time_ms=round(execution_time * 1000, 2)
        )
        raise QueryExecutionError(f"Database error: {str(e)}")

    except SQLAlchemyError as e:
        execution_time = time.time() - start_time
        logger.error(
            "SQLAlchemy error during query execution",
            error=str(e),
            execution_time_ms=round(execution_time * 1000, 2)
        )
        raise QueryExecutionError(f"Query execution error: {str(e)}")

    except Exception as e:
        execution_time = time.time() - start_time
        logger.error(
            "Unexpected error during query execution",
            error=str(e),
            execution_time_ms=round(execution_time * 1000, 2)
        )
        raise QueryExecutionError(f"Unexpected error: {str(e)}")


async def execute_query_with_retry(
    sql: str,
    params: Optional[Dict[str, Any]] = None,
    max_retries: int = 3
) -> List[Dict[str, Any]]:
    """
    Execute query with automatic retry on transient failures.

    Args:
        sql: SQL query string
        params: Optional query parameters
        max_retries: Maximum number of retry attempts

    Returns:
        List of dictionaries representing query results
    """
    retry_delay = 1

    for attempt in range(max_retries):
        try:
            return await execute_query(sql, params)
        except QueryExecutionError as e:
            if attempt < max_retries - 1:
                # Check if error is retryable
                error_msg = str(e).lower()
                if any(keyword in error_msg for keyword in ['timeout', 'connection', 'lock']):
                    logger.warning(
                        "Query failed with retryable error, retrying",
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        error=str(e)
                    )
                    await asyncio.sleep(retry_delay)
                    retry_delay *= 2
                    continue
            raise


async def test_connection() -> bool:
    """Test database connection."""
    try:
        results = await execute_query("SELECT 1 as test")
        return len(results) > 0 and results[0].get('test') == 1
    except Exception as e:
        logger.error("Connection test failed", error=str(e))
        return False
