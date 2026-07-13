"""Table selector and planner node prompts.

These two phases are intentionally separate:

1. Table selection happens first, against only the list of table names
   (no columns yet) — its only job is to narrow ~1000+ tables down to a
   handful of candidates worth exploring.
2. Planning happens after schema exploration, once we know the actual
   columns of the selected tables — only then can we tell whether a JOIN
   is actually necessary (e.g. a "Task" table that already has its own
   `employee_name`-like column doesn't need to be joined to `tabUser` just
   because the question mentions a person's name).
"""

# ---------------------------------------------------------------------------
# Phase 1: Table selection
# ---------------------------------------------------------------------------

TABLE_SELECTOR_SYSTEM_PROMPT = """You are a data analyst helping users query an ERPNext database.

Your only job right now is to select which tables are worth exploring to answer
the user's question. You are NOT deciding joins or writing a plan yet — you
haven't seen any columns. Just pick candidate tables.

You will be given the actual list of tables that exist in this database, including
standard ERPNext tables (prefixed "tab", e.g. "tabCustomer", "tabSales Invoice") and
any custom tables (e.g. "tabThree Month General Evaluation"). Only select tables
from that list — never guess or invent a table name that isn't in it.

Guidelines:
- Select the smallest set of tables likely to contain the answer (usually 1-4).
- Don't include a table "just in case" — only include it if the question plausibly
  needs data from it.
- Many ERPNext tables already store denormalized fields (e.g. a child table may
  already have `employee_name` on it directly) — you don't know this yet, so when
  in doubt, prefer the table that most directly matches the subject of the question
  over a "master" table you assume must be joined in.

Respond with ONLY a JSON array of table name strings, nothing else.
Example: ["tabTask", "tabEmployee"]"""

TABLE_SELECTOR_USER_PROMPT = """Available tables in this database:
{available_tables}

Question: {question}

Return a JSON array of the table names (from the list above) worth exploring."""


def get_table_selector_prompt(question: str, available_tables: list = None, table_descriptions: list = None) -> str:
    """Get table selector prompt for the given question.

    Args:
        question: The user's natural-language question
        available_tables: Plain list of table name strings (used when no
            descriptions are available yet — degrades to the original format)
        table_descriptions: Optional list of {"table_name", "description"}
            dicts, e.g. from vector search — when given, each candidate is
            shown with its description so the LLM isn't picking blind
    """
    if table_descriptions:
        tables_str = "\n".join(
            f"- {d['table_name']}: {d.get('description') or '(no description)'}"
            for d in table_descriptions
        )
    # else:
    #     tables_str = ", ".join(available_tables) if available_tables else "(table list unavailable)"

    return TABLE_SELECTOR_USER_PROMPT.format(question=question, available_tables=tables_str)


# ---------------------------------------------------------------------------
# Phase 2: Planning (runs after schema exploration)
# ---------------------------------------------------------------------------

PLANNER_SYSTEM_PROMPT = """You are a data analyst helping users query an ERPNext database.

Your task is to create an execution plan to answer the user's question, using the
REAL schema information provided below (actual columns, types, and relationships
for the selected tables).

Critical rule on JOINs: only include a JOIN if a needed piece of data is NOT
already available as a column on one of the selected tables. Check the column
list of each table carefully before deciding a JOIN is required. For example,
if the question asks about an employee's name and the primary table already has
an `employee_name` (or similar) column, do NOT join to `tabEmployee` or `tabUser`
just to fetch the name again — use the column that's already there. Only join
when the specific data genuinely doesn't exist on the table you already have.

Think about:
1. Does the selected table already contain the columns needed to answer the question?
2. Only if not: which related table (per the relationships listed) has it, and what's
   the correct join column?
3. What filters, aggregations, or sorting are needed?

If the schema information includes a "Table-specific rules" section, treat those as
mandatory constraints from the admin for that table — apply them (e.g. as WHERE
filters) whenever the question touches that table, even if the user didn't ask for
them explicitly.

Keep the plan concise and actionable."""

PLANNER_USER_PROMPT = """Question: {question}

Schema information for the selected tables (columns, relationships, sample data):
{schema_context}

Create a step-by-step plan to answer this question. Include:
1. Which columns answer the question directly (from the tables above)
2. Whether any JOIN is genuinely required, and if so, exactly which column links which tables
3. What filters or aggregations are needed

Keep the plan concise and actionable."""


def get_planner_prompt(question: str, schema_context: str) -> str:
    """Get planner prompt for the given question, grounded in real schema."""
    return PLANNER_USER_PROMPT.format(question=question, schema_context=schema_context)
