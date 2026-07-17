"""Connection pool + schema management for the app's own metadata SQLite DB.

This is a separate database from the read-only ERPNext MariaDB in
connection.py — it stores app-owned data (table descriptions) that we're
allowed to write to, unlike the ERPNext database.
"""
from typing import Optional
from pathlib import Path
from sqlalchemy import create_engine, text, MetaData, Table, Column, Integer, String, Text, DateTime, Boolean
from sqlalchemy.engine import Engine
import structlog

from app.config import settings

logger = structlog.get_logger()

_engine: Optional[Engine] = None

metadata = MetaData()

table_descriptions = Table(
    "table_descriptions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("table_name", String(255), nullable=False, index=True),
    Column("description", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("updated_by", String(255), nullable=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# Whether a table is included in vector search for table selection. Separate
# from table_descriptions on purpose — toggling this is a pure on/off switch
# for the vector index, not a content edit, so it doesn't need version
# history and never touches the description rows above.
table_vector_settings = Table(
    "table_vector_settings",
    metadata,
    Column("table_name", String(255), primary_key=True),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# Admin-authored rules for a table (e.g. "always filter by docstatus = 1"),
# sent to the planner so it applies them when deciding filters/joins for
# that table. Same append-only versioning as table_descriptions, kept as a
# separate table since rules are a distinct concept from the description.
table_rules = Table(
    "table_rules",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("table_name", String(255), nullable=False, index=True),
    Column("rules", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("updated_by", String(255), nullable=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# Admin-authored sample question/SQL pairs for a table, used as retrieved
# few-shot examples in SQL generation — the closest few to the user's actual
# question are pulled from Qdrant, the same pattern used for table
# selection. Plain CRUD rows, not versioned (unlike descriptions/rules
# above) since each example is its own independent record, not a single
# evolving value per table.
query_examples = Table(
    "query_examples",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("table_name", String(255), nullable=False, index=True),
    Column("question", Text, nullable=False),
    Column("sql", Text, nullable=False),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("updated_by", String(255), nullable=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


async def init_metadata_db() -> None:
    """Initialize the metadata Postgres connection pool and create tables."""
    global _engine

    logger.info(
        "Initializing metadata database connection",
        path=settings.metadata_db_path,
    )

    try:
        db_path = Path(settings.metadata_db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)

        _engine = create_engine(
            settings.metadata_database_url,
            connect_args={"check_same_thread": False},
            echo=False,
        )

        with _engine.connect() as conn:
            conn.execute(text("SELECT 1"))

        metadata.create_all(_engine)

        logger.info("Metadata database connection pool initialized successfully")

    except Exception as e:
        logger.error("Failed to initialize metadata database connection", error=str(e))
        raise


async def close_metadata_db() -> None:
    """Close the metadata Postgres connection pool."""
    global _engine

    if _engine:
        logger.info("Closing metadata database connection pool")
        _engine.dispose()
        _engine = None
        logger.info("Metadata database connection pool closed")


def get_metadata_engine() -> Engine:
    """Get the metadata database engine instance."""
    if _engine is None:
        raise RuntimeError("Metadata database not initialized. Call init_metadata_db() first.")
    return _engine
