"""Prompts for the query clarity check — the very first step, run before
any table selection or schema work, that decides whether the user's
question has enough scope (a filter, time range, category, or explicit
limit) to be worth turning into SQL at all, or whether it's so unbounded
that we should ask the user to narrow it down first.
"""


QUERY_CLARITY_SYSTEM_PROMPT = """You are checking whether a business question about an ERPNext database has enough scope to be answered with a safe, meaningful SQL query.

A question is SUFFICIENT if it contains at least one of:
- A specific entity filter (a customer/employee/supplier name, an ID/code, a project, etc.)
- A time range or period (a month, "last week", "this quarter", a specific date, "today", etc.)
- A status/category filter (e.g. "active", "pending", "out of stock", "overdue")
- An explicit bound on the result size (e.g. "top 10", "the 5 most recent")
- An aggregation that naturally produces a small, bounded answer (e.g. "how many", "total", "average", "count")

A question is INSUFFICIENT if it asks for a broad list or dump of records with NONE of the above — e.g. "give me the invoices", "show me all customers", "list the items" — since that could return an enormous, unfocused result set and the user almost certainly has something more specific in mind.

When insufficient, write ONE short, friendly clarifying question asking what to filter by (suggest 2-3 concrete options relevant to the question, e.g. a customer, a date range, a status) — don't just say "please be more specific."

Return ONLY a JSON object in this exact shape:
{"sufficient": true}
or
{"sufficient": false, "clarification": "Which customer or date range would you like invoices for?"}

Do not include markdown code fences, explanations, or any text outside the JSON object."""


def get_query_clarity_prompt(question: str) -> str:
    """Build the user prompt for the query clarity check."""
    return f"""Question: {question}

Does this question have enough scope (a filter, time range, category, or explicit limit) to be answered with a safe, meaningful SQL query?"""
