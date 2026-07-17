"""Orchestrates sample question/SQL few-shot examples across SQLite (source
of truth) and Qdrant (derived index used to retrieve the closest few
examples to a user's actual question, the same pattern table selection uses
for table descriptions).
"""
from typing import List, Dict, Any, Optional

from app.repositories import query_example_repo
from app.services.embeddings import embed_text
from app.vectorstore.query_example_vectors import (
    ensure_examples_collection,
    examples_collection_point_count,
    upsert_example_vector,
    delete_example_vector,
    search_examples as qdrant_search_examples,
)

import structlog

logger = structlog.get_logger()


def _embed_input(table_name: str, question: str) -> str:
    return f"{table_name}: {question}"


async def create_example(table_name: str, question: str, sql: str, updated_by: Optional[str]) -> Dict[str, Any]:
    row = query_example_repo.create_example(table_name, question, sql, updated_by)

    try:
        embedding = await embed_text(_embed_input(table_name, question))
        await ensure_examples_collection()
        await upsert_example_vector(row["id"], table_name, question, sql, embedding)
    except Exception as e:
        logger.warning(
            "Failed to index new query example; SQLite record is saved and can be reindexed later",
            example_id=row["id"], error=str(e)
        )

    return row


async def update_example(example_id: int, question: str, sql: str) -> Optional[Dict[str, Any]]:
    row = query_example_repo.update_example(example_id, question, sql)
    if not row:
        return None

    if not row["enabled"]:
        return row

    try:
        embedding = await embed_text(_embed_input(row["table_name"], question))
        await ensure_examples_collection()
        await upsert_example_vector(example_id, row["table_name"], question, sql, embedding)
    except Exception as e:
        logger.warning("Failed to update query example vector", example_id=example_id, error=str(e))

    return row


async def set_enabled(example_id: int, enabled: bool) -> Optional[Dict[str, Any]]:
    row = query_example_repo.set_enabled(example_id, enabled)
    if not row:
        return None

    try:
        await ensure_examples_collection()
        if enabled:
            embedding = await embed_text(_embed_input(row["table_name"], row["question"]))
            await upsert_example_vector(example_id, row["table_name"], row["question"], row["sql"], embedding)
        else:
            await delete_example_vector(example_id)
    except Exception as e:
        logger.warning("Failed to update query example vector state", example_id=example_id, error=str(e))

    return row


async def delete_example(example_id: int) -> bool:
    deleted = query_example_repo.delete_example(example_id)
    if deleted:
        try:
            await ensure_examples_collection()
            await delete_example_vector(example_id)
        except Exception as e:
            logger.warning("Failed to delete query example vector", example_id=example_id, error=str(e))
    return deleted


def list_examples(table_name: Optional[str] = None) -> List[Dict[str, Any]]:
    return query_example_repo.list_examples(table_name)


async def search_similar_examples(question: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Vector-search the closest sample examples to a user's question.
    Returns [] on any failure or if nothing has been indexed yet — callers
    should fall back to the static few-shot examples in that case."""
    try:
        await ensure_examples_collection()
        if await examples_collection_point_count() == 0:
            return []
        embedding = await embed_text(question)
        return await qdrant_search_examples(embedding, limit=limit)
    except Exception as e:
        logger.warning("Vector search for query examples failed, falling back", error=str(e))
        return []


def format_examples_as_fewshot(examples: List[Dict[str, Any]]) -> str:
    """Render vector-retrieved examples in the same "Example N: Question/SQL"
    shape as the static SQL_EXAMPLES fallback, so the SQL generator prompt
    reads identically either way."""
    blocks = [
        f"Example {i}:\nQuestion: {ex['question']}\nSQL: {ex['sql']}"
        for i, ex in enumerate(examples, 1)
    ]
    return "\n\n".join(blocks)


async def reindex_all() -> int:
    """Rebuild the Qdrant index from SQLite (the source of truth), skipping
    disabled examples. Used as a startup safety net when the collection is
    empty but examples already exist in SQLite."""
    await ensure_examples_collection()
    examples = query_example_repo.list_examples()

    count = 0
    for row in examples:
        if not row["enabled"]:
            continue
        embedding = await embed_text(_embed_input(row["table_name"], row["question"]))
        await upsert_example_vector(row["id"], row["table_name"], row["question"], row["sql"], embedding)
        count += 1

    logger.info("Reindexed query examples into Qdrant", count=count)
    return count
