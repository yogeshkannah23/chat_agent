"""Agent state definitions for LangGraph."""
from typing import TypedDict, List, Dict, Any, Optional


class AgentState(TypedDict):
    """State for the ReAct agent workflow."""

    # User input
    question: str

    # Query clarity phase — checked before any table selection or schema
    # work, so a fully unbounded question can be turned back to the user
    # for clarification instead of running an expensive, unfocused query.
    needs_clarification: bool
    clarification_message: Optional[str]

    # Planning phase
    plan: str
    identified_tables: List[str]
    join_edges: List[Dict[str, str]]
    join_path_error: Optional[str]

    # The exact {role, content} messages sent to the LLM at each step that
    # calls it — surfaced to the UI so the actual prompt is inspectable,
    # not just the result.
    query_clarity_prompt: List[Dict[str, str]]
    table_selector_prompt: List[Dict[str, str]]
    field_selector_prompt: List[Dict[str, str]]
    join_explorer_prompt: List[Dict[str, str]]
    planner_prompt: List[Dict[str, str]]
    sql_generator_prompt: List[Dict[str, str]]
    summarizer_prompt: List[Dict[str, str]]

    # Columns judged relevant to the question, per table (table -> column
    # names) — narrows schema exploration below before it formats/queries
    # every column of a 100+-column doctype. Advisory only: tool_executor_
    # node always keeps primary keys and Link-relationship columns
    # regardless of this selection.
    selected_fields: Dict[str, List[str]]

    # Schema exploration phase
    schema_context: List[str]
    exploration_iterations: int
    explored_tables: List[str]

    # schema_context joined with the resolved join path and admin table
    # rules — built once by planner_node and reused by sql_generator_node
    # so both see identical structural guidance.
    resolved_schema_context: str

    # SQL generation phase
    sql_query: str
    sql_validated: bool
    validation_error: Optional[str]
    sql_generation_attempts: int
    sql_error_feedback: Optional[str]

    # Cost estimation phase
    cost_info: Optional[Dict[str, Any]]
    cost_validated: bool

    # Execution phase
    query_results: List[Dict[str, Any]]
    execution_time_ms: Optional[float]
    sql_execution_failed: bool

    # Result interpretation phase
    summary: str
    formatted_results: Dict[str, Any]

    # Error handling
    error: Optional[str]

    # Metadata
    iterations: int
    max_iterations: int
