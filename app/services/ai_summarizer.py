"""AI-powered result summarization service."""
from typing import List, Dict, Any
from openai import AsyncOpenAI
import structlog

from app.config import settings
from app.prompts.summarizer import (
    SUMMARIZER_SYSTEM_PROMPT,
    get_summarizer_prompt
)
from app.services.data_masker import mask_rows

logger = structlog.get_logger()

# Initialize OpenAI client
client = AsyncOpenAI(api_key=settings.openai_api_key)


async def generate_summary(
    question: str,
    sql: str,
    results: List[Dict[str, Any]]
) -> str:
    """
    Generate natural language summary of query results using AI.

    Args:
        question: Original user question
        sql: Generated SQL query
        results: Query results

    Returns:
        Natural language summary
    """
    logger.info("Generating AI summary", row_count=len(results))

    try:
        # Handle empty results
        if not results:
            return "No data found matching your query."

        # Mask likely-sensitive values (emails, phone numbers, salaries, bank/ID
        # numbers, etc.) before the actual row data reaches the LLM.
        user_prompt = get_summarizer_prompt(question, sql, mask_rows(results))

        # Call OpenAI API
        response = await client.chat.completions.create(
            model=settings.openai_model,
            messages=[
                {"role": "system", "content": SUMMARIZER_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.3,
            max_tokens=500
        )

        summary = response.choices[0].message.content.strip()

        logger.info("Summary generated successfully", summary_length=len(summary))
        return summary

    except Exception as e:
        logger.error("Failed to generate summary", error=str(e))
        # Fallback to basic summary
        return generate_basic_summary(question, results)


def generate_basic_summary(question: str, results: List[Dict[str, Any]]) -> str:
    """
    Generate basic summary without AI (fallback).

    Args:
        question: Original user question
        results: Query results

    Returns:
        Basic summary string
    """
    if not results:
        return "No results found."

    row_count = len(results)

    # Try to detect what type of query it is
    first_row = results[0]

    # Check if it's a count query
    if 'count' in str(first_row.keys()).lower():
        count_key = next(k for k in first_row.keys() if 'count' in k.lower())
        count_value = first_row[count_key]
        return f"Found {count_value} records."

    # Check if it's an aggregation
    if any(k.lower() in ['sum', 'avg', 'total', 'average'] for k in first_row.keys()):
        return f"Query returned {row_count} aggregated result(s)."

    # Generic summary
    return f"Found {row_count} record(s) matching your query."


async def generate_error_summary(error: str) -> str:
    """
    Generate user-friendly error message.

    Args:
        error: Technical error message

    Returns:
        User-friendly error message
    """
    # Map common errors to user-friendly messages
    error_lower = error.lower()

    if "no matching tables" in error_lower:
        return "Couldn't find any tables related to this question. Try rephrasing it, or add/update table descriptions so it can be matched next time."

    if "timeout" in error_lower:
        return "The query took too long to execute. Please try a more specific query or add filters to reduce the data volume."

    if "permission" in error_lower or "access denied" in error_lower:
        return "You don't have permission to access the requested data."

    if "table" in error_lower and "doesn't exist" in error_lower:
        return "The requested data source could not be found. Please rephrase your question."

    if "syntax" in error_lower:
        return "There was an error generating the query. Please try rephrasing your question."

    if "cost" in error_lower:
        return "The query would access too much data. Please try a more specific question or add filters."

    # Generic error message
    return "Unable to process your query. Please try rephrasing your question or contact support if the issue persists."
