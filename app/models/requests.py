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


class TableDescriptionUpdateRequest(BaseModel):
    """Request to set/update a table's description."""
    description: str = Field(..., min_length=1, max_length=4000, description="Human-written description of the table's contents")


class TableEnabledUpdateRequest(BaseModel):
    """Request to include/exclude a table from vector search."""
    enabled: bool = Field(..., description="Whether the table should be searchable via vector similarity")


class TableRulesUpdateRequest(BaseModel):
    """Request to set/update a table's rules for the planner to apply."""
    rules: str = Field(..., min_length=1, max_length=4000, description="Rules the planner should apply for this table, e.g. \"always filter by docstatus = 1\"")


class BulkTableEnabledRequest(BaseModel):
    """Request to include/exclude every table matching a filter/search from vector search at once."""
    enabled: bool = Field(..., description="Target state to apply to every matching table")
    enabled_filter: Optional[bool] = Field(
        default=None,
        description="Only act on tables currently in this vector-search state (omit for no filter)"
    )
    search: Optional[str] = Field(default=None, description="Only act on table names containing this text (case-insensitive)")


class QueryExampleCreateRequest(BaseModel):
    """Request to add a sample question/SQL few-shot example for a table."""
    question: str = Field(..., min_length=1, max_length=1000, description="Sample natural-language question")
    sql: str = Field(..., min_length=1, max_length=4000, description="The SQL query that correctly answers it")


class QueryExampleUpdateRequest(BaseModel):
    """Request to edit an existing sample question/SQL example."""
    question: str = Field(..., min_length=1, max_length=1000)
    sql: str = Field(..., min_length=1, max_length=4000)


class QueryExampleEnabledRequest(BaseModel):
    """Request to include/exclude a sample example from few-shot retrieval."""
    enabled: bool = Field(..., description="Whether this example should be retrievable as a few-shot example")
