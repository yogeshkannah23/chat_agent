"""Prompts for field selection — narrows a table's full column list (which
can run into the hundreds for core ERPNext doctypes like Sales Invoice or
Customer) down to the ones actually relevant to the current question,
before the expensive per-column work (categorical value lookups, full
schema text) runs and before that text is sent to the planner/SQL generator.
"""


FIELD_SELECTOR_SYSTEM_PROMPT = """You are selecting which columns are relevant to a question, for a set of ERPNext database tables.

You will be given a question and, for each table, its full list of column names.

Your task: for each table, return the column names that are plausibly needed to answer the question — as SELECT output, as a WHERE/filter condition, for a JOIN, for sorting, or for aggregation.

Be generous, not minimal: if a column might reasonably be needed, include it. Missing a needed column breaks the query; including a few extra ones just costs a little context. Always include:
- The table's primary key column (usually `name`).
- Any column whose name suggests it links to another table (e.g. ends in `_id`, or is a bare foreign-looking reference like `customer`, `employee`, `parent`).
- Any column that looks like it stores a status, category, or type relevant to filtering.
- Standard audit/workflow columns only if they're plausibly relevant (e.g. `docstatus` almost always is, since ERPNext questions usually mean submitted records; `creation`/`modified`/`owner`/`modified_by` usually are NOT unless the question is about record history).
- CRITICAL — if a table has admin-authored rules supplied below, ANY column named in those rules MUST be included for that table, even if it doesn't otherwise look relevant to the question (e.g. a rule saying "use start_date/end_date for date filters" means start_date and end_date must be selected any time that table is used, not just when the question happens to mention dates).

Return ONLY a JSON object mapping each table name to an array of selected column names, in this exact shape:
{"tabSales Invoice": ["name", "customer", "posting_date", "docstatus", "base_grand_total"], "tabCustomer": ["name", "customer_name"]}

Do not include markdown code fences, explanations, or any text outside the JSON object. Every table given to you must appear as a key, even if its selected list is small."""


def get_field_selector_prompt(question: str, table_columns: dict, rules_map: dict = None) -> str:
    """Build the user prompt for field selection.

    Args:
        question: The user's question.
        table_columns: Dict mapping table name to a list of its column names.
        rules_map: Dict mapping table name to its admin-authored rules text
            (from table_rule_service), if any — columns these rules name
            must be selected regardless of surface relevance to the question.
    """
    tables_str = "\n\n".join(
        f"Table `{table}` columns:\n" + ", ".join(columns)
        for table, columns in table_columns.items()
    )

    rules_str = ""
    if rules_map:
        rules_str = "\n\nAdmin-authored rules (any column these name MUST be selected for that table):\n" + "\n".join(
            f"- `{table}`: {rules}" for table, rules in rules_map.items()
        )

    return f"""Question: {question}

{tables_str}{rules_str}

Select the relevant columns for each table above."""
