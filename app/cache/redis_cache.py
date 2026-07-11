"""Redis caching layer."""
import redis.asyncio as aioredis
from typing import Optional, Any
import json
import structlog
from datetime import timedelta

from app.config import settings

logger = structlog.get_logger()

# Global Redis client
_redis_client: Optional[aioredis.Redis] = None


async def init_redis() -> None:
    """Initialize Redis connection."""
    global _redis_client

    logger.info(
        "Initializing Redis connection",
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db
    )

    try:
        _redis_client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=5,
            socket_keepalive=True,
            health_check_interval=30
        )

        # Test connection
        await _redis_client.ping()

        logger.info("Redis connection initialized successfully")

    except Exception as e:
        logger.error("Failed to initialize Redis connection", error=str(e))
        raise


async def close_redis() -> None:
    """Close Redis connection."""
    global _redis_client

    if _redis_client:
        logger.info("Closing Redis connection")
        await _redis_client.close()
        _redis_client = None
        logger.info("Redis connection closed")


def get_redis() -> aioredis.Redis:
    """Get Redis client instance."""
    if _redis_client is None:
        raise RuntimeError("Redis not initialized. Call init_redis() first.")
    return _redis_client


async def get_cached(key: str) -> Optional[Any]:
    """
    Get value from cache.

    Args:
        key: Cache key

    Returns:
        Cached value or None if not found
    """
    try:
        redis = get_redis()
        value = await redis.get(key)

        if value:
            logger.debug("Cache hit", key=key)
            return json.loads(value)
        else:
            logger.debug("Cache miss", key=key)
            return None

    except Exception as e:
        logger.error("Failed to get cached value", key=key, error=str(e))
        return None


async def set_cached(
    key: str,
    value: Any,
    ttl: Optional[int] = None
) -> bool:
    """
    Set value in cache.

    Args:
        key: Cache key
        value: Value to cache (must be JSON serializable)
        ttl: Time to live in seconds (defaults to settings.cache_ttl)

    Returns:
        True if successful, False otherwise
    """
    if ttl is None:
        ttl = settings.cache_ttl

    try:
        redis = get_redis()
        serialized_value = json.dumps(value, default=str)
        await redis.setex(key, ttl, serialized_value)

        logger.debug("Value cached", key=key, ttl=ttl)
        return True

    except Exception as e:
        logger.error("Failed to cache value", key=key, error=str(e))
        return False


async def delete_cached(key: str) -> bool:
    """
    Delete value from cache.

    Args:
        key: Cache key

    Returns:
        True if deleted, False otherwise
    """
    try:
        redis = get_redis()
        result = await redis.delete(key)

        logger.debug("Cache key deleted", key=key, existed=result > 0)
        return result > 0

    except Exception as e:
        logger.error("Failed to delete cached value", key=key, error=str(e))
        return False


async def clear_cache_pattern(pattern: str) -> int:
    """
    Delete all keys matching pattern.

    Args:
        pattern: Key pattern (e.g., "schema:*")

    Returns:
        Number of keys deleted
    """
    try:
        redis = get_redis()
        keys = []

        async for key in redis.scan_iter(match=pattern):
            keys.append(key)

        if keys:
            deleted = await redis.delete(*keys)
            logger.info("Cache pattern cleared", pattern=pattern, deleted=deleted)
            return deleted
        else:
            logger.debug("No keys found for pattern", pattern=pattern)
            return 0

    except Exception as e:
        logger.error("Failed to clear cache pattern", pattern=pattern, error=str(e))
        return 0


async def check_redis_health() -> bool:
    """Check Redis connection health."""
    try:
        redis = get_redis()
        await redis.ping()
        return True
    except Exception as e:
        logger.error("Redis health check failed", error=str(e))
        return False


# Helper functions for specific cache types

async def get_schema_cache(key: str) -> Optional[Any]:
    """Get schema-related cache (1 hour TTL)."""
    cache_key = f"schema:{key}"
    return await get_cached(cache_key)


async def set_schema_cache(key: str, value: Any) -> bool:
    """Set schema-related cache (1 hour TTL)."""
    cache_key = f"schema:{key}"
    return await set_cached(cache_key, value, ttl=3600)


async def get_query_cache(sql: str) -> Optional[Any]:
    """Get query result cache."""
    # Use SQL hash as key
    import hashlib
    cache_key = f"query:{hashlib.sha256(sql.encode()).hexdigest()}"
    return await get_cached(cache_key)


async def set_query_cache(sql: str, value: Any) -> bool:
    """Set query result cache (5 minutes TTL)."""
    import hashlib
    cache_key = f"query:{hashlib.sha256(sql.encode()).hexdigest()}"
    return await set_cached(cache_key, value, ttl=300)


async def get_user_roles_cache(username: str) -> Optional[list]:
    """Get user roles cache."""
    cache_key = f"user_roles:{username}"
    return await get_cached(cache_key)


async def set_user_roles_cache(username: str, roles: list) -> bool:
    """Set user roles cache (5 minutes TTL)."""
    cache_key = f"user_roles:{username}"
    return await set_cached(cache_key, roles, ttl=300)


async def get_permission_cache(username: str, table_name: str) -> Optional[bool]:
    """Get permission cache."""
    cache_key = f"permission:{username}:{table_name}"
    return await get_cached(cache_key)


async def set_permission_cache(username: str, table_name: str, allowed: bool) -> bool:
    """Set permission cache (5 minutes TTL)."""
    cache_key = f"permission:{username}:{table_name}"
    return await set_cached(cache_key, allowed, ttl=300)
