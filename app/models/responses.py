"""API response models."""
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from datetime import datetime


class QueryResponse(BaseModel):
    """Query response model."""
    success: bool = Field(..., description="Whether query was successful")
    question: str = Field(..., description="Original user question")
    sql: Optional[str] = Field(None, description="Generated SQL query")
    summary: Optional[str] = Field(None, description="AI-generated summary of results")
    results: List[Dict[str, Any]] = Field(default_factory=list, description="Query results")
    row_count: int = Field(0, description="Number of rows returned")
    execution_time_ms: Optional[float] = Field(None, description="Query execution time in milliseconds")
    error: Optional[str] = Field(None, description="Error message if query failed")
    cost_info: Optional[Dict[str, Any]] = Field(None, description="Query cost information")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="Response timestamp")


class HealthResponse(BaseModel):
    """Health check response."""
    status: str = Field(..., description="System status")
    database: bool = Field(..., description="Database connectivity")
    redis: bool = Field(..., description="Redis connectivity")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="Health check timestamp")


class QueryHistoryItem(BaseModel):
    """Query history item."""
    timestamp: datetime
    question: str
    sql: Optional[str] = None
    success: bool
    execution_time_ms: Optional[float] = None
    row_count: int = 0


class QueryHistoryResponse(BaseModel):
    """Query history response."""
    items: List[QueryHistoryItem]
    total: int


class StreamEvent(BaseModel):
    """Server-sent event for streaming."""
    event: str = Field(..., description="Event type (planning, exploring, generating, executing, complete, error)")
    data: Dict[str, Any] = Field(default_factory=dict, description="Event data")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="Event timestamp")


class LoginResponse(BaseModel):
    """Login response — the sid the frontend must send as the Authorization header on every subsequent request."""
    sid: str = Field(..., description="ERPNext session ID — pass as the Authorization header")
    username: str = Field(..., description="Logged-in ERPNext username")
    full_name: Optional[str] = Field(None, description="Logged-in user's full name")
    roles: List[str] = Field(default_factory=list, description="Logged-in user's ERPNext roles")


class TableDescriptionItem(BaseModel):
    """A table paired with its current description, if one has been set."""
    table_name: str
    description: Optional[str] = None
    version: Optional[int] = None
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None
    enabled: bool = True
    row_count: int = 0
    rules: Optional[str] = Field(None, description="Rules the planner applies for this table, if any have been set")
    rules_version: Optional[int] = None
    example_count: int = Field(0, description="Number of sample question/SQL few-shot examples saved for this table")


class TableRulesHistoryItem(BaseModel):
    """A single past version of a table's rules."""
    table_name: str
    rules: str
    version: int
    updated_by: Optional[str] = None
    updated_at: datetime


class TableDescriptionListResponse(BaseModel):
    """Paginated list of table descriptions."""
    items: List[TableDescriptionItem]
    total: int = Field(..., description="Total number of tables (across all pages)")
    offset: int
    limit: int
    enabled_count: int = Field(..., description="Tables currently included in vector search (across all pages)")
    disabled_count: int = Field(..., description="Tables currently excluded from vector search (across all pages)")


class GenerateDescriptionResponse(BaseModel):
    """Auto-drafted description text — not yet saved."""
    table_name: str
    description: str


class BulkTableEnabledResponse(BaseModel):
    """Result of a bulk include/exclude action."""
    updated_count: int = Field(..., description="Number of tables updated")
    enabled: bool = Field(..., description="State that was applied to all of them")


class QueryExampleItem(BaseModel):
    """A sample question/SQL few-shot example for a table."""
    id: int
    table_name: str
    question: str
    sql: str
    enabled: bool
    updated_by: Optional[str] = None
    updated_at: datetime


class TableDescriptionHistoryItem(BaseModel):
    """A single past version of a table's description."""
    table_name: str
    description: str
    version: int
    updated_by: Optional[str] = None
    updated_at: datetime
