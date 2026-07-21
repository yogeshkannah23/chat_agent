"""API route definitions."""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sse_starlette.sse import EventSourceResponse
from typing import AsyncGenerator
import json
import structlog
from datetime import datetime

from app.api.dependencies import get_current_user, get_current_admin, get_optional_user
from app.auth.erpnext_auth import ERPNextUser, login_to_erpnext, AuthenticationError
from app.models.requests import (
    ChatRequest, QueryRequest, LoginRequest,
    TableDescriptionUpdateRequest, TableEnabledUpdateRequest, BulkTableEnabledRequest,
    TableRulesUpdateRequest, QueryExampleCreateRequest, QueryExampleUpdateRequest,
    QueryExampleEnabledRequest
)
from app.models.responses import (
    QueryResponse, HealthResponse, StreamEvent, LoginResponse,
    TableDescriptionItem, TableDescriptionHistoryItem, GenerateDescriptionResponse,
    TableDescriptionListResponse, BulkTableEnabledResponse, TableRulesHistoryItem,
    QueryExampleItem
)
from app.services import table_rule_service
from app.services import query_example_service
from typing import Optional
from app.agent.graph import run_agent, stream_agent
from app.database.connection import check_db_health
from app.cache.redis_cache import check_redis_health
from app.services.result_processor import process_results
from app.services import table_description_service
from app.tools.schema_explorer import list_tables_impl

logger = structlog.get_logger()

router = APIRouter()


@router.post("/api/v1/auth/login", response_model=LoginResponse)
async def login(request: LoginRequest):
    """
    Log in against ERPNext on the frontend's behalf and return the session ID
    to use as the Authorization header on every subsequent request.

    Args:
        request: Username and password

    Returns:
        sid, username, and full_name
    """
    try:
        result = await login_to_erpnext(request.username, request.password)
        return LoginResponse(**result)

    except AuthenticationError as e:
        logger.warning("Login failed", username=request.username, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e)
        )


@router.get("/api/v1/table-descriptions", response_model=TableDescriptionListResponse)
async def get_table_descriptions(
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    enabled: Optional[bool] = Query(None, description="Filter to only included (true) or excluded (false) tables"),
    search: Optional[str] = Query(None, description="Filter to table names containing this text"),
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    List every table paired with its current description (null if unset),
    paginated (100 per page max). Tables with 0 rows default to excluded
    from vector search unless explicitly re-enabled.

    Args:
        offset: Number of tables to skip
        limit: Page size, capped at 100
        enabled: Optional include/exclude filter
        search: Optional table-name substring filter
        user: Authenticated admin user

    Returns:
        A page of table/description pairs plus the total table count
    """
    try:
        all_tables = await list_tables_impl()
        return await table_description_service.list_descriptions(
            all_tables, offset, limit, enabled_filter=enabled, search=search
        )

    except Exception as e:
        logger.error("List table descriptions error", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/api/v1/table-descriptions/{table_name}/history", response_model=list[TableDescriptionHistoryItem])
async def get_table_description_history(
    table_name: str,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Get every past version of a table's description, newest first.

    Args:
        table_name: Name of the table
        user: Authenticated admin user

    Returns:
        List of description versions
    """
    try:
        return table_description_service.get_history(table_name)

    except Exception as e:
        logger.error("Table description history error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/api/v1/table-descriptions/{table_name}/rules/history", response_model=list[TableRulesHistoryItem])
async def get_table_rules_history(
    table_name: str,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Get every past version of a table's rules, newest first.

    Args:
        table_name: Name of the table
        user: Authenticated admin user

    Returns:
        List of rules versions
    """
    try:
        return table_rule_service.get_history(table_name)

    except Exception as e:
        logger.error("Table rules history error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.put("/api/v1/table-descriptions/{table_name}/rules")
async def update_table_rules(
    table_name: str,
    request: TableRulesUpdateRequest,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Set or update the rules the planner applies for a table (e.g. "always
    filter by docstatus = 1"). Records a new version — never touches the
    table's description or vector-search state.

    Args:
        table_name: Name of the table
        request: New rules text
        user: Authenticated admin user

    Returns:
        The newly saved rules
    """
    try:
        all_tables = await list_tables_impl()
        if table_name not in all_tables:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Table '{table_name}' does not exist"
            )

        return table_rule_service.set_rules(table_name, request.rules, user.username)

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Update table rules error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/api/v1/table-descriptions/{table_name}/examples", response_model=list[QueryExampleItem])
async def get_query_examples(
    table_name: str,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    List a table's sample question/SQL few-shot examples, newest first.

    Args:
        table_name: Name of the table
        user: Authenticated admin user

    Returns:
        List of examples
    """
    try:
        return query_example_service.list_examples(table_name)

    except Exception as e:
        logger.error("List query examples error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/api/v1/table-descriptions/{table_name}/examples", response_model=QueryExampleItem)
async def create_query_example(
    table_name: str,
    request: QueryExampleCreateRequest,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Add a sample question/SQL example for a table — embedded and indexed so
    it can be retrieved as a few-shot example for similar future questions.

    Args:
        table_name: Name of the table
        request: The sample question and its correct SQL
        user: Authenticated admin user

    Returns:
        The newly created example
    """
    try:
        all_tables = await list_tables_impl()
        if table_name not in all_tables:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Table '{table_name}' does not exist"
            )

        return await query_example_service.create_example(
            table_name, request.question, request.sql, user.username
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Create query example error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.put("/api/v1/table-descriptions/{table_name}/examples/{example_id}", response_model=QueryExampleItem)
async def update_query_example(
    table_name: str,
    example_id: int,
    request: QueryExampleUpdateRequest,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Edit an existing sample question/SQL example. Re-embeds and re-indexes
    it if currently enabled.

    Args:
        table_name: Name of the table (for routing/consistency, not re-validated against the example)
        example_id: Example id
        request: New question/SQL text
        user: Authenticated admin user

    Returns:
        The updated example
    """
    try:
        updated = await query_example_service.update_example(example_id, request.question, request.sql)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Example not found")
        return updated

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Update query example error", example_id=example_id, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.put("/api/v1/table-descriptions/{table_name}/examples/{example_id}/enabled", response_model=QueryExampleItem)
async def update_query_example_enabled(
    table_name: str,
    example_id: int,
    request: QueryExampleEnabledRequest,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Include/exclude a sample example from few-shot retrieval. Disabling
    removes its point from Qdrant but leaves the example itself in SQLite.

    Args:
        table_name: Name of the table (for routing/consistency)
        example_id: Example id
        request: Desired enabled state
        user: Authenticated admin user

    Returns:
        The updated example
    """
    try:
        updated = await query_example_service.set_enabled(example_id, request.enabled)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Example not found")
        return updated

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Update query example enabled error", example_id=example_id, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.delete("/api/v1/table-descriptions/{table_name}/examples/{example_id}")
async def delete_query_example(
    table_name: str,
    example_id: int,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Delete a sample question/SQL example.

    Args:
        table_name: Name of the table (for routing/consistency)
        example_id: Example id
        user: Authenticated admin user

    Returns:
        Whether it was deleted
    """
    try:
        deleted = await query_example_service.delete_example(example_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Example not found")
        return {"deleted": True}

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Delete query example error", example_id=example_id, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.put("/api/v1/table-descriptions/{table_name}", response_model=TableDescriptionItem)
async def update_table_description(
    table_name: str,
    request: TableDescriptionUpdateRequest,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Set or update a table's description. Records a new version in the
    metadata store and re-embeds the description into the Qdrant vector
    index used by table selection.

    Args:
        table_name: Name of the table
        request: New description text
        user: Authenticated admin user

    Returns:
        The newly saved description
    """
    try:
        all_tables = await list_tables_impl()
        if table_name not in all_tables:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Table '{table_name}' does not exist"
            )

        return await table_description_service.set_description(
            table_name, request.description, user.username
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Update table description error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.put("/api/v1/table-descriptions/{table_name}/enabled")
async def update_table_enabled(
    table_name: str,
    request: TableEnabledUpdateRequest,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Include/exclude a table from vector search. Disabling removes its point
    from Qdrant but leaves its description history in SQLite untouched;
    re-enabling re-embeds the current description back in.

    Args:
        table_name: Name of the table
        request: Desired enabled state
        user: Authenticated admin user

    Returns:
        The new enabled state
    """
    try:
        all_tables = await list_tables_impl()
        if table_name not in all_tables:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Table '{table_name}' does not exist"
            )

        await table_description_service.set_enabled(table_name, request.enabled)
        return {"table_name": table_name, "enabled": request.enabled}

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Update table enabled error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/api/v1/table-descriptions/bulk-enabled", response_model=BulkTableEnabledResponse)
async def bulk_update_table_enabled(
    request: BulkTableEnabledRequest,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Include/exclude every table matching a filter/search from vector search
    at once ("Select all" / "Deselect all" in the UI) — applies across every
    matching table, not just the current page.

    Args:
        request: Target state plus the filter/search scope to apply it to
        user: Authenticated admin user

    Returns:
        How many tables were updated
    """
    try:
        all_tables = await list_tables_impl()
        matching_tables = await table_description_service.get_matching_tables(
            all_tables, enabled_filter=request.enabled_filter, search=request.search
        )

        updated_count = await table_description_service.set_enabled_bulk(matching_tables, request.enabled)

        return BulkTableEnabledResponse(updated_count=updated_count, enabled=request.enabled)

    except Exception as e:
        logger.error("Bulk update table enabled error", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/api/v1/table-descriptions/{table_name}/generate", response_model=GenerateDescriptionResponse)
async def generate_table_description(
    table_name: str,
    user: ERPNextUser = Depends(get_current_admin)
):
    """
    Auto-draft a description for a table from its columns and 5 most recent
    rows. Returned for review — does not save or re-embed anything.

    Args:
        table_name: Name of the table
        user: Authenticated admin user

    Returns:
        The generated description text
    """
    try:
        all_tables = await list_tables_impl()
        if table_name not in all_tables:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Table '{table_name}' does not exist"
            )

        description = await table_description_service.generate_description(table_name)
        return GenerateDescriptionResponse(table_name=table_name, description=description)

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Generate table description error", table=table_name, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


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

    # Per-node display metadata and which parts of that node's state delta
    # are worth surfacing live to the frontend (beyond the generic message).
    NODE_INFO = {
        "query_clarity": ("checking_clarity", "Checking question scope..."),
        "table_selector": ("selecting_tables", "Selecting relevant tables..."),
        "field_selector": ("selecting_fields", "Selecting relevant fields..."),
        "tool_executor": ("exploring", "Exploring database schema..."),
        "join_path": ("resolving_joins", "Finding table joins from past examples..."),
        "planner": ("planning", "Creating execution plan..."),
        "sql_generator": ("generating", "Generating SQL query..."),
        "sql_validator": ("validating", "Validating query safety..."),
        "cost_estimator": ("estimating", "Estimating query cost..."),
        "sql_executor": ("executing", "Executing query..."),
        "result_interpreter": ("interpreting", "Generating summary..."),
    }

    def build_detail(node_name: str, state_update: dict) -> dict:
        """Pull the fields worth showing live for a given node's state delta."""
        if node_name == "query_clarity":
            return {
                "needs_clarification": state_update.get("needs_clarification", False),
                "clarification_message": state_update.get("clarification_message"),
                "prompt": state_update.get("query_clarity_prompt"),
            }
        if node_name == "table_selector":
            return {
                "identified_tables": state_update.get("identified_tables", []),
                "prompt": state_update.get("table_selector_prompt"),
            }
        if node_name == "field_selector":
            return {
                "selected_fields": state_update.get("selected_fields", {}),
                "prompt": state_update.get("field_selector_prompt"),
            }
        if node_name == "tool_executor":
            return {"exploration_iterations": state_update.get("exploration_iterations")}
        if node_name == "join_path":
            return {
                "join_edges": state_update.get("join_edges", []),
                "join_path_error": state_update.get("join_path_error"),
                "prompt": state_update.get("join_explorer_prompt"),
            }
        if node_name == "planner":
            return {
                "plan": state_update.get("plan"),
                "prompt": state_update.get("planner_prompt"),
            }
        if node_name == "sql_generator":
            return {
                "sql_query": state_update.get("sql_query"),
                "attempt": state_update.get("sql_generation_attempts"),
                "prompt": state_update.get("sql_generator_prompt"),
            }
        if node_name == "sql_validator":
            return {
                "sql_validated": state_update.get("sql_validated"),
                "validation_error": state_update.get("validation_error"),
            }
        if node_name == "cost_estimator":
            return {
                "cost_validated": state_update.get("cost_validated"),
                "cost_info": state_update.get("cost_info"),
            }
        if node_name == "sql_executor":
            return {
                "row_count": len(state_update.get("query_results", []) or []),
                "execution_time_ms": state_update.get("execution_time_ms"),
            }
        if node_name == "result_interpreter":
            return {
                "summary": state_update.get("summary"),
                "prompt": state_update.get("summarizer_prompt"),
            }
        return {}

    async def event_generator() -> AsyncGenerator[str, None]:
        """Generate SSE events from agent stream."""
        # LangGraph's astream yields only each node's DELTA, not the full
        # accumulated state — accumulate it here so the final "complete"
        # event can carry the actual answer (summary, sql, results).
        accumulated_state: dict = {}

        try:
            yield {
                "event": "start",
                "data": json.dumps({
                    "message": "Starting query processing...",
                    "timestamp": datetime.utcnow().isoformat()
                })
            }

            async for event in stream_agent(request.question):
                for node_name, state_update in event.items():
                    if node_name == "__end__" or not isinstance(state_update, dict):
                        continue

                    accumulated_state.update(state_update)

                    event_type, message = NODE_INFO.get(node_name, ("progress", f"Processing {node_name}..."))

                    yield {
                        "event": event_type,
                        "data": json.dumps({
                            "message": message,
                            "node": node_name,
                            "detail": build_detail(node_name, state_update),
                            "timestamp": datetime.utcnow().isoformat()
                        }, default=str)
                    }

            # Final complete event carries the actual answer, built from the
            # accumulated state across every node that ran.
            yield {
                "event": "complete",
                "data": json.dumps({
                    "message": "Query processing complete",
                    "question": request.question,
                    "sql": accumulated_state.get("sql_query"),
                    "summary": accumulated_state.get("summary"),
                    "results": accumulated_state.get("query_results", []),
                    "row_count": len(accumulated_state.get("query_results", []) or []),
                    "execution_time_ms": accumulated_state.get("execution_time_ms"),
                    "cost_info": accumulated_state.get("cost_info"),
                    "error": accumulated_state.get("error"),
                    "timestamp": datetime.utcnow().isoformat()
                }, default=str)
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
