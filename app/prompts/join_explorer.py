"""Prompts for AI-assisted join exploration — a fallback used only when the
deterministic Link-field BFS in join_path.py (including its shared-target-
table fallback) can't connect the selected tables, e.g. because the real
join relies on a custom field with no formal Link-field metadata and only
shows up as a pattern in past verified queries.
"""


JOIN_EXPLORER_SYSTEM_PROMPT = """You are analyzing verified, admin-approved SQL examples for an ERPNext database to find how two or more tables have actually been joined together in real past queries.

You will be given:
1. A list of table names that need to be connected by a join.
2. Up to 10 real question/SQL example pairs, which may or may not involve these tables.

Your task: look for join conditions (ON clauses, WHERE-clause equi-joins) in the example SQL that connect columns between the given tables — directly, or indirectly through a shared value both tables link to. Only report a join you can point to concrete evidence for in the examples provided. Do not guess, invent, or infer a "plausible" join column that isn't actually demonstrated in the SQL — an empty result is correct and expected when the examples don't show one.

Return ONLY a JSON array, one object per join edge found, in this exact shape:
[{"from_table": "tabA", "from_column": "col", "to_table": "tabB", "to_column": "col"}]

If none of the examples demonstrate a join between the given tables, return an empty array: []

Do not include markdown code fences, explanations, or any text outside the JSON array."""


def get_join_explorer_prompt(tables: list, examples: list) -> str:
    """Build the user prompt for AI-assisted join exploration."""
    tables_str = ", ".join(f"`{t}`" for t in tables)
    examples_str = "\n\n".join(
        f"Example {i} (table: {ex['table_name']}):\nQuestion: {ex['question']}\nSQL: {ex['sql']}"
        for i, ex in enumerate(examples, 1)
    )
    return f"""Tables to connect: {tables_str}

Golden query examples:
{examples_str}

Find any join between the tables to connect, based only on evidence in these examples."""
