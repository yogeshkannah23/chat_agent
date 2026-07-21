"""Application configuration management."""
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
import structlog


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Database
    mariadb_host: str = "localhost"
    mariadb_port: int = 3306
    mariadb_user: str = "read_only_user"
    mariadb_password: str = ""
    mariadb_database: str = "erpnext"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout: int = 30
    query_timeout: int = 30

    # Redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: Optional[str] = None
    cache_ttl: int = 300

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4-turbo-preview"
    embedding_model: str = "text-embedding-3-small"

    # Ollama (local model, used for the final result-summarizer step only —
    # a lightweight task well-suited to a small local model instead of
    # spending an OpenAI call on it)
    ollama_base_url: str = "http://192.168.13.242:11434"
    ollama_summarizer_model: str = "qwen2.5:3b"
    ollama_timeout: int = 60

    # Qdrant (vector index for table descriptions)
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection: str = "table_descriptions"
    qdrant_examples_collection: str = "query_examples"

    # Metadata SQLite (source of truth for table descriptions — separate
    # from the read-only ERPNext MariaDB above; a lightweight app-owned
    # store, so no extra DB service is needed)
    metadata_db_path: str = "./data/metadata.db"

    # Application
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"
    enable_docs: bool = True

    # ERPNext (used by the login proxy to authenticate on the frontend's behalf)
    erpnext_base_url: str = "http://development.localhost:3456"

    # Query Safety
    max_query_cost: int = 1000000
    max_result_rows: int = 10000

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False
    )

    @property
    def database_url(self) -> str:
        """Construct database URL."""
        return (
            f"mysql+pymysql://{self.mariadb_user}:{self.mariadb_password}"
            f"@{self.mariadb_host}:{self.mariadb_port}/{self.mariadb_database}"
        )

    @property
    def metadata_database_url(self) -> str:
        """Construct metadata SQLite URL."""
        return f"sqlite:///{self.metadata_db_path}"

    @property
    def redis_url(self) -> str:
        """Construct Redis URL."""
        if self.redis_password:
            return f"redis://:{self.redis_password}@{self.redis_host}:{self.redis_port}/{self.redis_db}"
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"


# Global settings instance
settings = Settings()


# Configure structured logging
def setup_logging():
    """Configure structlog for JSON logging."""
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer()
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


setup_logging()
