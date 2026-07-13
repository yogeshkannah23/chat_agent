"""Repository for table descriptions — Postgres is the source of truth.

Every write is a new version row (append-only), so past descriptions remain
visible via get_history() even after an edit. The "current" description for
a table is simply the row with the highest version number.
"""
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
from sqlalchemy import select, func, desc, and_
import structlog

from app.database.metadata_db import get_metadata_engine, table_descriptions, table_vector_settings

logger = structlog.get_logger()


def _row_to_dict(row) -> Dict[str, Any]:
    return {
        "table_name": row.table_name,
        "description": row.description,
        "version": row.version,
        "updated_by": row.updated_by,
        "updated_at": row.updated_at,
    }


def get_current_description(table_name: str) -> Optional[Dict[str, Any]]:
    """Get the latest version of a table's description, or None if never set."""
    engine = get_metadata_engine()

    query = (
        select(table_descriptions)
        .where(table_descriptions.c.table_name == table_name)
        .order_by(desc(table_descriptions.c.version))
        .limit(1)
    )

    with engine.connect() as conn:
        row = conn.execute(query).first()

    return _row_to_dict(row) if row else None


def list_current_descriptions() -> List[Dict[str, Any]]:
    """Get the latest version of every table's description."""
    engine = get_metadata_engine()

    # SQLite has no DISTINCT ON, so find the max version per table_name first,
    # then join back to the full row — portable across SQLite/Postgres.
    latest_versions = (
        select(
            table_descriptions.c.table_name,
            func.max(table_descriptions.c.version).label("max_version"),
        )
        .group_by(table_descriptions.c.table_name)
        .subquery()
    )

    query = select(table_descriptions).join(
        latest_versions,
        and_(
            table_descriptions.c.table_name == latest_versions.c.table_name,
            table_descriptions.c.version == latest_versions.c.max_version,
        ),
    ).order_by(table_descriptions.c.table_name)

    with engine.connect() as conn:
        rows = conn.execute(query).fetchall()

    return [_row_to_dict(r) for r in rows]


def get_history(table_name: str) -> List[Dict[str, Any]]:
    """Get every version of a table's description, newest first."""
    engine = get_metadata_engine()

    query = (
        select(table_descriptions)
        .where(table_descriptions.c.table_name == table_name)
        .order_by(desc(table_descriptions.c.version))
    )

    with engine.connect() as conn:
        rows = conn.execute(query).fetchall()

    return [_row_to_dict(r) for r in rows]


def upsert_description(table_name: str, description: str, updated_by: Optional[str]) -> Dict[str, Any]:
    """Insert the next version of a table's description and return the new row."""
    engine = get_metadata_engine()

    with engine.begin() as conn:
        current_version = conn.execute(
            select(func.max(table_descriptions.c.version)).where(
                table_descriptions.c.table_name == table_name
            )
        ).scalar()

        next_version = (current_version or 0) + 1
        now = datetime.now(timezone.utc)

        conn.execute(
            table_descriptions.insert().values(
                table_name=table_name,
                description=description,
                version=next_version,
                updated_by=updated_by,
                updated_at=now,
            )
        )

    logger.info("Table description upserted", table=table_name, version=next_version)

    return {
        "table_name": table_name,
        "description": description,
        "version": next_version,
        "updated_by": updated_by,
        "updated_at": now,
    }


def get_enabled_map() -> Dict[str, bool]:
    """Get every table_name that has an explicit enabled/disabled setting.
    Tables absent from this map default to enabled (True)."""
    engine = get_metadata_engine()

    with engine.connect() as conn:
        rows = conn.execute(select(table_vector_settings)).fetchall()

    return {row.table_name: row.enabled for row in rows}


def is_enabled(table_name: str) -> bool:
    """Whether a table is included in vector search. Defaults to True —
    tables are opted out, not opted in."""
    engine = get_metadata_engine()

    query = select(table_vector_settings.c.enabled).where(
        table_vector_settings.c.table_name == table_name
    )

    with engine.connect() as conn:
        row = conn.execute(query).first()

    return True if row is None else bool(row.enabled)


def set_enabled(table_name: str, enabled: bool) -> None:
    """Set whether a table is included in vector search. This never touches
    table_descriptions — it's a pure on/off switch, not a content edit."""
    engine = get_metadata_engine()
    now = datetime.now(timezone.utc)

    with engine.begin() as conn:
        existing = conn.execute(
            select(table_vector_settings.c.table_name).where(
                table_vector_settings.c.table_name == table_name
            )
        ).first()

        if existing:
            conn.execute(
                table_vector_settings.update()
                .where(table_vector_settings.c.table_name == table_name)
                .values(enabled=enabled, updated_at=now)
            )
        else:
            conn.execute(
                table_vector_settings.insert().values(
                    table_name=table_name, enabled=enabled, updated_at=now
                )
            )

    logger.info("Table vector-search setting updated", table=table_name, enabled=enabled)
