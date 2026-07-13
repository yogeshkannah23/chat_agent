"""Prompt for auto-drafting a table description from its columns + recent rows."""
import json

TABLE_DESCRIPTION_SYSTEM_PROMPT = """You are a data analyst writing short reference descriptions of
database tables for other analysts who will use them to decide which tables to query.

Write 1-3 concise sentences describing what the table stores and what it's typically
used for. Base this on the column names/types and the sample rows given — describe the
table in general terms, not the specific sample values (e.g. don't say "contains a
customer named Acme Corp", say "stores customer master data such as name, contact
details, and credit limit").

Respond with ONLY the description text, no preamble, no quotes, no markdown."""

TABLE_DESCRIPTION_USER_PROMPT = """Table: {table_name}

Columns:
{columns}

Sample rows (most recent {row_count}):
{sample_rows}

Write a concise description of this table."""


def get_table_description_prompt(table_name: str, columns: list, sample_rows: list) -> str:
    """Build the user prompt for auto-drafting a table description."""
    columns_str = "\n".join(f"- {c['name']} ({c['type']})" for c in columns) or "(no columns found)"
    sample_str = json.dumps(sample_rows, indent=2, default=str) if sample_rows else "(no rows found)"

    return TABLE_DESCRIPTION_USER_PROMPT.format(
        table_name=table_name,
        columns=columns_str,
        row_count=len(sample_rows),
        sample_rows=sample_str
    )
