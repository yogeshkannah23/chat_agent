"""Text embedding generation for vector search over table descriptions."""
from typing import List
from openai import AsyncOpenAI
import structlog

from app.config import settings

logger = structlog.get_logger()

client = AsyncOpenAI(api_key=settings.openai_api_key)


async def embed_text(text: str) -> List[float]:
    """
    Generate an embedding vector for the given text.

    Args:
        text: Text to embed

    Returns:
        Embedding vector as a list of floats
    """
    response = await client.embeddings.create(
        model=settings.embedding_model,
        input=text
    )
    return response.data[0].embedding
