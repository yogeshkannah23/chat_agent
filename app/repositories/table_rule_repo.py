"""Repository for admin-authored table rules — SQLite is the source of truth.

Every write is a new version row (append-only), same pattern as
table_description_repo.py, so past rules remain visible via get_history()
even after an edit.
"""
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
from sqlalchemy import select, func, desc, and_
import structlog

from app.database.metadata_db import get_metadata_engine, table_rules

logger = structlog.get_logger()


def _row_to_dict(row) -> Dict[str, Any]:
    return {
        "table_name": row.table_name,
        "rules": row.rules,
        "version": row.version,
        "updated_by": row.updated_by,
        "updated_at": row.updated_at,
    }


def get_current_rules(table_name: str) -> Optional[Dict[str, Any]]:
    """Get the latest version of a table's rules, or None if never set."""
    engine = get_metadata_engine()

    query = (
        select(table_rules)
        .where(table_rules.c.table_name == table_name)
        .order_by(desc(table_rules.c.version))
        .limit(1)
    )

    with engine.connect() as conn:
        row = conn.execute(query).first()

    return _row_to_dict(row) if row else None


def list_current_rules() -> List[Dict[str, Any]]:
    """Get the latest version of every table's rules."""
    engine = get_metadata_engine()

    latest_versions = (
        select(
            table_rules.c.table_name,
            func.max(table_rules.c.version).label("max_version"),
        )
        .group_by(table_rules.c.table_name)
        .subquery()
    )

    query = select(table_rules).join(
        latest_versions,
        and_(
            table_rules.c.table_name == latest_versions.c.table_name,
            table_rules.c.version == latest_versions.c.max_version,
        ),
    ).order_by(table_rules.c.table_name)

    with engine.connect() as conn:
        rows = conn.execute(query).fetchall()

    return [_row_to_dict(r) for r in rows]


def get_history(table_name: str) -> List[Dict[str, Any]]:
    """Get every version of a table's rules, newest first."""
    engine = get_metadata_engine()

    query = (
        select(table_rules)
        .where(table_rules.c.table_name == table_name)
        .order_by(desc(table_rules.c.version))
    )

    with engine.connect() as conn:
        rows = conn.execute(query).fetchall()

    return [_row_to_dict(r) for r in rows]


def upsert_rules(table_name: str, rules: str, updated_by: Optional[str]) -> Dict[str, Any]:
    """Insert the next version of a table's rules and return the new row."""
    engine = get_metadata_engine()

    with engine.begin() as conn:
        current_version = conn.execute(
            select(func.max(table_rules.c.version)).where(
                table_rules.c.table_name == table_name
            )
        ).scalar()

        next_version = (current_version or 0) + 1
        now = datetime.now(timezone.utc)

        conn.execute(
            table_rules.insert().values(
                table_name=table_name,
                rules=rules,
                version=next_version,
                updated_by=updated_by,
                updated_at=now,
            )
        )

    logger.info("Table rules upserted", table=table_name, version=next_version)

    return {
        "table_name": table_name,
        "rules": rules,
        "version": next_version,
        "updated_by": updated_by,
        "updated_at": now,
    }
