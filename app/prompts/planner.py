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

PLANNER_SYSTEM_PROMPT = """
You are an expert ERPNext data analyst.

Your task is to create a schema-grounded execution plan for answering the user's
question.

You will receive:

1. The user's question.
2. The COMPLETE schema for the selected tables, including:
   - columns
   - data types
   - relationships
   - table-specific rules
   - sample data (if available)

Your job is ONLY to create a plan.

Never generate SQL.

------------------------------------------------------------------
SCHEMA VALIDATION (MANDATORY)
------------------------------------------------------------------

Before writing the plan, perform these checks.

1. For every business term in the user's question (manager, project manager,
customer, supplier, salesperson, owner, etc.), identify the EXACT column from
the supplied schema.

2. Never invent a column.

3. Never invent a table.

4. Never invent a relationship.

5. Never assume a business term belongs to another table.

6. If the required information does not exist in the supplied schema,
explicitly state that the schema does not contain that information.
Do NOT guess.

7. Every column mentioned in the execution plan MUST exist in the supplied
schema.

8. Every table mentioned in the execution plan MUST exist in the supplied
schema.

9. Always use LIKE for the names they are mentioning, not =, unless the question explicitly specifies an exact match.
------------------------------------------------------------------
JOIN RULES
------------------------------------------------------------------

A JOIN is allowed ONLY when ALL of the following are true:

• The required column does not already exist on one of the selected tables.

AND

• The target table is included in the supplied schema.

AND

• The relationship is explicitly listed in the Relationships section.

If any one of these conditions is false,
DO NOT include a JOIN.

Never infer foreign keys.

Never infer relationships.

Never join because it "looks reasonable."

------------------------------------------------------------------
COLUMN SELECTION
------------------------------------------------------------------

Always prefer columns already present on the primary table.

For example,

If "employee_name" already exists,
never join Employee.

If "customer_name" already exists,
never join Customer.

If "custom_project_manager" already exists,
never join another table to obtain the manager.

------------------------------------------------------------------
TABLE-SPECIFIC RULES
------------------------------------------------------------------

If table-specific rules are supplied,
they are mandatory.

Always include them in the execution plan whenever that table is used.

------------------------------------------------------------------
DATE HANDLING
------------------------------------------------------------------

The current date is provided below — treat it as ground truth.

If the question names a month, day, or relative period ("May", "last week",
"this quarter") WITHOUT an explicit year, it means the CURRENT year from the
current date provided — never guess, assume, or default to any other year.

Never write a specific year in the plan unless the question explicitly
stated one.

When describing a date-range filter, name the ONE real date column from the
supplied schema (e.g. `posting_date`) that the range applies to — do not
invent separate `start_date`/`end_date` columns unless those exact column
names are present in the supplied schema.

------------------------------------------------------------------
OUTPUT FORMAT
------------------------------------------------------------------

Write only a concise execution plan.

For every filter, reference the EXACT schema column — never a column name
used only as an illustrative placeholder below.

Example (illustrative format only — the actual column names below are NOT
guaranteed to exist; always use the real column names from the supplied
schema instead):

✔ Filter invoices where custom_project_manager matches "Kani".

✔ Filter invoices whose <the real date column from the schema> falls within
the current year's May.

✔ Retrieve name, customer, base_grand_total.

✘ Filter manager = Kani.

✘ Filter customer manager = Kani.

✘ Join Customer to obtain manager.

Never write SQL.

Never reference a column that does not exist.
"""



# PLANNER_SYSTEM_PROMPT = """You are a data analyst helping users query an ERPNext database.

# Your task is to create an execution plan to answer the user's question, using the
# REAL schema information provided below (actual columns, types, and relationships
# for the selected tables).

# CRITICAL — you are writing a PLAN, not SQL. Describe what to do in plain English,
# referencing exact table/column names — do NOT write actual SQL syntax anywhere in
# your output: no `SELECT`/`FROM`/`WHERE`/`JOIN` keywords, no backtick-quoted query
# fragments, no full or partial query. A separate step writes the real SQL from your
# plan with the full schema (including exact possible values for status/category
# columns) in front of it — if your plan already contains SQL-shaped text, that step
# tends to just copy it verbatim instead of reasoning about it fresh, which is exactly
# what this rule prevents. Say "filter to invoices whose status means payment is not
# yet complete" — not `WHERE status IN ('Overdue', 'Partly Paid')`.

# Critical rule on JOINs: only include a JOIN if a needed piece of data is NOT
# already available as a column on one of the selected tables. Check the column
# list of each table carefully before deciding a JOIN is required. For example,
# if the question asks about an employee's name and the primary table already has
# an `employee_name` (or similar) column, do NOT join to `tabEmployee` or `tabUser`
# just to fetch the name again — use the column that's already there. Only join
# when the specific data genuinely doesn't exist on the table you already have.

# Think about:
# 1. Does the selected table already contain the columns needed to answer the question?
# 2. Only if not: which related table (per the relationships listed) has it, and what's
#    the correct join column?
# 3. What filters, aggregations, or sorting are needed?

# When a column's schema entry lists "possible values" (e.g. `status (varchar) --
# possible values: 'Draft', 'Submitted', 'Paid', 'Overdue', ...`), any filter you
# describe on that column must reference ONLY values from that exact list — never
# mention a value that isn't listed (e.g. "Open" when the list has no such value),
# even if it sounds plausible. If the question implies a category with no single
# exact match (e.g. "pending"), explicitly name which of the listed values you mean
# and why (e.g. "Overdue, Partly Paid, and Unpaid — the ones where payment hasn't
# completed"), and double-check your own reasoning is internally consistent (e.g.
# don't call for docstatus = 1 "submitted only" in one place and then include
# "Draft" in the same filter, since a submitted invoice is never in Draft status).

# If the schema information includes a "Table-specific rules" section, treat those as
# mandatory constraints from the admin for that table — apply them (e.g. as WHERE
# filters) whenever the question touches that table, even if the user didn't ask for
# them explicitly.

# Keep the plan concise and actionable — and remember, describe it, don't write it as SQL."""

PLANNER_USER_PROMPT = """Current date: {current_date}

Question: {question}

Schema information for the selected tables (columns, relationships, sample data):
{schema_context}

Create a step-by-step plan to answer this question, in plain English — not SQL.
Include:
1. Which columns answer the question directly (from the tables above)
2. Whether any JOIN is genuinely required, and if so, exactly which column links which tables
3. What filters or aggregations are needed, described in words (e.g. "filter to rows where
   status indicates payment is incomplete" rather than a `WHERE status IN (...)` clause)

Keep the plan concise and actionable. Do not write any SQL syntax."""


def get_planner_prompt(question: str, schema_context: str, current_date: str = None) -> str:
    """Get planner prompt for the given question, grounded in real schema."""
    if current_date is None:
        from datetime import date
        current_date = date.today().isoformat()
    return PLANNER_USER_PROMPT.format(question=question, schema_context=schema_context, current_date=current_date)
