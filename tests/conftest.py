"""Pytest configuration and fixtures."""
import pytest
import asyncio
from typing import AsyncGenerator


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def mock_erpnext_user():
    """Mock ERPNext user for testing."""
    from app.auth.erpnext_auth import ERPNextUser

    return ERPNextUser(
        username="test@example.com",
        full_name="Test User",
        email="test@example.com",
        roles=["System Manager"],
        enabled=True
    )


@pytest.fixture
def sample_query_results():
    """Sample query results for testing."""
    return [
        {"id": 1, "name": "Customer A", "total": 1000.50},
        {"id": 2, "name": "Customer B", "total": 2500.75},
        {"id": 3, "name": "Customer C", "total": 1500.25},
    ]
