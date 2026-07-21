"""LangGraph workflow definition."""
from langgraph.graph import StateGraph, END
from typing import Literal
import structlog

from app.agent.state import AgentState
from app.agent.nodes import (
    query_clarity_node,
    table_selector_node,
    field_selector_node,
    explore_join_by_ai_node,
    planner_node,
    tool_executor_node,
    sql_generator_node,
    sql_validator_node,
    cost_estimator_node,
    sql_executor_node,
    result_interpreter_node
)

logger = structlog.get_logger()

# Max total SQL generation attempts (1 initial + retries) before giving up
# and surfacing the last error instead of looping forever.
MAX_SQL_ATTEMPTS = 3


def check_query_clarity(state: AgentState) -> Literal["clear", "needs_clarification"]:
    """
    Decide whether the question had enough scope to proceed, or should stop
    immediately and surface a clarifying question instead.

    Args:
        state: Current agent state

    Returns:
        "clear" to proceed to table selection, "needs_clarification" to stop
    """
    if state.get("needs_clarification"):
        logger.info("Query clarity check stopped the flow early", clarification=state.get("clarification_message"))
        return "needs_clarification"
    return "clear"


def check_table_selection(state: AgentState) -> Literal["found", "no_tables"]:
    """
    Decide whether the table selector actually found candidate tables to
    explore, or should stop the flow immediately (e.g. vector search found
    nothing above the similarity threshold).

    Args:
        state: Current agent state

    Returns:
        "found" to proceed to schema exploration, "no_tables" to stop
    """
    if state.get("error"):
        logger.info("Table selector stopped the flow early", error=state["error"])
        return "no_tables"
    return "found"


def should_continue_exploring(state: AgentState) -> Literal["continue", "generate_sql"]:
    """
    Decide whether to continue schema exploration or proceed to SQL generation.

    Args:
        state: Current agent state

    Returns:
        "continue" to explore more, "generate_sql" to proceed
    """
    exploration_iterations = state.get("exploration_iterations", 0)
    schema_context = state.get("schema_context", [])
    max_iterations = state.get("max_iterations", 3)
    identified_tables = state.get("identified_tables", [])
    explored_tables = state.get("explored_tables", [])

    # Stop once every selected table has actually been explored — looping
    # again would just re-process the same fixed table list and duplicate
    # each "Table: X / Columns:" block in schema_context.
    if identified_tables and all(t in explored_tables for t in identified_tables):
        logger.info("All selected tables explored, proceeding to SQL generation")
        return "generate_sql"

    # Continue if we haven't explored enough and haven't hit max iterations
    if exploration_iterations < max_iterations and len(schema_context) < 10:
        logger.info("Continuing schema exploration", iteration=exploration_iterations)
        return "continue"
    else:
        logger.info("Proceeding to SQL generation", iterations=exploration_iterations)
        return "generate_sql"


def check_validation(state: AgentState) -> Literal["valid", "retry", "failed"]:
    """
    Check if SQL validation passed, and if not, whether a retry is worthwhile.

    Args:
        state: Current agent state

    Returns:
        "valid" if SQL is valid, "retry" to regenerate with error feedback,
        "failed" if retries are exhausted
    """
    if state.get("sql_validated", False):
        return "valid"

    logger.warning("SQL validation failed", error=state.get("validation_error"))
    if state.get("sql_generation_attempts", 0) < MAX_SQL_ATTEMPTS:
        return "retry"
    return "failed"


def check_cost_validation(state: AgentState) -> Literal["valid", "retry", "failed"]:
    """
    Check if cost validation passed, and if not, whether a retry is worthwhile.

    Args:
        state: Current agent state

    Returns:
        "valid" if cost is acceptable, "retry" to regenerate with error
        feedback, "failed" if retries are exhausted
    """
    if state.get("cost_validated", False):
        return "valid"

    logger.warning("Cost validation failed", error=state.get("sql_error_feedback"))
    if state.get("sql_generation_attempts", 0) < MAX_SQL_ATTEMPTS:
        return "retry"
    return "failed"


def check_execution(state: AgentState) -> Literal["success", "retry", "failed"]:
    """
    Check if SQL execution actually succeeded, and if not, whether a retry
    is worthwhile. With cost_estimator disabled, this is the first point a
    hallucinated/misplaced column or malformed identifier surfaces, so this
    retry path replaces the one that used to run through cost_estimator.

    Args:
        state: Current agent state

    Returns:
        "success" if execution succeeded, "retry" to regenerate with error
        feedback, "failed" if retries are exhausted
    """
    if not state.get("sql_execution_failed", False):
        return "success"

    logger.warning("SQL execution failed", error=state.get("sql_error_feedback"))
    if state.get("sql_generation_attempts", 0) < MAX_SQL_ATTEMPTS:
        return "retry"
    return "failed"


def create_agent_graph() -> StateGraph:
    """
    Create the LangGraph workflow for the ReAct agent.

    Returns:
        Compiled StateGraph
    """
    # Create graph
    workflow = StateGraph(AgentState)

    # Add nodes
    workflow.add_node("query_clarity", query_clarity_node)
    workflow.add_node("table_selector", table_selector_node)
    workflow.add_node("field_selector", field_selector_node)
    workflow.add_node("tool_executor", tool_executor_node)
    workflow.add_node("join_path", explore_join_by_ai_node)
    workflow.add_node("planner", planner_node)
    workflow.add_node("sql_generator", sql_generator_node)
    workflow.add_node("sql_validator", sql_validator_node)
    workflow.add_node("sql_executor", sql_executor_node)
    workflow.add_node("result_interpreter", result_interpreter_node)

    # Set entry point
    workflow.set_entry_point("query_clarity")

    # Add edges

    # Conditional edge: stop immediately if the question is too unbounded
    # (no filter, time range, category, or explicit limit) — surface a
    # clarifying question instead of running table selection/schema work
    # for a query that would return an unfocused dump of records.
    workflow.add_conditional_edges(
        "query_clarity",
        check_query_clarity,
        {
            "clear": "table_selector",
            "needs_clarification": "result_interpreter"
        }
    )

    # Conditional edge: stop immediately if the table selector found nothing
    # to work with (e.g. no vector-search candidates cleared the threshold),
    # instead of exploring schema/planning for tables we have no signal on.
    workflow.add_conditional_edges(
        "table_selector",
        check_table_selection,
        {
            "found": "field_selector",
            "no_tables": "result_interpreter"
        }
    )

    # Narrow each selected table's column list to what's relevant to the
    # question before schema exploration does the expensive per-column work
    # (categorical value lookups) and formats everything for the LLM steps —
    # core doctypes can have 100+ columns, most of them irrelevant to any
    # single question.
    workflow.add_edge("field_selector", "tool_executor")

    # Conditional edge for exploration loop
    workflow.add_conditional_edges(
        "tool_executor",
        should_continue_exploring,
        {
            "continue": "tool_executor",  # Loop back
            "generate_sql": "join_path"
        }
    )

    # Resolve the join columns (if any) between the selected tables from
    # golden query example precedent before planning, so the planner is
    # given ground truth instead of having to infer join columns itself.
    workflow.add_edge("join_path", "planner")

    # Planner now runs after schema exploration, using real columns/
    # relationships to decide whether a JOIN is actually necessary.
    workflow.add_edge("planner", "sql_generator")

    workflow.add_edge("sql_generator", "sql_validator")

    # Conditional edge for validation — on failure, retry SQL generation
    # with the error fed back (up to MAX_SQL_ATTEMPTS) before giving up.
    # Cost estimation is temporarily disabled — "valid" goes straight to
    # sql_executor instead of cost_estimator. To re-enable, point "valid"
    # back at "cost_estimator" and restore its conditional edges (see git
    # history for the exact block).
    workflow.add_conditional_edges(
        "sql_validator",
        check_validation,
        {
            "valid": "sql_executor",
            "retry": "sql_generator",
            "failed": "result_interpreter"
        }
    )

    # Conditional edge for execution — on failure (e.g. a hallucinated
    # column, or a malformed identifier like an unquoted multi-word table
    # name), retry SQL generation with the error fed back, same policy as
    # validation/cost above.
    workflow.add_conditional_edges(
        "sql_executor",
        check_execution,
        {
            "success": "result_interpreter",
            "retry": "sql_generator",
            "failed": "result_interpreter"
        }
    )

    workflow.add_edge("result_interpreter", END)

    # Compile graph
    app = workflow.compile()

    logger.info("Agent graph compiled successfully")

    return app


# Create global agent instance
agent_graph = create_agent_graph()


async def run_agent(question: str, max_iterations: int = 2) -> AgentState:
    """
    Run the agent workflow for a given question.

    Args:
        question: User question
        max_iterations: Maximum schema exploration iterations

    Returns:
        Final agent state
    """
    logger.info("Running agent", question=question)

    # Initialize state
    initial_state: AgentState = {
        "question": question,
        "needs_clarification": False,
        "clarification_message": None,
        "query_clarity_prompt": [],
        "plan": "",
        "identified_tables": [],
        "selected_fields": {},
        "field_selector_prompt": [],
        "join_edges": [],
        "join_path_error": None,
        "join_explorer_prompt": [],
        "schema_context": [],
        "exploration_iterations": 0,
        "explored_tables": [],
        "resolved_schema_context": "",
        "sql_query": "",
        "sql_validated": False,
        "validation_error": None,
        "sql_generation_attempts": 0,
        "sql_error_feedback": None,
        "cost_info": None,
        "cost_validated": False,
        "query_results": [],
        "execution_time_ms": None,
        "sql_execution_failed": False,
        "summary": "",
        "formatted_results": {},
        "error": None,
        "iterations": 0,
        "max_iterations": max_iterations
    }

    try:
        # Run graph. recursion_limit is raised above LangGraph's default of
        # 25 — this graph legitimately needs more steps than that: the
        # schema exploration loop (up to max_iterations) plus up to
        # MAX_SQL_ATTEMPTS full sql_generator -> sql_validator ->
        # cost_estimator retry cycles (9 steps at the default of 3) is
        # normal, bounded behavior, not a runaway loop.
        final_state = await agent_graph.ainvoke(initial_state, config={"recursion_limit": 50})

        logger.info("Agent completed successfully")
        return final_state

    except Exception as e:
        logger.error("Agent execution failed", error=str(e))
        return {
            **initial_state,
            "error": str(e),
            "summary": f"An error occurred: {str(e)}"
        }


async def stream_agent(question: str, max_iterations: int = 2):
    """
    Stream agent execution with progress updates.

    Args:
        question: User question
        max_iterations: Maximum schema exploration iterations

    Yields:
        State updates at each step
    """
    logger.info("Streaming agent", question=question)

    # Initialize state
    initial_state: AgentState = {
        "question": question,
        "needs_clarification": False,
        "clarification_message": None,
        "query_clarity_prompt": [],
        "plan": "",
        "identified_tables": [],
        "selected_fields": {},
        "field_selector_prompt": [],
        "join_edges": [],
        "join_path_error": None,
        "join_explorer_prompt": [],
        "schema_context": [],
        "exploration_iterations": 0,
        "explored_tables": [],
        "resolved_schema_context": "",
        "sql_query": "",
        "sql_validated": False,
        "validation_error": None,
        "sql_generation_attempts": 0,
        "sql_error_feedback": None,
        "cost_info": None,
        "cost_validated": False,
        "query_results": [],
        "execution_time_ms": None,
        "sql_execution_failed": False,
        "summary": "",
        "formatted_results": {},
        "error": None,
        "iterations": 0,
        "max_iterations": max_iterations
    }

    try:
        # Stream graph execution (see ainvoke call above for why
        # recursion_limit is raised above LangGraph's default of 25)
        async for event in agent_graph.astream(initial_state, config={"recursion_limit": 50}):
            yield event

        logger.info("Agent streaming completed")

    except Exception as e:
        logger.error("Agent streaming failed", error=str(e))
        yield {
            "error": {
                "error": str(e),
                "summary": f"An error occurred: {str(e)}"
            }
        }
