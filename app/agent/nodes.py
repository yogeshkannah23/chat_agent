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
    get_columns_with_data_impl,
    get_categorical_column_values_impl
)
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
from app.prompts.join_explorer import JOIN_EXPLORER_SYSTEM_PROMPT, get_join_explorer_prompt
from app.prompts.field_selector import FIELD_SELECTOR_SYSTEM_PROMPT, get_field_selector_prompt
from app.prompts.query_clarity import QUERY_CLARITY_SYSTEM_PROMPT, get_query_clarity_prompt
from app.validators.sql_validator import validate_query, extract_tables_from_query
from app.validators.cost_estimator import estimate_query_cost, QueryCostError
from app.database.executor import execute_query
from app.services.ai_summarizer import (
    generate_error_summary,
    generate_basic_summary,
    generate_summary,
    build_summarizer_messages
)
from app.services.table_description_service import search_similar_tables
from app.services.result_processor import round_amount_fields
from app.services import table_rule_service
from app.services.query_example_service import (
    search_similar_examples,
    format_examples_as_fewshot,
    list_examples as list_query_examples
)

logger = structlog.get_logger()

# Initialize OpenAI client
client = AsyncOpenAI(api_key=settings.openai_api_key)

# Minimum cosine similarity (Qdrant score) for a vector-search candidate to
# be considered relevant enough to show the LLM — below this it's noise.
TABLE_CANDIDATE_SCORE_THRESHOLD = 0.8


async def query_clarity_node(state: AgentState) -> Dict[str, Any]:
    """
    Query clarity node: the very first step, run before any table selection
    or schema work. Checks whether the user's question has enough scope — a
    filter, time range, category, or explicit limit — to be worth turning
    into SQL at all. A fully unbounded question ("give me the invoices",
    "show me all customers") could return an enormous, unfocused result set
    and almost always means the user has something more specific in mind —
    better to ask what to filter by up front than to run an expensive,
    probably-unhelpful query and find out after the fact.

    Args:
        state: Current agent state

    Returns:
        Updated state with needs_clarification (and clarification_message
        if True)
    """
    question = state["question"]
    logger.info("Query clarity node executing", question=question)

    try:
        messages = [
            {"role": "system", "content": QUERY_CLARITY_SYSTEM_PROMPT},
            {"role": "user", "content": get_query_clarity_prompt(question)}
        ]

        response = await client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=0.1,
            max_tokens=200
        )

        raw = response.choices[0].message.content.strip()

        import json
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        try:
            result = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Query clarity check returned unparsable output, letting it through", raw=raw[:200])
            return {"needs_clarification": False, "query_clarity_prompt": messages}

        sufficient = result.get("sufficient", True)

        if sufficient:
            logger.info("Query clarity check passed")
            return {"needs_clarification": False, "query_clarity_prompt": messages}

        clarification = result.get(
            "clarification",
            "Could you narrow this down — e.g. by a specific customer, date range, or status?"
        )
        logger.info("Query needs clarification", clarification=clarification)
        return {
            "needs_clarification": True,
            "clarification_message": clarification,
            "query_clarity_prompt": messages
        }

    except Exception as e:
        # Fail open — if the clarity check itself breaks, don't block the
        # whole request over it; let it proceed as normal.
        logger.error("Query clarity node failed, letting query through", error=str(e))
        return {"needs_clarification": False}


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
    question = state["question"]
    logger.info("Table selector node executing", question=question)

    try:
        # Fetch the real list of tables so selection is grounded in tables
        # that actually exist (including custom tables), instead of
        # guessing from memorized stock ERPNext schema.
        available_tables = await list_tables_impl()

        # Narrow candidates by description similarity — this scales past
        # name-only matching as the table count grows.
        candidates = await search_similar_tables(question, limit=10)
        # candidates = [c for c in candidates if c.get("score", 0) > TABLE_CANDIDATE_SCORE_THRESHOLD]

        if not candidates:
            # Nothing cleared the similarity bar — stop here instead of
            # falling back to the full bare-name list, which would just have
            # the LLM guessing blind. No point exploring schema or planning
            # for tables we have no real signal on.
            logger.info("No vector-search candidates above threshold, stopping", question=question)
            return {
                "identified_tables": [],
                "error": "No matching tables found for this question."
            }

        messages = [
            {"role": "system", "content": TABLE_SELECTOR_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": get_table_selector_prompt(
                    question,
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


async def field_selector_node(state: AgentState) -> Dict[str, Any]:
    """
    Field selector node: narrow each selected table's full column list down
    to the ones plausibly relevant to the question, BEFORE schema
    exploration does the expensive per-column work (a DISTINCT-value query
    per categorical-looking column) and formats everything into text for
    the planner/SQL generator. Core ERPNext doctypes (Sales Invoice,
    Customer, ...) can have 100+ physical columns — showing all of them for
    every question wastes tokens on two separate LLM calls and wastes a DB
    query per irrelevant categorical column.

    Runs after table_selector_node, before tool_executor_node. Selection is
    advisory, not a hard filter: tool_executor_node always keeps the
    primary key and any column involved in a Link relationship regardless
    of what's selected here, so an under-inclusive pick here can never
    silently break a join.

    Args:
        state: Current agent state

    Returns:
        Updated state with selected_fields (table -> list of column names)
    """
    question = state["question"]
    identified_tables = state.get("identified_tables", [])
    logger.info("Field selector node executing", tables=identified_tables)

    if not identified_tables:
        return {"selected_fields": {}}

    try:
        table_columns = {}
        for table in identified_tables:
            columns = await describe_table_impl(table)
            table_columns[table] = [c["name"] for c in columns]

        # Admin-authored rules often name an exact column to use (e.g.
        # "use start_date/end_date for date filters") — feed them in here
        # too, so field selection doesn't drop a column the rule mandates
        # just because the question itself doesn't obviously ask for it.
        rules_map = table_rule_service.get_rules_map(identified_tables)

        messages = [
            {"role": "system", "content": FIELD_SELECTOR_SYSTEM_PROMPT},
            {"role": "user", "content": get_field_selector_prompt(question, table_columns, rules_map)}
        ]

        response = await client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=0.1,
            max_tokens=1500
        )

        raw = response.choices[0].message.content.strip()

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
            logger.warning("Field selector returned unparsable output, keeping full column list", raw=raw[:200])
            return {"selected_fields": {}, "field_selector_prompt": messages}

        # Keep only tables/columns actually offered — discard anything
        # hallucinated outside that scope.
        selected_fields = {}
        for table, cols in selected.items():
            if table not in table_columns or not isinstance(cols, list):
                continue
            valid_cols = set(table_columns[table])
            kept = {c for c in cols if isinstance(c, str) and c in valid_cols}

            # Deterministic safety net: don't just trust the LLM to have
            # honored the "always include rule-mandated columns" instruction
            # — force-include any backtick-quoted column name found directly
            # in that table's rule text (admin rules in this app are
            # consistently written that way, e.g. "use `start_date` and
            # `end_date` for date filters"), so a rule-mandated column can
            # never be silently dropped by field selection.
            table_rules = rules_map.get(table, "")
            if table_rules:
                mentioned = set(re.findall(r'`([a-zA-Z0-9_]+)`', table_rules))
                kept |= (mentioned & valid_cols)

            selected_fields[table] = sorted(kept)

        logger.info(
            "Field selection complete",
            selected={t: len(c) for t, c in selected_fields.items()},
            total_available={t: len(c) for t, c in table_columns.items()}
        )

        return {"selected_fields": selected_fields, "field_selector_prompt": messages}

    except Exception as e:
        logger.error("Field selector node failed, falling back to full column list", error=str(e))
        return {"selected_fields": {}}


# Cap on how many golden query examples are shown to the AI join explorer —
# keeps the prompt small and focused on precedent, not an exhaustive dump.
JOIN_EXPLORER_EXAMPLES_LIMIT = 10


async def explore_join_by_ai_node(state: AgentState) -> Dict[str, Any]:
    """
    AI join exploration node: find the join columns connecting the selected
    tables by asking the LLM to spot the pattern in up to
    JOIN_EXPLORER_EXAMPLES_LIMIT golden query examples (admin-verified
    question/SQL pairs) tagged to those tables, instead of a schema-metadata
    BFS. Golden examples capture real join precedent, including joins that
    rely on custom fields with no formal Link-field metadata — a case a
    metadata-only algorithm can never see.

    This gives the planner and SQL generator the resolved join path instead
    of having them guess or infer it from schema text — when a path is
    found, it's passed through as ground truth; when it isn't (no examples
    cover these tables, or none show a join between them), we don't fail
    the whole request — the planner falls back to reasoning over the
    schema_context relationships as before.

    Args:
        state: Current agent state

    Returns:
        Updated state with join_edges (possibly empty)
    """
    identified_tables = state.get("identified_tables", [])
    logger.info("AI join exploration node executing", tables=identified_tables)

    if len(identified_tables) <= 1:
        return {"join_edges": [], "join_path_error": None}

    try:
        # Gather golden examples tagged to any of the selected tables,
        # newest first, deduplicated, capped at the limit — these are real,
        # admin-verified SQL, so any join pattern found in them is grounded
        # evidence, not a guess.
        examples = []
        seen_ids = set()
        for table in identified_tables:
            for ex in list_query_examples(table):
                if ex["id"] not in seen_ids:
                    seen_ids.add(ex["id"])
                    examples.append(ex)
        examples = examples[:JOIN_EXPLORER_EXAMPLES_LIMIT]

        if not examples:
            logger.info("No golden examples available for AI join exploration")
            return {
                "join_edges": [],
                "join_path_error": f"No golden query examples found for tables: {identified_tables}"
            }

        messages = [
            {"role": "system", "content": JOIN_EXPLORER_SYSTEM_PROMPT},
            {"role": "user", "content": get_join_explorer_prompt(identified_tables, examples)}
        ]

        response = await client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=0.1,
            max_tokens=300
        )

        raw = response.choices[0].message.content.strip()

        import json
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        try:
            edges = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("AI join exploration returned unparsable output", raw=raw[:200])
            edges = []

        # Only keep edges strictly within the tables we actually selected —
        # discard anything hallucinated outside that scope before it ever
        # reaches the planner/SQL generator.
        valid_edges = [
            e for e in edges
            if isinstance(e, dict)
            and e.get("from_table") in identified_tables
            and e.get("to_table") in identified_tables
            and e.get("from_column") and e.get("to_column")
        ]

        logger.info(
            "AI join exploration complete",
            edges=len(valid_edges), examples_used=len(examples)
        )

        if not valid_edges:
            return {
                "join_edges": [],
                "join_path_error": (
                    f"No join pattern found in golden examples connecting: {identified_tables}"
                ),
                "join_explorer_prompt": messages
            }

        return {
            "join_edges": valid_edges,
            "join_path_error": None,
            "join_explorer_prompt": messages
        }

    except Exception as e:
        logger.error("AI join exploration node failed", error=str(e))
        return {
            "join_edges": [],
            "join_path_error": str(e)
        }


def _build_resolved_schema_context(state: AgentState) -> str:
    """
    Schema context augmented with the deterministic join path and
    admin-authored table rules — ground-truth structural information that
    both the planner and the SQL generator need to agree on. Built once and
    shared between the two nodes so the SQL generator sees the exact same
    resolved join columns/rules the planner reasoned over, instead of only
    getting them secondhand through however well the plan's English
    happened to capture them.
    """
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

    return schema_context_str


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
    question = state["question"]
    logger.info("Planner node executing", question=question)

    try:
        resolved_schema_context = _build_resolved_schema_context(state)
        schema_context_str = resolved_schema_context

        # Admin-curated sample question/SQL examples retrieved by similarity
        # to this actual question — shown here (not to the SQL generator) so
        # the plan can be informed by how similar questions were correctly
        # answered before. Reference only: the planner still must not copy
        # these into its own output as SQL, per the system prompt.
        retrieved_examples = await search_similar_examples(question, limit=5)
        if retrieved_examples:
            examples_str = format_examples_as_fewshot(retrieved_examples)
            schema_context_str += (
                "\n\nSimilar past questions and their correct SQL (for reference only — "
                "use them to inform your plan, e.g. which columns/filters they relied on, "
                "but describe your own plan in plain English, don't copy this SQL into it):\n"
                + examples_str
            )

        messages = [
            {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
            {"role": "user", "content": get_planner_prompt(question, schema_context_str)}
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
            "planner_prompt": messages,
            "resolved_schema_context": resolved_schema_context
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
    explored_tables = state.get("explored_tables", [])

    try:
        # Get list of relevant tables
        if state.get("identified_tables"):
            tables_to_explore = state["identified_tables"]
        else:
            # Explore all tables (limit to top 20)
            all_tables = await list_tables_impl()
            tables_to_explore = all_tables[:20]

        # Skip tables already explored in a previous iteration — otherwise
        # the exploration loop (see should_continue_exploring) re-processes
        # the same fixed table list every pass and duplicates each
        # "Table: X / Columns:" block in schema_context.
        new_tables = [t for t in tables_to_explore if t not in explored_tables]

        selected_fields = state.get("selected_fields", {})

        # Explore each table
        attempted_tables = new_tables[:5]  # Limit to 5 new tables per iteration
        for table in attempted_tables:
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

                # Get relationships, but only the ones pointing at another
                # table actually selected for this query — a table can link
                # to dozens of doctypes (User, Company, Currency, ...) that
                # are just noise here since they're not in play this turn.
                relationships = await get_relationships_impl(table)
                relationships = [
                    rel for rel in relationships
                    if rel["references_table"] in tables_to_explore
                ]

                # Narrow to the fields field_selector_node judged relevant
                # to this question, if it ran (150+ columns on a core
                # doctype is otherwise pure token/DB-query waste) — but
                # always keep the primary key and any Link-relationship
                # column regardless of that selection, so an under-
                # inclusive pick can never silently break a join.
                table_selected_fields = selected_fields.get(table)
                if table_selected_fields:
                    relationship_columns = {rel["column"] for rel in relationships}
                    keep = set(table_selected_fields) | relationship_columns
                    columns = [
                        col for col in columns
                        if col["key"] == "PRI" or col["name"] in keep
                    ]

                # Ground likely-categorical columns (status, type, ...) with
                # their real distinct values, so the SQL generator filters
                # on values that actually exist instead of a plausible-
                # sounding guess (e.g. `status = 'Open'` when the real
                # values are Draft/Submitted/Paid/Overdue/...).
                categorical_values = await get_categorical_column_values_impl(table, columns)

                schema_info = f"\nTable: `{table}`\nColumns:\n"
                for col in columns:
                    schema_info += f"  - {col['name']} ({col['type']})"
                    if col['key'] == 'PRI':
                        schema_info += " PRIMARY KEY"
                    if col['comment']:
                        schema_info += f" -- {col['comment']}"
                    if col['name'] in categorical_values:
                        values_str = ", ".join(f"'{v}'" for v in categorical_values[col['name']])
                        schema_info += f" -- possible values: {values_str}"
                    schema_info += "\n"

                schema_context.append(schema_info)

                if relationships:
                    rel_info = f"\nRelationships for `{table}`:\n"
                    for rel in relationships:
                        rel_info += f"  - {rel['column']} -> `{rel['references_table']}`.{rel['references_column']}\n"
                    schema_context.append(rel_info)

            except Exception as e:
                logger.warning(f"Failed to explore table {table}", error=str(e))
                continue

        exploration_iterations = state.get("exploration_iterations", 0) + 1
        explored_tables = explored_tables + attempted_tables

        logger.info(
            "Schema exploration completed",
            iteration=exploration_iterations,
            context_items=len(schema_context),
            explored_tables=explored_tables
        )

        return {
            "schema_context": schema_context,
            "exploration_iterations": exploration_iterations,
            "explored_tables": explored_tables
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
        # Schema context, augmented with the same resolved join path and
        # table rules the planner reasoned over (see _build_resolved_
        # schema_context) — falls back to rebuilding it directly if the
        # planner didn't run/failed. Admin-curated sample examples are
        # shown to the planner only (not here) — the plan it produces
        # already carries whatever guidance they imply, in plain English.
        full_context = state.get("resolved_schema_context") or _build_resolved_schema_context(state)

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
            temperature=0.3,  # Low temperature for more deterministic SQL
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

        # Reject any table the SQL references that wasn't actually explored
        # this turn — a hallucinated or out-of-scope table (e.g. a plausible-
        # sounding name the model invented, or truncated/mangled from the
        # real one) would otherwise only be caught later by a live DB error,
        # or not at all if the guessed name happens to exist in the database.
        explored_tables = set(state.get("explored_tables", []))
        referenced_tables = set(extract_tables_from_query(sql))
        unknown_tables = {
            t for t in referenced_tables
            if t.strip('`') not in explored_tables
        }
        if unknown_tables:
            error_message = (
                f"SQL references table(s) not present in the explored schema: "
                f"{', '.join(sorted(unknown_tables))}. Only use tables from the "
                f"Schema Information provided, copied verbatim."
            )
            logger.warning("SQL validation failed: unknown table", tables=list(unknown_tables))
            return {
                "sql_validated": False,
                "validation_error": error_message,
                "sql_error_feedback": error_message,
                "error": error_message
            }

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

        # Safety net alongside the ROUND(expr, 2) instruction in the SQL
        # generator prompt — guarantees amount/currency fields come back
        # rounded to 2 decimal places even if the generated SQL didn't
        # explicitly round them.
        results = round_amount_fields(results)

        execution_time_ms = (time.time() - start_time) * 1000

        logger.info(
            "Query executed successfully",
            row_count=len(results),
            execution_time_ms=execution_time_ms
        )

        return {
            "query_results": results,
            "execution_time_ms": execution_time_ms,
            "sql_execution_failed": False,
            "sql_error_feedback": None,
            "error": None
        }

    except Exception as e:
        # With cost_estimator disabled, this is now the first point a
        # hallucinated/misplaced column or malformed identifier (e.g. a
        # multi-word table name missing backticks) actually surfaces —
        # feed it back for a retry instead of failing outright.
        logger.error("Query execution failed", error=str(e))
        return {
            "error": f"Query execution failed: {str(e)}",
            "sql_error_feedback": str(e),
            "sql_execution_failed": True,
            "query_results": []
        }


async def result_interpreter_node(state: AgentState) -> Dict[str, Any]:
    """
    Result interpreter node: format query results and attach a natural-
    language summary, generated by the local Ollama model (see
    ai_summarizer.generate_summary) — falls back to a rule-based summary
    (row count / aggregation shape) if that call fails for any reason.

    Args:
        state: Current agent state

    Returns:
        Updated state with summary and formatted results
    """
    logger.info("Result interpreter node executing")

    # The question was too unbounded to safely turn into SQL — surface the
    # clarifying question instead of an error or empty result.
    if state.get("needs_clarification"):
        return {
            "summary": state.get("clarification_message", "Could you narrow this question down?"),
            "formatted_results": {}
        }

    # Check for errors
    if state.get("error"):
        error_summary = await generate_error_summary(state["error"])
        return {
            "summary": error_summary,
            "formatted_results": {}
        }

    results = state.get("query_results", [])
    question = state["question"]
    sql = state.get("sql_query", "")

    try:
        summary = await generate_summary(question, sql, results)
        summarizer_prompt = build_summarizer_messages(question, sql, results) if results else []

        formatted_results = {
            "total_rows": len(results),
            "has_data": len(results) > 0
        }

        logger.info("Results interpreted", summary_length=len(summary))

        return {
            "summary": summary,
            "formatted_results": formatted_results,
            "summarizer_prompt": summarizer_prompt
        }

    except Exception as e:
        logger.error("Result interpretation failed", error=str(e))
        return {
            "summary": generate_basic_summary(question, results),
            "formatted_results": {"total_rows": len(results)}
        }
