"""Vector index for sample question/SQL few-shot examples.

Separate Qdrant collection from table descriptions, but shares the same
client — one point per example, keyed by its real SQLite row id (an
autoincrement int, so no need for the deterministic-uuid trick table
descriptions use). Qdrant is a derived index here too: SQLite
(app/repositories/query_example_repo.py) is the source of truth.
"""
from typing import List, Dict, Any
from qdrant_client.http import models
import structlog

from app.config import settings
from app.vectorstore.qdrant_client import get_qdrant_client, EMBEDDING_SIZE

logger = structlog.get_logger()


async def ensure_examples_collection() -> None:
    """Create the query-examples collection if it doesn't already exist."""
    client = get_qdrant_client()

    if await client.collection_exists(settings.qdrant_examples_collection):
        return

    logger.info("Creating Qdrant collection", collection=settings.qdrant_examples_collection)
    await client.create_collection(
        collection_name=settings.qdrant_examples_collection,
        vectors_config=models.VectorParams(size=EMBEDDING_SIZE, distance=models.Distance.COSINE),
    )


async def examples_collection_point_count() -> int:
    """Number of example points currently stored."""
    client = get_qdrant_client()
    result = await client.count(collection_name=settings.qdrant_examples_collection, exact=True)
    return result.count


async def upsert_example_vector(
    example_id: int, table_name: str, question: str, sql: str, embedding: List[float]
) -> None:
    """Upsert (create or update) the vector point for a single example."""
    client = get_qdrant_client()

    await client.upsert(
        collection_name=settings.qdrant_examples_collection,
        points=[
            models.PointStruct(
                id=example_id,
                vector=embedding,
                payload={"table_name": table_name, "question": question, "sql": sql},
            )
        ],
    )

    logger.info("Query example vector upserted", example_id=example_id, table=table_name)


async def delete_example_vector(example_id: int) -> None:
    """Remove an example's point from the vector index."""
    client = get_qdrant_client()

    await client.delete(
        collection_name=settings.qdrant_examples_collection,
        points_selector=models.PointIdsList(points=[example_id]),
    )

    logger.info("Query example vector deleted", example_id=example_id)


async def search_examples(embedding: List[float], limit: int = 5) -> List[Dict[str, Any]]:
    """Find the sample examples whose question is most similar to the given embedding."""
    client = get_qdrant_client()

    points = await client.search(
        collection_name=settings.qdrant_examples_collection,
        query_vector=embedding,
        limit=limit,
        with_payload=True,
    )

    return [
        {
            "example_id": point.id,
            "table_name": point.payload.get("table_name"),
            "question": point.payload.get("question"),
            "sql": point.payload.get("sql"),
            "score": point.score,
        }
        for point in points
    ]
