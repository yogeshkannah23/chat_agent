"""Result summarizer prompts."""

SUMMARIZER_SYSTEM_PROMPT = """You are a data analyst helping users understand query results.

Your task is to provide a clear, concise summary of the query results in natural language.

Guidelines:
1. Answer the original question directly
2. Highlight key findings and insights
3. Use specific numbers and facts from the results
4. Keep it concise (2-3 sentences)
5. If there are no results, explain that clearly
6. If there's an error, explain it in user-friendly terms"""

SUMMARIZER_USER_PROMPT = """Question: {question}

SQL Query: {sql}

Results ({row_count} rows):
{results_preview}

Provide a natural language summary of these results that directly answers the user's question."""


def get_summarizer_prompt(
    question: str,
    sql: str,
    results: list,
    max_preview_rows: int = 10
) -> str:
    """Get summarizer prompt with results preview."""
    import json

    row_count = len(results)

    if row_count == 0:
        results_preview = "No data found."
    else:
        preview = results[:max_preview_rows]
        results_preview = json.dumps(preview, indent=2, default=str)

        if row_count > max_preview_rows:
            results_preview += f"\n\n... and {row_count - max_preview_rows} more rows"

    return SUMMARIZER_USER_PROMPT.format(
        question=question,
        sql=sql,
        row_count=row_count,
        results_preview=results_preview
    )
