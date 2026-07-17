"""Schema exploration tools for LangChain agent."""
from typing import List, Dict, Any, Optional
from langchain.tools import Tool
import structlog

from app.database.executor import execute_query
from app.cache.redis_cache import get_schema_cache, set_schema_cache
from app.validators.sql_validator import sanitize_table_name, sanitize_column_name

logger = structlog.get_logger()


async def list_tables_impl() -> List[str]:
    """
    Get list of all non-empty tables in the database. Tables with no rows
    are excluded — there's nothing for the agent to query, explore, or
    describe there, so they'd only ever be noise in table selection.

    Returns:
        List of table names
    """
    # Check cache
    cached = await get_schema_cache("all_tables")
    if cached:
        return cached

    logger.info("Fetching table list from database")

    query = """
    SELECT TABLE_NAME
    FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_TYPE = 'BASE TABLE'
    AND TABLE_ROWS > 0
    ORDER BY TABLE_NAME
    """

    results = await execute_query(query)
    tables = [row["TABLE_NAME"] for row in results]

    # Cache results
    await set_schema_cache("all_tables", tables)

    logger.info("Table list retrieved", count=len(tables))
    return tables


async def describe_table_impl(table_name: str) -> List[Dict[str, Any]]:
    """
    Get column details for a table.

    Args:
        table_name: Name of the table

    Returns:
        List of column information dictionaries
    """
    table_name = sanitize_table_name(table_name)

    # Check cache
    cache_key = f"table_schema:{table_name}"
    cached = await get_schema_cache(cache_key)
    if cached:
        return cached

    logger.info("Fetching table schema", table=table_name)

    query = """
    SELECT
        COLUMN_NAME as name,
        DATA_TYPE as type,
        IS_NULLABLE as nullable,
        COLUMN_KEY as key_type,
        COLUMN_DEFAULT as default_value,
        COLUMN_COMMENT as comment
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = :table_name
    ORDER BY ORDINAL_POSITION
    """

    results = await execute_query(query, {"table_name": table_name})

    columns = []
    for row in results:
        columns.append({
            "name": row["name"],
            "type": row["type"],
            "nullable": row["nullable"] == "YES",
            "key": row["key_type"],
            "default": row["default_value"],
            "comment": row["comment"]
        })

    # Cache results
    await set_schema_cache(cache_key, columns)

    logger.info("Table schema retrieved", table=table_name, column_count=len(columns))
    return columns


async def search_columns_impl(keyword: str) -> List[Dict[str, str]]:
    """
    Search for columns by name or comment across all tables.

    Args:
        keyword: Search keyword

    Returns:
        List of matching columns with table names
    """
    logger.info("Searching columns", keyword=keyword)

    query = """
    SELECT
        TABLE_NAME as table_name,
        COLUMN_NAME as column_name,
        DATA_TYPE as data_type,
        COLUMN_COMMENT as comment
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
    AND (
        COLUMN_NAME LIKE :keyword
        OR COLUMN_COMMENT LIKE :keyword
    )
    ORDER BY TABLE_NAME, COLUMN_NAME
    LIMIT 100
    """

    keyword_pattern = f"%{keyword}%"
    results = await execute_query(query, {"keyword": keyword_pattern})

    matches = []
    for row in results:
        matches.append({
            "table": row["table_name"],
            "column": row["column_name"],
            "type": row["data_type"],
            "comment": row["comment"] or ""
        })

    logger.info("Column search completed", keyword=keyword, matches=len(matches))
    return matches


async def get_relationships_impl(table_name: str) -> List[Dict[str, str]]:
    """
    Get relationships for a table.

    ERPNext/Frappe does not use database-level FOREIGN KEY constraints —
    relationships are modeled at the application level via "Link" and
    "Dynamic Link" fields, defined in `tabDocField` (standard fields) and
    `tabCustom Field` (custom fields). The `options` column holds the name
    of the referenced doctype, which maps to table `tab<options>`. Linked
    doctypes always reference the target table's `name` column (Frappe's
    primary key for every doctype).

    Args:
        table_name: Name of the table (e.g. "tabSales Invoice")

    Returns:
        List of relationships
    """
    table_name = sanitize_table_name(table_name)

    # Check cache
    cache_key = f"table_relationships:{table_name}"
    cached = await get_schema_cache(cache_key)
    if cached:
        return cached

    logger.info("Fetching table relationships", table=table_name)

    # Doctype name is the table name with the "tab" prefix stripped
    doctype = table_name[3:] if table_name.startswith("tab") else table_name

    query = """
    SELECT fieldname as column_name, options as options, fieldtype, 'standard' as source
    FROM `tabDocField`
    WHERE parent = :doctype
    AND fieldtype IN ('Link', 'Dynamic Link', 'Table')
    AND options IS NOT NULL AND options != ''

    UNION ALL

    SELECT fieldname as column_name, options as options, fieldtype, 'custom' as source
    FROM `tabCustom Field`
    WHERE dt = :doctype
    AND fieldtype IN ('Link', 'Dynamic Link','Table')
    AND options IS NOT NULL AND options != ''

    ORDER BY column_name
    """

    results = await execute_query(query, {"doctype": doctype})

    relationships = []
    for row in results:
        if row["fieldtype"] == "Dynamic Link":
            # For Dynamic Link fields, `options` holds the fieldname that
            # stores the target doctype at runtime, not a fixed doctype —
            # the target table can't be resolved statically.
            relationships.append({
                "column": row["column_name"],
                "references_table": f"(dynamic — see `{row['options']}` field)",
                "references_column": "name",
                "source": row["source"]
            })
        else:
            relationships.append({
                "column": row["column_name"],
                "references_table": f"tab{row['options']}",
                "references_column": "name",
                "source": row["source"]
            })

    # Cache results
    await set_schema_cache(cache_key, relationships)

    logger.info("Relationships retrieved", table=table_name, count=len(relationships))
    return relationships


async def get_reverse_relationships_impl(table_name: str) -> List[Dict[str, str]]:
    """
    Get relationships that point INTO this table (i.e. other doctypes that
    have a Link/Dynamic Link field referencing this one).

    This is the mirror of get_relationships_impl, which only finds links
    FROM this table outward. Real join paths often require both directions —
    e.g. a custom table like "Three Month General Evaluation" links TO
    "Employee" via its own `employee_id` field (forward, from Employee's
    perspective this is a reverse link), so finding a join path FROM
    Employee requires looking at who links to it, not just who it links to.

    Args:
        table_name: Name of the table (e.g. "tabEmployee")

    Returns:
        List of relationships pointing into this table
    """
    table_name = sanitize_table_name(table_name)

    cache_key = f"table_reverse_relationships:{table_name}"
    cached = await get_schema_cache(cache_key)
    if cached:
        return cached

    logger.info("Fetching reverse table relationships", table=table_name)

    doctype = table_name[3:] if table_name.startswith("tab") else table_name

    query = """
    SELECT parent as source_doctype, fieldname as column_name, fieldtype, 'standard' as source
    FROM `tabDocField`
    WHERE options = :doctype
    AND fieldtype IN ('Link', 'Dynamic Link')

    UNION ALL

    SELECT dt as source_doctype, fieldname as column_name, fieldtype, 'custom' as source
    FROM `tabCustom Field`
    WHERE options = :doctype
    AND fieldtype IN ('Link', 'Dynamic Link')

    ORDER BY source_doctype
    """

    results = await execute_query(query, {"doctype": doctype})

    relationships = []
    for row in results:
        if row["fieldtype"] == "Dynamic Link":
            # Can't resolve statically — options on the source side is a
            # fieldname holding the target doctype at runtime, not this
            # table specifically, so this match may be a false positive.
            continue
        relationships.append({
            "column": row["column_name"],
            "from_table": f"tab{row['source_doctype']}",
            "references_column": "name",
            "source": row["source"]
        })

    await set_schema_cache(cache_key, relationships)

    logger.info("Reverse relationships retrieved", table=table_name, count=len(relationships))
    return relationships


async def sample_rows_impl(table_name: str, limit: int = 5) -> List[Dict[str, Any]]:
    """
    Get sample rows from a table.

    Args:
        table_name: Name of the table
        limit: Number of rows to return (max 10)

    Returns:
        List of sample rows
    """
    table_name = sanitize_table_name(table_name)
    limit = min(limit, 10)  # Cap at 10 rows

    logger.info("Fetching sample rows", table=table_name, limit=limit)

    query = f"SELECT * FROM `{table_name}` LIMIT :limit"
    results = await execute_query(query, {"limit": limit})

    logger.info("Sample rows retrieved", table=table_name, count=len(results))
    return results


async def recent_sample_rows_impl(table_name: str, limit: int = 5) -> List[Dict[str, Any]]:
    """
    Get the most recently created/modified rows from a table — used to
    auto-draft a table description from real, representative data instead of
    whatever rows happen to be first (sample_rows_impl has no ordering).

    Args:
        table_name: Name of the table
        limit: Number of rows to return (max 10)

    Returns:
        List of recent rows
    """
    table_name = sanitize_table_name(table_name)
    limit = min(limit, 10)

    columns = await describe_table_impl(table_name)
    column_names = {c["name"] for c in columns}

    # ERPNext doctype tables almost always have these; prefer whichever
    # exists so "recent" actually means recent, falling back to an
    # unordered sample for tables that have neither (e.g. child/report tables).
    order_column = next((c for c in ("modified", "creation") if c in column_names), None)

    if order_column:
        order_column = sanitize_column_name(order_column)
        query = f"SELECT * FROM `{table_name}` ORDER BY `{order_column}` DESC LIMIT :limit"
    else:
        query = f"SELECT * FROM `{table_name}` LIMIT :limit"

    results = await execute_query(query, {"limit": limit})

    logger.info("Recent sample rows retrieved", table=table_name, count=len(results))
    return results


async def get_table_row_counts_impl() -> Dict[str, int]:
    """
    Get an approximate row count for every table in one query — used to
    decide whether a table is empty (INFORMATION_SCHEMA.TABLE_ROWS is an
    InnoDB estimate, not exact, but that's fine for an empty-vs-not check).

    Returns:
        Dict mapping table name to estimated row count
    """
    cached = await get_schema_cache("table_row_counts")
    if cached:
        return cached

    logger.info("Fetching table row counts")

    query = """
    SELECT TABLE_NAME as table_name, TABLE_ROWS as row_count
    FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_TYPE = 'BASE TABLE'
    """

    results = await execute_query(query)
    counts = {row["table_name"]: int(row["row_count"] or 0) for row in results}

    await set_schema_cache("table_row_counts", counts)

    logger.info("Table row counts retrieved", count=len(counts))
    return counts


async def get_columns_with_data_impl(table_name: str) -> set:
    """
    Get the subset of a table's columns that have at least one non-NULL
    value — used to drop entirely-empty columns from what's shown to the
    LLM, since a column with no data is just noise for planning/SQL
    generation. One COUNT(col) per column, in a single query per table.

    Note: this only catches all-NULL columns, not columns that are
    non-NULL but always an empty string — same "good enough" heuristic
    tradeoff as get_table_row_counts_impl.

    Args:
        table_name: Name of the table

    Returns:
        Set of column names that have at least one non-NULL value
    """
    table_name = sanitize_table_name(table_name)

    cache_key = f"table_columns_with_data:{table_name}"
    cached = await get_schema_cache(cache_key)
    if cached is not None:
        return set(cached)

    columns = await describe_table_impl(table_name)
    if not columns:
        return set()

    column_names = [sanitize_column_name(c["name"]) for c in columns]
    select_parts = ", ".join(f"COUNT(`{c}`) as `{c}`" for c in column_names)

    query = f"SELECT {select_parts} FROM `{table_name}`"
    results = await execute_query(query)

    if not results:
        return set()

    row = results[0]
    columns_with_data = {c for c in column_names if (row.get(c) or 0) > 0}

    await set_schema_cache(cache_key, list(columns_with_data))

    logger.info(
        "Columns-with-data computed",
        table=table_name,
        total_columns=len(column_names),
        with_data=len(columns_with_data)
    )
    return columns_with_data


# Column names containing any of these (case-insensitive) are treated as
# likely categorical/enum-like fields worth grounding with real values —
# without this, the LLM has to guess plausible-sounding values (e.g. a
# hallucinated status like "Open") instead of using what's actually there.
CATEGORICAL_COLUMN_NAME_HINTS = ["status", "type", "state", "priority", "category", "gender", "salutation"]
MAX_CATEGORICAL_VALUES = 15


async def get_categorical_column_values_impl(
    table_name: str, columns: List[Dict[str, Any]]
) -> Dict[str, List[str]]:
    """
    For likely-categorical string columns (name matches a hint like
    `status`/`type`), fetch their actual distinct values from the table —
    grounds the LLM in real data instead of it inventing a plausible-looking
    value that doesn't exist (e.g. filtering on `status = 'Open'` when the
    real values are Draft/Submitted/Paid/Overdue/...).

    Only returns values for columns with few enough distinct values to
    usefully ground the LLM — skips high-cardinality columns that happen to
    match a name hint but aren't actually a small fixed set (e.g. a
    free-text field).

    Args:
        table_name: Name of the table
        columns: Column info as returned by describe_table_impl (reused,
            not re-fetched, since callers already have it)

    Returns:
        Dict mapping column name to its distinct values (only for columns
        that qualified)
    """
    table_name = sanitize_table_name(table_name)

    candidates = [
        col for col in columns
        if col["type"] in ("varchar", "char")
        and any(hint in col["name"].lower() for hint in CATEGORICAL_COLUMN_NAME_HINTS)
    ]
    if not candidates:
        return {}

    cache_key = f"table_categorical_values:{table_name}"
    cached = await get_schema_cache(cache_key)
    if cached is not None:
        return cached

    values_by_column: Dict[str, List[str]] = {}

    for col in candidates:
        column_name = sanitize_column_name(col["name"])
        query = (
            f"SELECT DISTINCT `{column_name}` AS value FROM `{table_name}` "
            f"WHERE `{column_name}` IS NOT NULL AND `{column_name}` != '' "
            f"LIMIT {MAX_CATEGORICAL_VALUES + 1}"
        )
        results = await execute_query(query)
        distinct_values = [str(row["value"]) for row in results]

        # More than the cap means this isn't really a small fixed enum —
        # leave it out rather than dumping a huge, unhelpful value list.
        if 0 < len(distinct_values) <= MAX_CATEGORICAL_VALUES:
            values_by_column[col["name"]] = distinct_values

    await set_schema_cache(cache_key, values_by_column)

    logger.info(
        "Categorical column values retrieved",
        table=table_name,
        columns=list(values_by_column.keys())
    )
    return values_by_column


async def get_indexes_impl(table_name: str) -> List[Dict[str, Any]]:
    """
    Get indexes for a table.

    Args:
        table_name: Name of the table

    Returns:
        List of index information
    """
    table_name = sanitize_table_name(table_name)

    # Check cache
    cache_key = f"table_indexes:{table_name}"
    cached = await get_schema_cache(cache_key)
    if cached:
        return cached

    logger.info("Fetching table indexes", table=table_name)

    query = """
    SELECT
        INDEX_NAME as index_name,
        COLUMN_NAME as column_name,
        NON_UNIQUE as non_unique,
        SEQ_IN_INDEX as sequence,
        INDEX_TYPE as index_type
    FROM INFORMATION_SCHEMA.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = :table_name
    ORDER BY INDEX_NAME, SEQ_IN_INDEX
    """

    results = await execute_query(query, {"table_name": table_name})

    indexes = []
    for row in results:
        indexes.append({
            "name": row["index_name"],
            "column": row["column_name"],
            "unique": row["non_unique"] == 0,
            "sequence": row["sequence"],
            "type": row["index_type"]
        })

    # Cache results
    await set_schema_cache(cache_key, indexes)

    logger.info("Indexes retrieved", table=table_name, count=len(indexes))
    return indexes


# Wrapper functions for LangChain tools (synchronous)
def list_tables_wrapper(input_text: str = "") -> str:
    """List all tables - wrapper for LangChain."""
    import asyncio
    tables = asyncio.run(list_tables_impl())
    return "\n".join(tables)


def describe_table_wrapper(table_name: str) -> str:
    """Describe table schema - wrapper for LangChain."""
    import asyncio
    columns = asyncio.run(describe_table_impl(table_name))

    result = f"Table: {table_name}\n\nColumns:\n"
    for col in columns:
        result += f"- {col['name']} ({col['type']})"
        if col['key'] == 'PRI':
            result += " PRIMARY KEY"
        elif col['key'] == 'UNI':
            result += " UNIQUE"
        if not col['nullable']:
            result += " NOT NULL"
        if col['comment']:
            result += f" -- {col['comment']}"
        result += "\n"

    return result


def search_columns_wrapper(keyword: str) -> str:
    """Search columns by keyword - wrapper for LangChain."""
    import asyncio
    matches = asyncio.run(search_columns_impl(keyword))

    if not matches:
        return f"No columns found matching '{keyword}'"

    result = f"Columns matching '{keyword}':\n\n"
    for match in matches:
        result += f"- {match['table']}.{match['column']} ({match['type']})"
        if match['comment']:
            result += f" -- {match['comment']}"
        result += "\n"

    return result


def get_relationships_wrapper(table_name: str) -> str:
    """Get table relationships - wrapper for LangChain."""
    import asyncio
    relationships = asyncio.run(get_relationships_impl(table_name))

    if not relationships:
        return f"No foreign key relationships found for table '{table_name}'"

    result = f"Relationships for {table_name}:\n\n"
    for rel in relationships:
        result += f"- {rel['column']} -> {rel['references_table']}.{rel['references_column']}\n"

    return result


def sample_rows_wrapper(table_name: str) -> str:
    """Get sample rows - wrapper for LangChain."""
    import asyncio
    rows = asyncio.run(sample_rows_impl(table_name, limit=5))

    if not rows:
        return f"No data found in table '{table_name}'"

    result = f"Sample rows from {table_name}:\n\n"
    import json
    result += json.dumps(rows, indent=2, default=str)

    return result


def get_indexes_wrapper(table_name: str) -> str:
    """Get table indexes - wrapper for LangChain."""
    import asyncio
    indexes = asyncio.run(get_indexes_impl(table_name))

    if not indexes:
        return f"No indexes found for table '{table_name}'"

    result = f"Indexes for {table_name}:\n\n"

    # Group by index name
    index_dict = {}
    for idx in indexes:
        name = idx['name']
        if name not in index_dict:
            index_dict[name] = {
                'columns': [],
                'unique': idx['unique'],
                'type': idx['type']
            }
        index_dict[name]['columns'].append(idx['column'])

    for name, info in index_dict.items():
        result += f"- {name}: {', '.join(info['columns'])}"
        if info['unique']:
            result += " (UNIQUE)"
        result += f" [{info['type']}]\n"

    return result


# Create LangChain tools
def create_schema_tools() -> List[Tool]:
    """Create list of schema exploration tools for LangChain."""
    return [
        Tool(
            name="list_tables",
            func=list_tables_wrapper,
            description="List all tables in the database. Use this to discover available tables."
        ),
        Tool(
            name="describe_table",
            func=describe_table_wrapper,
            description="Get detailed schema information for a specific table including columns, types, and constraints. Input should be the table name."
        ),
        Tool(
            name="search_columns",
            func=search_columns_wrapper,
            description="Search for columns by name or comment across all tables. Input should be the search keyword."
        ),
        Tool(
            name="get_relationships",
            func=get_relationships_wrapper,
            description="Get foreign key relationships for a table. Input should be the table name."
        ),
        Tool(
            name="sample_rows",
            func=sample_rows_wrapper,
            description="Get sample rows from a table to understand the data format. Input should be the table name."
        ),
        Tool(
            name="get_indexes",
            func=get_indexes_wrapper,
            description="Get index information for a table to understand query optimization. Input should be the table name."
        )
    ]
