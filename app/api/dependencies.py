"""FastAPI dependencies."""
from fastapi import Header, HTTPException, status
from typing import Optional
import structlog

from app.auth.erpnext_auth import authenticate_user, ERPNextUser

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
