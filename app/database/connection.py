"""Database connection pool management."""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool, QueuePool
from sqlalchemy import text
from typing import AsyncGenerator, Optional
import structlog
import asyncio

from app.config import settings

logger = structlog.get_logger()

# Global engine instance
_engine: Optional[AsyncEngine] = None
_async_session_maker: Optional[sessionmaker] = None


async def init_db() -> None:
    """Initialize database connection pool."""
    global _engine, _async_session_maker

    logger.info(
        "Initializing database connection",
        host=settings.mariadb_host,
        database=settings.mariadb_database,
        pool_size=settings.db_pool_size
    )

    try:
        # Note: asyncio driver for MySQL/MariaDB via aiomysql
        # Since we're using pymysql (sync), we'll use run_in_executor pattern
        # For true async, consider using aiomysql or asyncmy

        # For now, we'll use a sync approach with connection pooling
        from sqlalchemy import create_engine

        _engine = create_engine(
            settings.database_url,
            poolclass=QueuePool,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_pre_ping=True,  # Verify connections before using
            pool_recycle=3600,   # Recycle connections after 1 hour
            echo=False,
            connect_args={
                "connect_timeout": settings.query_timeout,
            }
        )

        # Test connection
        with _engine.connect() as conn:
            conn.execute(text("SELECT 1"))

        logger.info("Database connection pool initialized successfully")

    except Exception as e:
        logger.error("Failed to initialize database connection", error=str(e))
        raise


async def close_db() -> None:
    """Close database connection pool."""
    global _engine

    if _engine:
        logger.info("Closing database connection pool")
        _engine.dispose()
        _engine = None
        logger.info("Database connection pool closed")


def get_engine() -> AsyncEngine:
    """Get database engine instance."""
    if _engine is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _engine


async def get_connection():
    """Get database connection from pool."""
    engine = get_engine()

    # Retry logic with exponential backoff
    max_retries = 3
    retry_delay = 1

    for attempt in range(max_retries):
        try:
            conn = engine.connect()
            return conn
        except Exception as e:
            if attempt < max_retries - 1:
                logger.warning(
                    "Database connection attempt failed, retrying",
                    attempt=attempt + 1,
                    max_retries=max_retries,
                    error=str(e)
                )
                await asyncio.sleep(retry_delay)
                retry_delay *= 2  # Exponential backoff
            else:
                logger.error("Failed to get database connection after retries", error=str(e))
                raise


async def check_db_health() -> bool:
    """Check database connection health."""
    try:
        conn = await get_connection()
        with conn:
            result = conn.execute(text("SELECT 1"))
            return result.fetchone() is not None
    except Exception as e:
        logger.error("Database health check failed", error=str(e))
        return False
