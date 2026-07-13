"""ERPNext authentication logic."""
from typing import Optional, List
from datetime import datetime, timedelta
from pydantic import BaseModel
import ast
import httpx
import structlog

from app.config import settings
from app.database.executor import execute_query
from app.cache.redis_cache import get_user_roles_cache, set_user_roles_cache

logger = structlog.get_logger()


class ERPNextUser(BaseModel):
    """ERPNext user model."""
    username: str
    full_name: Optional[str] = None
    email: Optional[str] = None
    roles: List[str] = []
    enabled: bool = True


class AuthenticationError(Exception):
    """Authentication error exception."""
    pass


async def validate_session(session_id: str) -> Optional[str]:
    """
    Validate ERPNext session and return username.

    Args:
        session_id: Session ID from cookie/header

    Returns:
        Username if session is valid, None otherwise
    """
    logger.info("Validating session", session_id=session_id[:10] + "...")

    try:
        # Query tabSessions table
        # Note: sessiondata is stored as a Python dict repr (not JSON), with
        # expiry expressed as last_updated + session_expiry (a HH:MM:SS duration),
        # so we fetch the raw row and check expiry in Python rather than in SQL.
        query = """
        SELECT user, sessiondata
        FROM `tabSessions`
        WHERE sid = :sid
        LIMIT 1
        """

        results = await execute_query(query, {"sid": session_id})

        if not results:
            logger.warning("Session not found", session_id=session_id[:10] + "...")
            return None

        sessiondata_raw = results[0].get("sessiondata")

        try:
            session_dict = ast.literal_eval(sessiondata_raw) if sessiondata_raw else {}
        except (ValueError, SyntaxError):
            logger.warning("Could not parse sessiondata", session_id=session_id[:10] + "...")
            return None

        last_updated_str = session_dict.get("last_updated")
        session_expiry_str = session_dict.get("session_expiry")

        if last_updated_str and session_expiry_str:
            last_updated = datetime.strptime(last_updated_str.split(".")[0], "%Y-%m-%d %H:%M:%S")
            h, m, s = (int(part) for part in session_expiry_str.split(":"))
            expires_at = last_updated + timedelta(hours=h, minutes=m, seconds=s)

            if datetime.now() >= expires_at:
                logger.warning("Session expired", session_id=session_id[:10] + "...")
                return None

        username = results[0].get("user")

        if not username:
            logger.warning("Session found but no user", session_id=session_id[:10] + "...")
            return None

        # Verify user is enabled
        user_query = """
        SELECT name, enabled, full_name, email
        FROM `tabUser`
        WHERE name = :username
        AND enabled = 1
        LIMIT 1
        """

        user_results = await execute_query(user_query, {"username": username})

        if not user_results:
            logger.warning("User not found or disabled", username=username)
            return None

        logger.info("Session validated successfully", username=username)
        return username

    except Exception as e:
        logger.error("Session validation error", error=str(e))
        return None


async def get_user_roles(username: str) -> List[str]:
    """
    Get user roles from ERPNext.

    Args:
        username: ERPNext username

    Returns:
        List of role names
    """
    # Check cache first
    cached_roles = await get_user_roles_cache(username)
    if cached_roles is not None:
        logger.debug("User roles retrieved from cache", username=username)
        return cached_roles

    logger.info("Fetching user roles", username=username)

    try:
        query = """
        SELECT role
        FROM `tabHas Role`
        WHERE parent = :username
        AND parenttype = 'User'
        """

        results = await execute_query(query, {"username": username})
        roles = [row["role"] for row in results]

        # Cache roles
        await set_user_roles_cache(username, roles)

        logger.info("User roles retrieved", username=username, role_count=len(roles))
        return roles

    except Exception as e:
        logger.error("Failed to get user roles", username=username, error=str(e))
        return []


async def get_user_details(username: str) -> Optional[ERPNextUser]:
    """
    Get full user details including roles.

    Args:
        username: ERPNext username

    Returns:
        ERPNextUser object or None
    """
    logger.info("Fetching user details", username=username)

    try:
        # Get user information
        user_query = """
        SELECT name, full_name, email, enabled
        FROM `tabUser`
        WHERE name = :username
        LIMIT 1
        """

        user_results = await execute_query(user_query, {"username": username})

        if not user_results:
            logger.warning("User not found", username=username)
            return None

        user_data = user_results[0]

        if not user_data.get("enabled"):
            logger.warning("User is disabled", username=username)
            return None

        # Get user roles
        roles = await get_user_roles(username)

        user = ERPNextUser(
            username=user_data["name"],
            full_name=user_data.get("full_name"),
            email=user_data.get("email"),
            roles=roles,
            enabled=bool(user_data.get("enabled"))
        )

        logger.info("User details retrieved", username=username)
        return user

    except Exception as e:
        logger.error("Failed to get user details", username=username, error=str(e))
        return None


async def authenticate_user(session_id: str) -> ERPNextUser:
    """
    Authenticate user from session ID.

    Args:
        session_id: Session ID from Authorization header

    Returns:
        ERPNextUser object

    Raises:
        AuthenticationError: If authentication fails
    """
    if not session_id:
        raise AuthenticationError("No session ID provided")

    # Remove 'Bearer ' prefix if present
    if session_id.startswith("Bearer "):
        session_id = session_id[7:]

    # Validate session
    username = await validate_session(session_id)

    if not username:
        raise AuthenticationError("Invalid or expired session")

    # Get user details
    user = await get_user_details(username)

    if not user:
        raise AuthenticationError("User not found or disabled")

    return user


async def login_to_erpnext(username: str, password: str) -> dict:
    """
    Log in against ERPNext's own login API on the backend's behalf, so the
    frontend never talks to ERPNext directly (avoids CORS and cross-origin
    cookie issues — the frontend only ever calls this backend).

    Args:
        username: ERPNext username or email
        password: ERPNext password

    Returns:
        dict with sid, username, full_name

    Raises:
        AuthenticationError: If credentials are invalid or ERPNext is unreachable
    """
    login_url = f"{settings.erpnext_base_url}/api/method/login"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                login_url,
                data={"usr": username, "pwd": password}
            )
    except httpx.RequestError as e:
        logger.error("Could not reach ERPNext for login", url=login_url, error=str(e))
        raise AuthenticationError(f"Could not reach ERPNext at {settings.erpnext_base_url}: {str(e)}")

    if response.status_code != 200:
        logger.warning("ERPNext login failed", username=username, status_code=response.status_code)
        raise AuthenticationError("Invalid username or password")

    def _unquote(value: Optional[str]) -> Optional[str]:
        # Werkzeug wraps cookie values containing spaces/special chars in
        # double quotes (RFC 6265 quoted-string form); httpx does not strip
        # them automatically, so do it here.
        if value and len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            return value[1:-1]
        return value

    sid = _unquote(response.cookies.get("sid"))
    if not sid or sid == "Guest":
        logger.warning("ERPNext login returned no valid session", username=username)
        raise AuthenticationError("Login did not return a valid session")

    full_name = _unquote(response.cookies.get("full_name"))

    roles = await get_user_roles(username)

    logger.info("ERPNext login successful", username=username)

    return {
        "sid": sid,
        "username": username,
        "full_name": full_name,
        "roles": roles
    }
