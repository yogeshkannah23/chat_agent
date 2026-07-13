"""Agent node implementations for LangGraph workflow."""
from typing import Dict, Any
from openai import AsyncOpenAI
import structlog
import time

from app.config import settings
from app.agent.state import AgentState
from app.tools.schema_explorer import (
    list_tables_impl,
    describe_table_impl,
    search_columns_impl,
    get_relationships_impl,
    sample_rows_impl,
    get_columns_with_data_impl
)
from app.tools.join_path import find_join_path, JoinPathError
from app.prompts.planner import (
    TABLE_SELECTOR_SYSTEM_PROMPT,
    get_table_selector_prompt,
    PLANNER_SYSTEM_PROMPT,
    get_planner_prompt
)
from app.prompts.sql_generator import (
    SQL_GENERATOR_SYSTEM_PROMPT,
    get_sql_generator_prompt,
    SQL_EXAMPLES
)
from app.validators.sql_validator import validate_query, extract_tables_from_query
from app.validators.cost_estimator import estimate_query_cost, QueryCostError
from app.database.executor import execute_query
from app.services.ai_summarizer import generate_error_summary, generate_basic_summary
from app.services.data_masker import mask_rows
from app.services.table_description_service import search_similar_tables
from app.services import table_rule_service

logger = structlog.get_logger()

# Initialize OpenAI client
client = AsyncOpenAI(api_key=settings.openai_api_key)

# Minimum cosine similarity (Qdrant score) for a vector-search candidate to
# be considered relevant enough to show the LLM — below this it's noise.
TABLE_CANDIDATE_SCORE_THRESHOLD = 0.8


async def table_selector_node(state: AgentState) -> Dict[str, Any]:
    """
    Table selector node: Narrow the full table list down to candidate tables
    worth exploring. Runs BEFORE schema exploration — no columns are known
    yet, so this step only picks table names, it does not decide joins.

    Args:
        state: Current agent state

    Returns:
        Updated state with identified tables
    """
    logger.info("Table selector node executing", question=state["question"])

    try:
        # Fetch the real list of tables so selection is grounded in tables
        # that actually exist (including custom tables), instead of
        # guessing from memorized stock ERPNext schema.
        available_tables = await list_tables_impl()

        # Narrow candidates by description similarity — this scales past
        # name-only matching as the table count grows.
        candidates = await search_similar_tables(state["question"], limit=5)
        # candidates = [c for c in candidates if c.get("score", 0) > TABLE_CANDIDATE_SCORE_THRESHOLD]
        
        if not candidates:
            # Nothing cleared the similarity bar — stop here instead of
            # falling back to the full bare-name list, which would just have
            # the LLM guessing blind. No point exploring schema or planning
            # for tables we have no real signal on.
            logger.info("No vector-search candidates above threshold, stopping", question=state["question"])
            return {
                "identified_tables": [],
                "error": "No matching tables found for this question."
            }

        messages = [
            {"role": "system", "content": TABLE_SELECTOR_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": get_table_selector_prompt(
                    state["question"],
                    available_tables,
                    table_descriptions=candidates
                )
            }
        ]

        response = await client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=0.2,
            max_tokens=200
        )

        raw = response.choices[0].message.content.strip()

        # Parse the JSON array the model was instructed to return. Strip
        # markdown fences if the model wrapped it despite instructions.
        import json
        import re
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        try:
            selected = json.loads(raw)
        except json.JSONDecodeError:
            # Fallback: extract quoted table-like strings
            selected = re.findall(r'"(tab[^"]+)"', raw)

        # Keep only tables that actually exist in the database (avoids
        # passing hallucinated names downstream to schema exploration).
        name_by_normalized = {a.replace(' ', ''): a for a in available_tables}
        tables = [
            name_by_normalized[t.replace(' ', '')]
            for t in selected
            if isinstance(t, str) and t.replace(' ', '') in name_by_normalized
        ]

        logger.info("Tables selected", identified_tables=tables)

        return {
            "identified_tables": tables,
            "iterations": 1,
            "table_selector_prompt": messages
        }

    except Exception as e:
        logger.error("Table selector node failed", error=str(e))
        return {
            "error": f"Table selection failed: {str(e)}",
            "identified_tables": []
        }


async def join_path_node(state: AgentState) -> Dict[str, Any]:
    """
    Join path node: Find the exact join columns connecting the selected
    tables via ERPNext Link/Dynamic Link relationships (BFS across both
    forward and reverse edges).

    This gives the planner and SQL generator the real join path instead of
    having them guess or infer it from schema text — when a path is found,
    it's passed through as ground truth; when it isn't (tables genuinely
    unrelated, or connected only via an unresolvable Dynamic Link), we don't
    fail the whole request — the planner falls back to reasoning over the
    schema_context relationships as before.

    Args:
        state: Current agent state

    Returns:
        Updated state with join_edges (possibly empty)
    """
    identified_tables = state.get("identified_tables", [])
    logger.info("Join path node executing", tables=identified_tables)

    try:
        join_edges = await find_join_path(identified_tables)
        logger.info("Join path resolved", edges=len(join_edges))
        return {
            "join_edges": join_edges,
            "join_path_error": None
        }
    except JoinPathError as e:
        logger.warning("No join path found, falling back to planner reasoning", error=str(e))
        return {
            "join_edges": [],
            "join_path_error": str(e)
        }
    except Exception as e:
        logger.error("Join path node failed", error=str(e))
        return {
            "join_edges": [],
            "join_path_error": str(e)
        }


async def planner_node(state: AgentState) -> Dict[str, Any]:
    """
    Planner node: Create execution plan for answering the question.

    Runs AFTER schema exploration, so the real columns and relationships of
    the selected tables are already known — this is what lets the plan
    decide whether a JOIN is actually necessary instead of joining
    speculatively (e.g. a table that already has an `employee_name` column
    doesn't need to be joined to `tabEmployee`/`tabUser` just to fetch a name).

    Args:
        state: Current agent state

    Returns:
        Updated state with plan
    """
    logger.info("Planner node executing", question=state["question"])

    try:
        schema_context_str = "\n\n".join(state.get("schema_context", []))

        join_edges = state.get("join_edges", [])
        if join_edges:
            join_path_str = "\n".join(
                f"- `{e['from_table']}`.`{e['from_column']}` = `{e['to_table']}`.`{e['to_column']}`"
                for e in join_edges
            )
            schema_context_str += (
                "\n\nResolved join path (use these exact columns if a join is needed — "
                "do not invent different join columns):\n" + join_path_str
            )
        elif state.get("join_path_error"):
            schema_context_str += (
                f"\n\nNote: no direct join path could be resolved automatically "
                f"between the selected tables ({state['join_path_error']}). If the "
                f"question truly needs data from more than one of them, look for a "
                f"connecting column yourself in the schema above; otherwise answer "
                f"using a single table."
            )

        # Admin-authored rules for the selected tables (e.g. "always filter
        # by docstatus = 1") — apply these when deciding filters/joins.
        rules_map = table_rule_service.get_rules_map(state.get("identified_tables", []))
        if rules_map:
            rules_str = "\n".join(f"- `{table}`: {rules}" for table, rules in rules_map.items())
            schema_context_str += (
                "\n\nTable-specific rules (must apply these when relevant to the question):\n" + rules_str
            )

        messages = [
            {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
            {"role": "user", "content": get_planner_prompt(state["question"], schema_context_str)}
        ]

        response = await client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=0.3,
            max_tokens=500
        )

        plan = response.choices[0].message.content.strip()

        logger.info("Plan created", plan_length=len(plan))

        return {
            "plan": plan,
            "planner_prompt": messages
        }

    except Exception as e:
        logger.error("Planner node failed", error=str(e))
        return {
            "error": f"Planning failed: {str(e)}",
            "plan": ""
        }


async def tool_executor_node(state: AgentState) -> Dict[str, Any]:
    """
    Tool executor node: Execute schema exploration tools.

    Args:
        state: Current agent state

    Returns:
        Updated state with schema context
    """
    logger.info(
        "Tool executor node executing",
        iteration=state.get("exploration_iterations", 0)
    )

    schema_context = state.get("schema_context", [])

    try:
        # Get list of relevant tables
        if state.get("identified_tables"):
            tables_to_explore = state["identified_tables"]
        else:
            # Explore all tables (limit to top 20)
            all_tables = await list_tables_impl()
            tables_to_explore = all_tables[:20]

        # Explore each table
        for table in tables_to_explore[:5]:  # Limit to 5 tables per iteration
            try:
                # Get table schema, dropping columns that have no data at
                # all — they're just noise for planning/SQL generation.
                # Always keep the primary key regardless, since it's needed
                # for joins even if this specific table doesn't display it.
                columns = await describe_table_impl(table)
                columns_with_data = await get_columns_with_data_impl(table)
                columns = [
                    col for col in columns
                    if col["name"] in columns_with_data or col["key"] == "PRI"
                ]

                schema_info = f"\nTable: {table}\nColumns:\n"
                for col in columns:
                    schema_info += f"  - {col['name']} ({col['type']})"
                    if col['key'] == 'PRI':
                        schema_info += " PRIMARY KEY"
                    if col['comment']:
                        schema_info += f" -- {col['comment']}"
                    schema_info += "\n"

                schema_context.append(schema_info)

                # Get relationships
                relationships = await get_relationships_impl(table)
                if relationships:
                    rel_info = f"\nRelationships for {table}:\n"
                    for rel in relationships:
                        rel_info += f"  - {rel['column']} -> {rel['references_table']}.{rel['references_column']}\n"
                    schema_context.append(rel_info)

                # Get sample data (only for first iteration)
                if state.get("exploration_iterations", 0) == 0:
                    samples = await sample_rows_impl(table, limit=3)
                    if samples:
                        import json
                        # Same empty-column filter as the Columns: list above —
                        # no point showing the LLM a column that's never populated.
                        kept_columns = {col["name"] for col in columns}
                        trimmed_samples = [
                            {k: v for k, v in row.items() if k in kept_columns}
                            for row in samples
                        ]
                        masked_samples = mask_rows(trimmed_samples)
                        sample_info = f"\nSample data from {table}:\n{json.dumps(masked_samples, indent=2, default=str)}\n"
                        schema_context.append(sample_info)

            except Exception as e:
                logger.warning(f"Failed to explore table {table}", error=str(e))
                continue

        exploration_iterations = state.get("exploration_iterations", 0) + 1

        logger.info(
            "Schema exploration completed",
            iteration=exploration_iterations,
            context_items=len(schema_context)
        )

        return {
            "schema_context": schema_context,
            "exploration_iterations": exploration_iterations
        }

    except Exception as e:
        logger.error("Tool executor node failed", error=str(e))
        return {
            "error": f"Schema exploration failed: {str(e)}",
            "schema_context": schema_context
        }


async def sql_generator_node(state: AgentState) -> Dict[str, Any]:
    """
    SQL generator node: Generate SQL query from question and schema context.

    Args:
        state: Current agent state

    Returns:
        Updated state with generated SQL
    """
    attempt = state.get("sql_generation_attempts", 0) + 1
    logger.info("SQL generator node executing", attempt=attempt)

    try:
        # Prepare schema context
        schema_context_str = "\n\n".join(state.get("schema_context", []))

        # Add few-shot examples
        full_context = SQL_EXAMPLES + "\n\n" + schema_context_str

        # On a retry, feed the exact DB/validation error from the previous
        # attempt back to the model so it can self-correct (e.g. a column
        # referenced on the wrong table alias) instead of repeating the
        # same mistake.
        error_feedback = state.get("sql_error_feedback")
        previous_sql = state.get("sql_query")
        user_prompt = get_sql_generator_prompt(
            state["question"],
            state["plan"],
            full_context
        )
        if error_feedback and previous_sql:
            user_prompt += (
                f"\n\nYour previous attempt failed:\n{previous_sql}\n\n"
                f"Error: {error_feedback}\n\n"
                f"Fix this specific issue and generate a corrected SQL query. "
                f"Double-check every column reference actually exists on the "
                f"table/alias you're using it with — check the schema above."
            )

        # Call LLM to generate SQL
        messages = [
            {"role": "system", "content": SQL_GENERATOR_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ]

        response = await client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=0.1,  # Low temperature for more deterministic SQL
            max_tokens=1000
        )

        sql = response.choices[0].message.content.strip()

        # Remove markdown code blocks if present
        if sql.startswith("```"):
            sql = sql.split("```")[1]
            if sql.startswith("sql"):
                sql = sql[3:]
            sql = sql.strip()

        logger.info("SQL generated", sql_length=len(sql), attempt=attempt)

        return {
            "sql_query": sql,
            "sql_generation_attempts": attempt,
            "sql_generator_prompt": messages
        }

    except Exception as e:
        logger.error("SQL generator node failed", error=str(e))
        return {
            "error": f"SQL generation failed: {str(e)}",
            "sql_query": "",
            "sql_generation_attempts": attempt
        }


async def sql_validator_node(state: AgentState) -> Dict[str, Any]:
    """
    SQL validator node: Validate SQL syntax and safety.

    Args:
        state: Current agent state

    Returns:
        Updated state with validation status
    """
    logger.info("SQL validator node executing")

    sql = state.get("sql_query", "")

    if not sql:
        return {
            "sql_validated": False,
            "validation_error": "No SQL query generated"
        }

    try:
        # Validate SQL syntax and safety
        validate_query(sql)

        logger.info("SQL validation passed")

        return {
            "sql_validated": True,
            "validation_error": None,
            "sql_error_feedback": None,
            "error": None
        }

    except Exception as e:
        logger.warning("SQL validation failed", error=str(e))
        return {
            "sql_validated": False,
            "validation_error": str(e),
            "sql_error_feedback": str(e),
            "error": str(e)
        }


async def cost_estimator_node(state: AgentState) -> Dict[str, Any]:
    """
    Cost estimator node: Estimate query cost and validate.

    Args:
        state: Current agent state

    Returns:
        Updated state with cost information
    """
    logger.info("Cost estimator node executing")

    sql = state.get("sql_query", "")

    try:
        # Estimate cost (also validates the SQL actually runs, via EXPLAIN —
        # this is where a hallucinated/misplaced column reference surfaces)
        cost_info = await estimate_query_cost(sql)

        if cost_info["cost_score"] > settings.max_query_cost:
            raise QueryCostError(
                f"Query cost ({cost_info['cost_score']}) exceeds maximum allowed "
                f"({settings.max_query_cost}). Please refine your query or add "
                f"WHERE clauses to reduce the number of rows."
            )

        logger.info("Cost validation passed", cost_score=cost_info["cost_score"])

        return {
            "cost_info": cost_info,
            "cost_validated": True,
            "sql_error_feedback": None,
            "error": None
        }

    except Exception as e:
        logger.warning("Cost validation failed", error=str(e))
        return {
            "cost_validated": False,
            "sql_error_feedback": str(e),
            "error": str(e)
        }


async def sql_executor_node(state: AgentState) -> Dict[str, Any]:
    """
    SQL executor node: Execute validated SQL query.

    Args:
        state: Current agent state

    Returns:
        Updated state with query results
    """
    logger.info("SQL executor node executing")

    sql = state.get("sql_query", "")

    try:
        start_time = time.time()

        # Execute query
        results = await execute_query(sql)

        execution_time_ms = (time.time() - start_time) * 1000

        logger.info(
            "Query executed successfully",
            row_count=len(results),
            execution_time_ms=execution_time_ms
        )

        return {
            "query_results": results,
            "execution_time_ms": execution_time_ms
        }

    except Exception as e:
        logger.error("Query execution failed", error=str(e))
        return {
            "error": f"Query execution failed: {str(e)}",
            "query_results": []
        }


async def result_interpreter_node(state: AgentState) -> Dict[str, Any]:
    """
    Result interpreter node: format query results and attach a rule-based
    summary (row count / aggregation shape) — no LLM call, just the data.

    Args:
        state: Current agent state

    Returns:
        Updated state with summary and formatted results
    """
    logger.info("Result interpreter node executing")

    # Check for errors
    if state.get("error"):
        error_summary = await generate_error_summary(state["error"])
        return {
            "summary": error_summary,
            "formatted_results": {}
        }

    results = state.get("query_results", [])

    try:
        # No LLM call here — just return the data with a rule-based summary
        # (row count / aggregation shape), not an AI-generated one.
        summary = generate_basic_summary(state["question"], results)

        formatted_results = {
            "total_rows": len(results),
            "has_data": len(results) > 0
        }

        logger.info("Results interpreted", summary_length=len(summary))

        return {
            "summary": summary,
            "formatted_results": formatted_results
        }

    except Exception as e:
        logger.error("Result interpretation failed", error=str(e))
        return {
            "summary": f"Query completed with {len(results)} results.",
            "formatted_results": {"total_rows": len(results)}
        }
