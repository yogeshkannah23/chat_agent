"""Unit tests for authentication."""
import pytest
from unittest.mock import AsyncMock, patch


@pytest.mark.asyncio
async def test_authenticate_user_no_session():
    """Test authentication fails without session ID."""
    from app.auth.erpnext_auth import authenticate_user, AuthenticationError

    with pytest.raises(AuthenticationError, match="No session ID provided"):
        await authenticate_user("")


@pytest.mark.asyncio
async def test_authenticate_user_bearer_prefix():
    """Test authentication strips Bearer prefix."""
    from app.auth.erpnext_auth import authenticate_user, AuthenticationError

    with patch('app.auth.erpnext_auth.validate_session') as mock_validate:
        mock_validate.return_value = None

        with pytest.raises(AuthenticationError):
            await authenticate_user("Bearer test_session_id")

        mock_validate.assert_called_once_with("test_session_id")


@pytest.mark.asyncio
async def test_get_user_roles_cache_hit(mock_erpnext_user):
    """Test user roles are retrieved from cache."""
    from app.auth.erpnext_auth import get_user_roles

    with patch('app.auth.erpnext_auth.get_user_roles_cache') as mock_cache:
        mock_cache.return_value = ["System Manager", "Sales User"]

        roles = await get_user_roles("test@example.com")

        assert roles == ["System Manager", "Sales User"]
        mock_cache.assert_called_once()


@pytest.mark.asyncio
async def test_get_user_roles_cache_miss():
    """Test user roles are fetched from database on cache miss."""
    from app.auth.erpnext_auth import get_user_roles

    with patch('app.auth.erpnext_auth.get_user_roles_cache') as mock_cache, \
         patch('app.auth.erpnext_auth.execute_query') as mock_query, \
         patch('app.auth.erpnext_auth.set_user_roles_cache') as mock_set_cache:

        mock_cache.return_value = None
        mock_query.return_value = [
            {"role": "System Manager"},
            {"role": "Sales User"}
        ]

        roles = await get_user_roles("test@example.com")

        assert "System Manager" in roles
        assert "Sales User" in roles
        mock_set_cache.assert_called_once()
