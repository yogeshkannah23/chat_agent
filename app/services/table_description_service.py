"""Orchestrates table descriptions across the two stores.

SQLite (app/repositories/table_description_repo.py) is the source of truth —
it keeps full version history. Qdrant is a derived search index built from
the current description text; it can always be rebuilt from SQLite.

Whether a table is included in vector search is a separate on/off switch
(table_vector_settings) — disabling a table removes its point from Qdrant
but never touches its description history in SQLite.
"""
from typing import List, Dict, Any, Optional
from openai import AsyncOpenAI
import asyncio
import structlog

from app.config import settings
from app.repositories import table_description_repo, table_rule_repo, query_example_repo
from app.services.embeddings import embed_text
from app.tools.schema_explorer import describe_table_impl, recent_sample_rows_impl, get_table_row_counts_impl
from app.prompts.table_description import TABLE_DESCRIPTION_SYSTEM_PROMPT, get_table_description_prompt
from app.services.data_masker import mask_rows
from app.vectorstore.qdrant_client import (
    ensure_collection,
    collection_point_count,
    upsert_table_vector,
    delete_table_vector,
    search_tables as qdrant_search_tables,
)

logger = structlog.get_logger()

client = AsyncOpenAI(api_key=settings.openai_api_key)


def _effective_enabled(table_name: str, enabled_map: Dict[str, bool], row_counts: Dict[str, int]) -> bool:
    """Whether a table is included in vector search.

    An explicit on/off from table_vector_settings always wins. Absent that,
    a table with 0 rows defaults to disabled (nothing useful to select it
    for), and everything else defaults to enabled.
    """
    if table_name in enabled_map:
        return enabled_map[table_name]
    return row_counts.get(table_name, 0) > 0


async def set_description(table_name: str, description: str, updated_by: Optional[str]) -> Dict[str, Any]:
    """Record a new version of a table's description and update its vector.

    The SQLite write always happens first and is authoritative — if the
    Qdrant upsert below fails, the description is still saved and can be
    picked up by a later reindex_all() call.
    """
    row = table_description_repo.upsert_description(table_name, description, updated_by)

    enabled_map = table_description_repo.get_enabled_map()
    row_counts = await get_table_row_counts_impl()
    row["enabled"] = _effective_enabled(table_name, enabled_map, row_counts)

    if not row["enabled"]:
        # Table is excluded from vector search — leave it out of Qdrant
        # until it's re-enabled, even though the description was updated.
        return row

    try:
        embedding = await embed_text(f"{table_name}: {description}")
        await ensure_collection()
        await upsert_table_vector(table_name, description, embedding)
    except Exception as e:
        logger.warning(
            "Failed to update Qdrant vector for table description; "
            "SQLite record is saved and can be reindexed later",
            table=table_name,
            error=str(e)
        )

    return row


async def set_enabled(table_name: str, enabled: bool) -> None:
    """Toggle whether a table participates in vector search. Never touches
    the description history in SQLite — only adds/removes the Qdrant point."""
    table_description_repo.set_enabled(table_name, enabled)

    if not enabled:
        try:
            await ensure_collection()
            await delete_table_vector(table_name)
        except Exception as e:
            logger.warning("Failed to remove table vector", table=table_name, error=str(e))
        return

    current = table_description_repo.get_current_description(table_name)
    if not current:
        return  # nothing to embed yet — will be indexed once a description is set

    try:
        embedding = await embed_text(f"{table_name}: {current['description']}")
        await ensure_collection()
        await upsert_table_vector(table_name, current["description"], embedding)
    except Exception as e:
        logger.warning("Failed to re-add table vector", table=table_name, error=str(e))


MAX_PAGE_SIZE = 100


async def get_matching_tables(
    all_tables: List[str],
    enabled_filter: Optional[bool] = None,
    search: Optional[str] = None
) -> List[str]:
    """Resolve which real tables match the current filter/search — shared by
    list_descriptions (for pagination) and the bulk enable/disable action
    (so "select all" acts on exactly what's currently being viewed)."""
    enabled_map = table_description_repo.get_enabled_map()
    row_counts = await get_table_row_counts_impl()

    matching = sorted(all_tables)
    if search:
        needle = search.lower()
        matching = [t for t in matching if needle in t.lower()]
    if enabled_filter is not None:
        matching = [t for t in matching if _effective_enabled(t, enabled_map, row_counts) == enabled_filter]

    return matching


async def list_descriptions(
    all_tables: List[str],
    offset: int = 0,
    limit: int = MAX_PAGE_SIZE,
    enabled_filter: Optional[bool] = None,
    search: Optional[str] = None
) -> Dict[str, Any]:
    """Paginated merge of the real table list with whatever descriptions
    currently exist. Tables are sorted alphabetically so paging is stable.
    enabled_filter/search narrow which tables are paginated over; the
    enabled/disabled dashboard counts always reflect ALL tables regardless
    of the active filter, so the tiles stay a stable reference point."""
    limit = min(limit, MAX_PAGE_SIZE)

    matching_tables = await get_matching_tables(all_tables, enabled_filter, search)
    total = len(matching_tables)
    page_tables = matching_tables[offset:offset + limit]

    current = {d["table_name"]: d for d in table_description_repo.list_current_descriptions()}
    current_rules = {r["table_name"]: r for r in table_rule_repo.list_current_rules()}
    enabled_map = table_description_repo.get_enabled_map()
    row_counts = await get_table_row_counts_impl()

    example_counts: Dict[str, int] = {}
    for ex in query_example_repo.list_examples():
        example_counts[ex["table_name"]] = example_counts.get(ex["table_name"], 0) + 1

    items = [
        {
            "table_name": table,
            "description": current.get(table, {}).get("description"),
            "version": current.get(table, {}).get("version"),
            "updated_by": current.get(table, {}).get("updated_by"),
            "updated_at": current.get(table, {}).get("updated_at"),
            "enabled": _effective_enabled(table, enabled_map, row_counts),
            "row_count": row_counts.get(table, 0),
            "rules": current_rules.get(table, {}).get("rules"),
            "rules_version": current_rules.get(table, {}).get("version"),
            "example_count": example_counts.get(table, 0),
        }
        for table in page_tables
    ]

    # Toggle-state dashboard: counted across ALL tables, unaffected by the
    # active filter/search — how many are actually included vs excluded.
    enabled_count = sum(1 for t in all_tables if _effective_enabled(t, enabled_map, row_counts))
    disabled_count = len(all_tables) - enabled_count

    return {
        "items": items,
        "total": total,
        "offset": offset,
        "limit": limit,
        "enabled_count": enabled_count,
        "disabled_count": disabled_count,
    }


async def set_enabled_bulk(table_names: List[str], enabled: bool, concurrency: int = 8) -> int:
    """Enable/disable many tables at once (bounded concurrency — enabling
    re-embeds each table that has a description, so this can mean one
    OpenAI call per table; disabling is just a Qdrant delete per table).

    Returns the number of tables updated.
    """
    semaphore = asyncio.Semaphore(concurrency)

    async def _set_one(table_name: str) -> None:
        async with semaphore:
            await set_enabled(table_name, enabled)

    await asyncio.gather(*(_set_one(t) for t in table_names))
    logger.info("Bulk enabled-state update complete", count=len(table_names), enabled=enabled)
    return len(table_names)


def get_history(table_name: str) -> List[Dict[str, Any]]:
    return table_description_repo.get_history(table_name)


async def generate_description(table_name: str) -> str:
    """Auto-draft a description from the table's columns and its 5 most
    recent rows. Returned for review — does not save anything."""
    columns = await describe_table_impl(table_name)
    sample_rows = mask_rows(await recent_sample_rows_impl(table_name, limit=5))

    response = await client.chat.completions.create(
        model=settings.openai_model,
        messages=[
            {"role": "system", "content": TABLE_DESCRIPTION_SYSTEM_PROMPT},
            {"role": "user", "content": get_table_description_prompt(table_name, columns, sample_rows)}
        ],
        temperature=0.3,
        max_tokens=200
    )

    return response.choices[0].message.content.strip()


async def search_similar_tables(question: str, limit: int = 15) -> List[Dict[str, Any]]:
    """Vector-search candidate tables for a question. Returns [] on any failure
    or if no descriptions have been indexed yet — callers should fall back to
    the full table list in that case."""
    try:
        await ensure_collection()
        if await collection_point_count() == 0:
            return []
        embedding = await embed_text(question)
        return await qdrant_search_tables(embedding, limit=limit)
    except Exception as e:
        logger.warning("Vector search for candidate tables failed, falling back", error=str(e))
        return []


async def reindex_all() -> int:
    """Rebuild the Qdrant index from SQLite (the source of truth), skipping
    tables that have been explicitly excluded from vector search. Returns the
    number of tables reindexed. Used as a startup safety net when the Qdrant
    collection is empty but descriptions already exist in SQLite."""
    await ensure_collection()
    descriptions = table_description_repo.list_current_descriptions()
    enabled_map = table_description_repo.get_enabled_map()
    row_counts = await get_table_row_counts_impl()

    count = 0
    for row in descriptions:
        if not _effective_enabled(row["table_name"], enabled_map, row_counts):
            continue
        embedding = await embed_text(f"{row['table_name']}: {row['description']}")
        await upsert_table_vector(row["table_name"], row["description"], embedding)
        count += 1

    logger.info("Reindexed table descriptions into Qdrant", count=count)
    return count
