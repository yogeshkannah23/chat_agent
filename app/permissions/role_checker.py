"""Role-based permission enforcement."""
from typing import List
import structlog

from app.auth.erpnext_auth import ERPNextUser
from app.database.executor import execute_query
from app.cache.redis_cache import get_permission_cache, set_permission_cache

logger = structlog.get_logger()


def table_to_doctype(table_name: str) -> str:
    """
    Convert table name to DocType name.

    Args:
        table_name: Database table name (e.g., 'tabCustomer')

    Returns:
        DocType name (e.g., 'Customer')
    """
    if table_name.startswith("tab"):
        return table_name[3:]
    return table_name


def is_admin(user: ERPNextUser) -> bool:
    """Whether the user is a System Manager or the Administrator account —
    the same superuser check already applied inline in check_table_permission
    below, factored out for reuse by admin-only endpoints."""
    return "System Manager" in user.roles or user.username == "Administrator"


async def check_table_permission(
    user: ERPNextUser,
    table_name: str
) -> bool:
    """
    Check if user has read permission for a table/DocType.

    Args:
        user: ERPNext user object
        table_name: Database table name

    Returns:
        True if user has read permission, False otherwise
    """
    # Check cache first
    cached_permission = await get_permission_cache(user.username, table_name)
    if cached_permission is not None:
        logger.debug(
            "Permission retrieved from cache",
            username=user.username,
            table=table_name,
            allowed=cached_permission
        )
        return cached_permission

    # Convert table name to DocType
    doctype = table_to_doctype(table_name)

    logger.info(
        "Checking table permission",
        username=user.username,
        table=table_name,
        doctype=doctype,
        roles=user.roles
    )

    # System Manager has access to everything
    if "System Manager" in user.roles:
        await set_permission_cache(user.username, table_name, True)
        return True

    # Administrator has access to everything
    if user.username == "Administrator":
        await set_permission_cache(user.username, table_name, True)
        return True

    try:
        # Query DocPerm table for read permissions
        query = """
        SELECT parent, role, `read`
        FROM `tabDocPerm`
        WHERE parent = :doctype
        AND role IN :roles
        AND `read` = 1
        LIMIT 1
        """

        # Convert roles list to tuple for SQL IN clause
        results = await execute_query(query, {
            "doctype": doctype,
            "roles": tuple(user.roles) if user.roles else ("__none__",)
        })

        has_permission = len(results) > 0

        # Cache the result
        await set_permission_cache(user.username, table_name, has_permission)

        logger.info(
            "Permission check completed",
            username=user.username,
            table=table_name,
            doctype=doctype,
            has_permission=has_permission
        )

        return has_permission

    except Exception as e:
        logger.error(
            "Permission check failed",
            username=user.username,
            table=table_name,
            error=str(e)
        )
        # Fail closed - deny access on error
        return False


async def check_multiple_tables_permission(
    user: ERPNextUser,
    table_names: List[str]
) -> dict:
    """
    Check permissions for multiple tables.

    Args:
        user: ERPNext user object
        table_names: List of table names

    Returns:
        Dictionary mapping table names to permission status
    """
    permissions = {}

    for table_name in table_names:
        permissions[table_name] = await check_table_permission(user, table_name)

    return permissions


async def filter_tables_by_permission(
    user: ERPNextUser,
    table_names: List[str]
) -> List[str]:
    """
    Filter list of tables to only those user has access to.

    Args:
        user: ERPNext user object
        table_names: List of table names

    Returns:
        Filtered list of table names user can access
    """
    allowed_tables = []

    for table_name in table_names:
        if await check_table_permission(user, table_name):
            allowed_tables.append(table_name)

    logger.info(
        "Tables filtered by permission",
        username=user.username,
        total_tables=len(table_names),
        allowed_tables=len(allowed_tables)
    )

    return allowed_tables


class PermissionError(Exception):
    """Permission denied exception."""
    pass


async def require_table_permission(
    user: ERPNextUser,
    table_name: str
) -> None:
    """
    Require user to have permission for table, raise exception if not.

    Args:
        user: ERPNext user object
        table_name: Table name to check

    Raises:
        PermissionError: If user lacks permission
    """
    if not await check_table_permission(user, table_name):
        logger.warning(
            "Permission denied",
            username=user.username,
            table=table_name
        )
        raise PermissionError(
            f"You do not have permission to access {table_to_doctype(table_name)}"
        )
