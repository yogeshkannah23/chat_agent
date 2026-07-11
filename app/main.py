"""FastAPI application entry point."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import structlog

from app.config import settings
from app.api.routes import router
from app.database.connection import init_db, close_db
from app.cache.redis_cache import init_redis, close_redis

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
