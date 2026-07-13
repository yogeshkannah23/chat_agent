"""FastAPI dependencies."""
from fastapi import Depends, Header, HTTPException, status
from typing import Optional
import structlog

from app.auth.erpnext_auth import authenticate_user, ERPNextUser
from app.permissions.role_checker import is_admin

logger = structlog.get_logger()


async def get_current_user(
    authorization: Optional[str] = Header(None)
) -> ERPNextUser:
    """
    Dependency to extract and validate ERPNext user from session token.

    Args:
        authorization: Authorization header with session token

    Returns:
        ERPNextUser object

    Raises:
        HTTPException: If authentication fails
    """
    if not authorization:
        logger.warning("No authorization header provided")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization header",
            headers={"WWW-Authenticate": "Bearer"}
        )

    try:
        user = await authenticate_user(authorization)
        logger.info("User authenticated", username=user.username)
        return user

    except Exception as e:
        logger.warning("Authentication failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"}
        )


async def get_current_admin(
    user: ERPNextUser = Depends(get_current_user)
) -> ERPNextUser:
    """Dependency requiring the authenticated user to be an admin
    (System Manager role or the Administrator account)."""
    if not is_admin(user):
        logger.warning("Admin access denied", username=user.username)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action requires System Manager or Administrator access"
        )
    return user


async def get_optional_user(
    authorization: Optional[str] = Header(None)
) -> Optional[ERPNextUser]:
    """
    Optional authentication dependency.

    Args:
        authorization: Authorization header with session token

    Returns:
        ERPNextUser object or None
    """
    if not authorization:
        return None

    try:
        return await authenticate_user(authorization)
    except Exception:
        return None
