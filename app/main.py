"""FastAPI application entry point."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import structlog

from app.config import settings
from app.api.routes import router
from app.database.connection import init_db, close_db
from app.database.metadata_db import init_metadata_db, close_metadata_db
from app.cache.redis_cache import init_redis, close_redis
from app.vectorstore.qdrant_client import ensure_collection, collection_point_count
from app.services.table_description_service import reindex_all
from app.vectorstore.query_example_vectors import (
    ensure_examples_collection,
    examples_collection_point_count,
)
from app.services.query_example_service import reindex_all as reindex_examples

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    logger.info("Starting ERPNext AI Reporting Server")

    try:
        await init_db()
        logger.info("Database initialized")
    except Exception as e:
        logger.error("Failed to initialize database", error=str(e))
        raise

    try:
        await init_redis()
        logger.info("Redis initialized")
    except Exception as e:
        logger.error("Failed to initialize Redis", error=str(e))
        raise

    try:
        await init_metadata_db()
        logger.info("Metadata database initialized")
    except Exception as e:
        logger.error("Failed to initialize metadata database", error=str(e))
        raise

    try:
        await ensure_collection()
        # Safety net: if descriptions already exist in the metadata DB but
        # the Qdrant collection is empty (fresh Qdrant volume, or first run
        # after this feature was added), rebuild the index from the source
        # of truth instead of leaving table selection with nothing to search.
        if await collection_point_count() == 0:
            reindexed = await reindex_all()
            if reindexed:
                logger.info("Backfilled Qdrant from metadata database", count=reindexed)
        logger.info("Qdrant initialized")
    except Exception as e:
        # Non-fatal: table selection falls back to the full table list when
        # vector search is unavailable, so don't block startup on this.
        logger.error("Failed to initialize Qdrant", error=str(e))

    try:
        await ensure_examples_collection()
        # Same backfill safety net as table descriptions above, for the
        # query-examples collection.
        if await examples_collection_point_count() == 0:
            reindexed = await reindex_examples()
            if reindexed:
                logger.info("Backfilled query-examples Qdrant from metadata database", count=reindexed)
    except Exception as e:
        # Non-fatal: SQL generation falls back to the static SQL_EXAMPLES
        # when this is unavailable, so don't block startup on this.
        logger.error("Failed to initialize query-examples Qdrant collection", error=str(e))

    logger.info("Server startup complete")

    yield

    # Shutdown
    logger.info("Shutting down ERPNext AI Reporting Server")

    try:
        await close_db()
        logger.info("Database closed")
    except Exception as e:
        logger.error("Error closing database", error=str(e))

    try:
        await close_redis()
        logger.info("Redis closed")
    except Exception as e:
        logger.error("Error closing Redis", error=str(e))

    try:
        await close_metadata_db()
        logger.info("Metadata database closed")
    except Exception as e:
        logger.error("Error closing metadata database", error=str(e))

    logger.info("Server shutdown complete")


app = FastAPI(
    title="ERPNext AI Reporting API",
    description="AI-powered natural language querying for ERPNext databases",
    version="1.0.0",
    docs_url="/docs" if settings.enable_docs else None,
    redoc_url="/redoc" if settings.enable_docs else None,
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(router)


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "ERPNext AI Reporting API",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs" if settings.enable_docs else None
    }


@app.get("/health")
async def health():
    """Simple health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=True,
        log_level=settings.log_level.lower()
    )
