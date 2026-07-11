"""API route definitions."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sse_starlette.sse import EventSourceResponse
from typing import AsyncGenerator
import json
import structlog
from datetime import datetime

from app.api.dependencies import get_current_user, get_optional_user
from app.auth.erpnext_auth import ERPNextUser
from app.models.requests import ChatRequest, QueryRequest
from app.models.responses import QueryResponse, HealthResponse, StreamEvent
from app.agent.graph import run_agent, stream_agent
from app.database.connection import check_db_health
from app.cache.redis_cache import check_redis_health
from app.services.result_processor import process_results

logger = structlog.get_logger()

router = APIRouter()


@router.post("/api/v1/query", response_model=QueryResponse)
async def query(
    request: QueryRequest,
    user: ERPNextUser = Depends(get_current_user)
):
    """
    Execute query and return complete result (non-streaming).

    Args:
        request: Query request
        user: Authenticated user

    Returns:
        Complete query response
    """
    logger.info(
        "Query endpoint called",
        username=user.username,
        question=request.question
    )

    try:
        # Run agent
        final_state = await run_agent(request.question)

        # Check for errors
        if final_state.get("error"):
            return QueryResponse(
                success=False,
                question=request.question,
                error=final_state["error"],
                summary=final_state.get("summary", ""),
                timestamp=datetime.utcnow()
            )

        # Build response
        response = QueryResponse(
            success=True,
            question=request.question,
            sql=final_state.get("sql_query") if request.include_sql else None,
            summary=final_state.get("summary", ""),
            results=final_state.get("query_results", []),
            row_count=len(final_state.get("query_results", [])),
            execution_time_ms=final_state.get("execution_time_ms"),
            cost_info=final_state.get("cost_info") if request.include_cost_info else None,
            timestamp=datetime.utcnow()
        )

        logger.info(
            "Query completed successfully",
            username=user.username,
            row_count=response.row_count
        )

        return response

    except Exception as e:
        logger.error("Query endpoint error", username=user.username, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Query execution failed: {str(e)}"
        )


@router.post("/api/v1/chat")
async def chat_stream(
    request: ChatRequest,
    user: ERPNextUser = Depends(get_current_user)
):
    """
    Stream agent execution via Server-Sent Events.

    Args:
        request: Chat request
        user: Authenticated user

    Returns:
        SSE stream of agent progress
    """
    logger.info(
        "Chat stream endpoint called",
        username=user.username,
        question=request.question
    )

    async def event_generator() -> AsyncGenerator[str, None]:
        """Generate SSE events from agent stream."""
        try:
            # Send initial event
            yield {
                "event": "start",
                "data": json.dumps({
                    "message": "Starting query processing...",
                    "timestamp": datetime.utcnow().isoformat()
                })
            }

            # Stream agent execution
            async for event in stream_agent(request.question):
                # Parse event (node_name: state_update)
                for node_name, state_update in event.items():
                    event_type = "progress"

                    # Map node names to event types
                    if node_name == "planner":
                        event_type = "planning"
                        message = "Creating execution plan..."
                    elif node_name == "tool_executor":
                        event_type = "exploring"
                        message = "Exploring database schema..."
                    elif node_name == "sql_generator":
                        event_type = "generating"
                        message = "Generating SQL query..."
                    elif node_name == "sql_validator":
                        event_type = "validating"
                        message = "Validating query safety..."
                    elif node_name == "cost_estimator":
                        event_type = "estimating"
                        message = "Estimating query cost..."
                    elif node_name == "sql_executor":
                        event_type = "executing"
                        message = "Executing query..."
                    elif node_name == "result_interpreter":
                        event_type = "interpreting"
                        message = "Generating summary..."
                    else:
                        message = f"Processing {node_name}..."

                    yield {
                        "event": event_type,
                        "data": json.dumps({
                            "message": message,
                            "node": node_name,
                            "timestamp": datetime.utcnow().isoformat()
                        })
                    }

            # Send final complete event
            yield {
                "event": "complete",
                "data": json.dumps({
                    "message": "Query processing complete",
                    "timestamp": datetime.utcnow().isoformat()
                })
            }

        except Exception as e:
            logger.error("Stream error", username=user.username, error=str(e))
            yield {
                "event": "error",
                "data": json.dumps({
                    "error": str(e),
                    "timestamp": datetime.utcnow().isoformat()
                })
            }

    return EventSourceResponse(event_generator())


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """
    System health check.

    Returns:
        Health status of all components
    """
    db_healthy = await check_db_health()
    redis_healthy = await check_redis_health()

    overall_status = "healthy" if (db_healthy and redis_healthy) else "degraded"

    if not db_healthy:
        overall_status = "unhealthy"

    return HealthResponse(
        status=overall_status,
        database=db_healthy,
        redis=redis_healthy,
        timestamp=datetime.utcnow()
    )


@router.get("/api/v1/tables")
async def list_tables(
    user: ERPNextUser = Depends(get_current_user)
):
    """
    List all available tables (filtered by user permissions).

    Args:
        user: Authenticated user

    Returns:
        List of table names
    """
    from app.tools.schema_explorer import list_tables_impl
    from app.permissions.role_checker import filter_tables_by_permission

    try:
        # Get all tables
        all_tables = await list_tables_impl()

        # Filter by permissions
        allowed_tables = await filter_tables_by_permission(user, all_tables)

        return {
            "tables": allowed_tables,
            "total": len(allowed_tables)
        }

    except Exception as e:
        logger.error("List tables error", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/api/v1/table/{table_name}")
async def describe_table(
    table_name: str,
    user: ERPNextUser = Depends(get_current_user)
):
    """
    Get table schema details.

    Args:
        table_name: Name of the table
        user: Authenticated user

    Returns:
        Table schema information
    """
    from app.tools.schema_explorer import describe_table_impl
    from app.permissions.role_checker import check_table_permission

    try:
        # Check permission
        has_permission = await check_table_permission(user, table_name)
        if not has_permission:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You don't have permission to access {table_name}"
            )

        # Get schema
        columns = await describe_table_impl(table_name)

        return {
            "table": table_name,
            "columns": columns
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Describe table error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )
