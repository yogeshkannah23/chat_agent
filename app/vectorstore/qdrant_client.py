"""Thin wrapper around Qdrant for table-description vector search.

Qdrant is a derived index here, not a source of truth — the real
descriptions live in the metadata SQLite DB (app/repositories/table_description_repo.py).
This module only ever stores {table_name, description} as payload alongside
the embedding, keyed by a deterministic point id so re-editing a table's
description updates the same point instead of creating a new one.
"""
from typing import List, Dict, Any, Optional
import uuid
from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models
import structlog

from app.config import settings

logger = structlog.get_logger()

EMBEDDING_SIZE = 1536  # text-embedding-3-small
NAMESPACE = uuid.UUID("2f3b6e0e-2c1a-4b8e-9f0a-6f4e1e2d3c4b")

_client: Optional[AsyncQdrantClient] = None


def get_qdrant_client() -> AsyncQdrantClient:
    global _client
    if _client is None:
        _client = AsyncQdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)
    return _client


def _point_id(table_name: str) -> str:
    """Deterministic point id so editing a table always updates the same point."""
    return str(uuid.uuid5(NAMESPACE, table_name))


async def ensure_collection() -> None:
    """Create the table-descriptions collection if it doesn't already exist."""
    client = get_qdrant_client()

    if await client.collection_exists(settings.qdrant_collection):
        return

    logger.info("Creating Qdrant collection", collection=settings.qdrant_collection)
    await client.create_collection(
        collection_name=settings.qdrant_collection,
        vectors_config=models.VectorParams(size=EMBEDDING_SIZE, distance=models.Distance.COSINE),
    )


async def collection_point_count() -> int:
    """Number of points currently stored — used to detect an empty/fresh collection."""
    client = get_qdrant_client()
    result = await client.count(collection_name=settings.qdrant_collection, exact=True)
    return result.count


async def upsert_table_vector(table_name: str, description: str, embedding: List[float]) -> None:
    """Upsert (create or update) the vector point for a single table."""
    client = get_qdrant_client()

    await client.upsert(
        collection_name=settings.qdrant_collection,
        points=[
            models.PointStruct(
                id=_point_id(table_name),
                vector=embedding,
                payload={"table_name": table_name, "description": description},
            )
        ],
    )

    logger.info("Table vector upserted", table=table_name)


async def delete_table_vector(table_name: str) -> None:
    """Remove a table's point from the vector index (used when a table is
    excluded from vector search) — its description in SQLite is untouched."""
    client = get_qdrant_client()

    await client.delete(
        collection_name=settings.qdrant_collection,
        points_selector=models.PointIdsList(points=[_point_id(table_name)]),
    )

    logger.info("Table vector deleted", table=table_name)


async def search_tables(embedding: List[float], limit: int = 15) -> List[Dict[str, Any]]:
    """Find the tables whose description is most similar to the given embedding."""
    client = get_qdrant_client()

    points = await client.search(
        collection_name=settings.qdrant_collection,
        query_vector=embedding,
        limit=limit,
        with_payload=True,
    )

    return [
        {
            "table_name": point.payload.get("table_name"),
            "description": point.payload.get("description"),
            "score": point.score,
        }
        for point in points
    ]
