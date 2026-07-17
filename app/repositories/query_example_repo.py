"""Repository for sample question/SQL few-shot examples — SQLite is the
source of truth. Plain CRUD, not versioned — each example is its own
independent record, edited or deleted in place, unlike table descriptions
and rules which track a version history.
"""
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
from sqlalchemy import select, desc
import structlog

from app.database.metadata_db import get_metadata_engine, query_examples

logger = structlog.get_logger()


def _row_to_dict(row) -> Dict[str, Any]:
    return {
        "id": row.id,
        "table_name": row.table_name,
        "question": row.question,
        "sql": row.sql,
        "enabled": row.enabled,
        "updated_by": row.updated_by,
        "updated_at": row.updated_at,
    }


def list_examples(table_name: Optional[str] = None) -> List[Dict[str, Any]]:
    """List examples, newest first — all of them, or just one table's."""
    engine = get_metadata_engine()

    query = select(query_examples).order_by(desc(query_examples.c.id))
    if table_name:
        query = query.where(query_examples.c.table_name == table_name)

    with engine.connect() as conn:
        rows = conn.execute(query).fetchall()

    return [_row_to_dict(r) for r in rows]


def get_example(example_id: int) -> Optional[Dict[str, Any]]:
    engine = get_metadata_engine()

    query = select(query_examples).where(query_examples.c.id == example_id)

    with engine.connect() as conn:
        row = conn.execute(query).first()

    return _row_to_dict(row) if row else None


def create_example(table_name: str, question: str, sql: str, updated_by: Optional[str]) -> Dict[str, Any]:
    engine = get_metadata_engine()
    now = datetime.now(timezone.utc)

    with engine.begin() as conn:
        result = conn.execute(
            query_examples.insert().values(
                table_name=table_name,
                question=question,
                sql=sql,
                enabled=True,
                updated_by=updated_by,
                updated_at=now,
            )
        )
        example_id = result.inserted_primary_key[0]

    logger.info("Query example created", table=table_name, example_id=example_id)

    return {
        "id": example_id,
        "table_name": table_name,
        "question": question,
        "sql": sql,
        "enabled": True,
        "updated_by": updated_by,
        "updated_at": now,
    }


def update_example(example_id: int, question: str, sql: str) -> Optional[Dict[str, Any]]:
    engine = get_metadata_engine()

    with engine.begin() as conn:
        conn.execute(
            query_examples.update()
            .where(query_examples.c.id == example_id)
            .values(question=question, sql=sql, updated_at=datetime.now(timezone.utc))
        )

    logger.info("Query example updated", example_id=example_id)
    return get_example(example_id)


def set_enabled(example_id: int, enabled: bool) -> Optional[Dict[str, Any]]:
    engine = get_metadata_engine()

    with engine.begin() as conn:
        conn.execute(
            query_examples.update()
            .where(query_examples.c.id == example_id)
            .values(enabled=enabled, updated_at=datetime.now(timezone.utc))
        )

    logger.info("Query example enabled-state updated", example_id=example_id, enabled=enabled)
    return get_example(example_id)


def delete_example(example_id: int) -> bool:
    engine = get_metadata_engine()

    with engine.begin() as conn:
        result = conn.execute(
            query_examples.delete().where(query_examples.c.id == example_id)
        )

    deleted = result.rowcount > 0
    logger.info("Query example deleted", example_id=example_id, deleted=deleted)
    return deleted
