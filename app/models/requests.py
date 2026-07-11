"""API request models."""
from pydantic import BaseModel, Field
from typing import Optional


class ChatRequest(BaseModel):
    """Chat request model for streaming endpoint."""
    question: str = Field(..., min_length=1, max_length=1000, description="User question in natural language")
    stream: bool = Field(default=True, description="Enable streaming response")


class QueryRequest(BaseModel):
    """Query request model for non-streaming endpoint."""
    question: str = Field(..., min_length=1, max_length=1000, description="User question in natural language")
    include_sql: bool = Field(default=True, description="Include generated SQL in response")
    include_cost_info: bool = Field(default=False, description="Include query cost information")


class DirectSQLRequest(BaseModel):
    """Direct SQL execution request (admin only)."""
    sql: str = Field(..., min_length=1, description="SQL query to execute")
    skip_validation: bool = Field(default=False, description="Skip SQL validation (use with caution)")


class LoginRequest(BaseModel):
    """Login request model — proxied to ERPNext."""
    username: str = Field(..., min_length=1, description="ERPNext username or email")
    password: str = Field(..., min_length=1, description="ERPNext password")
