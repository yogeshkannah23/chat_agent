"""SQL query validation for safety."""
import re
from typing import Tuple, Optional
import structlog

logger = structlog.get_logger()


class SQLValidationError(Exception):
    """SQL validation error exception."""
    pass


# Allowed SQL statement types
ALLOWED_STATEMENTS = {"SELECT", "WITH", "EXPLAIN"}

# Blocked SQL statement types
BLOCKED_STATEMENTS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "GRANT", "REVOKE", "SET", "USE", "CALL", "EXECUTE", "PREPARE",
    "DEALLOCATE", "RENAME", "REPLACE", "LOAD", "IMPORT", "EXPORT"
}

# Blocked SQL functions
BLOCKED_FUNCTIONS = {
    "SLEEP", "BENCHMARK", "LOAD_FILE", "INTO OUTFILE", "INTO DUMPFILE",
    "SYSTEM", "EXEC", "EXECUTE", "CALL"
}

# Maximum query length
MAX_QUERY_LENGTH = 5000


def remove_sql_comments(sql: str) -> str:
    """
    Remove SQL comments from query.

    Args:
        sql: SQL query string

    Returns:
        SQL query with comments removed
    """
    # Remove single-line comments (-- and #)
    sql = re.sub(r'--[^\n]*', '', sql)
    sql = re.sub(r'#[^\n]*', '', sql)

    # Remove multi-line comments (/* */)
    sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)

    return sql


def validate_sql_syntax(sql: str) -> Tuple[bool, Optional[str]]:
    """
    Validate SQL query syntax and safety.

    Args:
        sql: SQL query string

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not sql or not sql.strip():
        return False, "Empty SQL query"

    # Check query length
    if len(sql) > MAX_QUERY_LENGTH:
        return False, f"Query exceeds maximum length of {MAX_QUERY_LENGTH} characters"

    # Remove comments to prevent comment-based injection
    clean_sql = remove_sql_comments(sql)

    # Check for multiple statements (semicolon-separated)
    statements = [s.strip() for s in clean_sql.split(';') if s.strip()]
    if len(statements) > 1:
        return False, "Multiple statements not allowed"

    # Get the SQL statement
    sql_upper = clean_sql.strip().upper()

    # Check if statement starts with allowed keyword
    starts_with_allowed = any(
        sql_upper.startswith(stmt) for stmt in ALLOWED_STATEMENTS
    )

    if not starts_with_allowed:
        return False, f"Only {', '.join(ALLOWED_STATEMENTS)} statements are allowed"

    # Check for blocked statements anywhere in query
    for blocked in BLOCKED_STATEMENTS:
        # Use word boundary to avoid false positives (e.g., "SELECT" containing "ELECT")
        pattern = r'\b' + re.escape(blocked) + r'\b'
        if re.search(pattern, sql_upper):
            return False, f"Blocked statement detected: {blocked}"

    # Check for blocked functions
    for blocked_func in BLOCKED_FUNCTIONS:
        pattern = r'\b' + re.escape(blocked_func) + r'\b'
        if re.search(pattern, sql_upper):
            return False, f"Blocked function detected: {blocked_func}"

    # Check for INTO OUTFILE/DUMPFILE
    if re.search(r'\bINTO\s+(OUTFILE|DUMPFILE)\b', sql_upper):
        return False, "File operations not allowed"

    # Check for suspicious patterns
    suspicious_patterns = [
        (r'\bLOAD_FILE\s*\(', "File access not allowed"),
        (r'\bLOAD\s+DATA\b', "LOAD DATA not allowed"),
        (r'\bSELECT\s+.*\s+INTO\s+@', "Variable assignment not allowed"),
        (r'@@', "System variables access not allowed"),
    ]

    for pattern, message in suspicious_patterns:
        if re.search(pattern, sql_upper):
            return False, message

    return True, None


def validate_query(sql: str) -> None:
    """
    Validate SQL query and raise exception if invalid.

    Args:
        sql: SQL query string

    Raises:
        SQLValidationError: If query is invalid
    """
    logger.info("Validating SQL query", sql_length=len(sql))

    is_valid, error_message = validate_sql_syntax(sql)

    if not is_valid:
        logger.warning("SQL validation failed", error=error_message, sql=sql[:200])
        raise SQLValidationError(error_message)

    logger.info("SQL validation passed")


def extract_tables_from_query(sql: str) -> list:
    """
    Extract table names from SQL query (best effort).

    Args:
        sql: SQL query string

    Returns:
        List of table names found in query
    """
    # This is a simple regex-based extraction
    # For production, consider using sqlparse library
    tables = []

    # Remove comments
    clean_sql = remove_sql_comments(sql)

    # Pattern to match table names after FROM and JOIN. ERPNext table names
    # can contain spaces (e.g. `tabTechnology Table`), so a backtick-quoted
    # name must be captured in full — `\w+` alone would silently truncate it
    # at the first space and miss the rest of the identifier.
    patterns = [
        r'\bFROM\s+(?:`([^`]+)`|(\w+))',
        # Covers JOIN, STRAIGHT_JOIN, and LEFT/RIGHT/INNER/OUTER/CROSS JOIN —
        # `\bJOIN\b` alone misses STRAIGHT_JOIN since `_` is a word character
        # and doesn't create a boundary before "JOIN".
        r'\b(?:\w+_)?JOIN\s+(?:`([^`]+)`|(\w+))',
        r'\bINTO\s+(?:`([^`]+)`|(\w+))',
        r'\bUPDATE\s+(?:`([^`]+)`|(\w+))',
    ]

    for pattern in patterns:
        for backtick_match, bare_match in re.findall(pattern, clean_sql, re.IGNORECASE):
            tables.append(backtick_match or bare_match)

    # Remove duplicates and return
    return list(set(tables))


def sanitize_table_name(table_name: str) -> str:
    """
    Sanitize table name to prevent injection.

    Args:
        table_name: Table name

    Returns:
        Sanitized table name

    Raises:
        SQLValidationError: If table name is invalid
    """
    # Allow alphanumeric characters, underscores, spaces, and backticks.
    # ERPNext table names commonly contain spaces (e.g. "tabSales Invoice"),
    # so spaces must be permitted here — backticks are still disallowed
    # inside the name itself to prevent escaping the backtick-quoted
    # identifier when this value is interpolated into SQL.
    if not re.match(r'^`?[a-zA-Z0-9_ ]+`?$', table_name):
        raise SQLValidationError(f"Invalid table name: {table_name}")

    return table_name.strip('`')


def sanitize_column_name(column_name: str) -> str:
    """
    Sanitize column name to prevent injection.

    Args:
        column_name: Column name

    Returns:
        Sanitized column name

    Raises:
        SQLValidationError: If column name is invalid
    """
    # Allow only alphanumeric characters, underscores, dots, and backticks
    if not re.match(r'^`?[a-zA-Z0-9_.]+`?$', column_name):
        raise SQLValidationError(f"Invalid column name: {column_name}")

    return column_name.strip('`')
