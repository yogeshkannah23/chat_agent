# ERPNext AI Reporting System

AI-powered natural language querying for ERPNext databases using FastAPI, LangGraph, and OpenAI GPT-4.

## Features

- 🤖 Natural language to SQL conversion using ReAct agent pattern
- 🔒 ERPNext session-based authentication
- 🛡️ Role-based permission enforcement
- ⚡ Query cost estimation and safety validation
- 💾 Redis caching for schema metadata and query results
- 📊 AI-generated result summaries
- 🔄 Streaming responses via Server-Sent Events
- 🐳 Docker deployment ready
- 📚 OpenAPI/Swagger documentation

## Architecture

The system uses a LangGraph-based ReAct agent with the following workflow:

1. **Planner**: Analyzes the question and creates an execution plan
2. **Tool Executor**: Explores database schema using multiple tools
3. **SQL Generator**: Generates SQL query from schema context
4. **SQL Validator**: Validates query safety (read-only, no dangerous functions)
5. **Cost Estimator**: Estimates and validates query cost using EXPLAIN
6. **SQL Executor**: Executes the validated query
7. **Result Interpreter**: Generates natural language summary using AI

## Prerequisites

- Python 3.11+
- Docker and Docker Compose
- ERPNext instance with MariaDB database
- OpenAI API key
- Redis

## Quick Start

### 1. Clone and Setup

```bash
cd chat_agent
cp .env.example .env
```

### 2. Configure Environment

Edit `.env` file with your credentials:

```env
# Database (read-only user recommended)
MARIADB_HOST=your-erpnext-db-host
MARIADB_PORT=3306
MARIADB_USER=read_only_user
MARIADB_PASSWORD=your_password
MARIADB_DATABASE=erpnext

# OpenAI
OPENAI_API_KEY=sk-your-api-key

# Redis
REDIS_HOST=redis
REDIS_PORT=6379
```

### 3. Run with Docker Compose

```bash
docker-compose -f docker/docker-compose.yml up -d
```

The API will be available at `http://localhost:8000`

### 4. Access Documentation

Open `http://localhost:8000/docs` for interactive API documentation.

## Development Setup

### 1. Create Virtual Environment

```bash
python3.11 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Run Development Server

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## API Usage

### Authentication

All endpoints require ERPNext session authentication. Include the session ID in the Authorization header:

```bash
Authorization: Bearer <session_id>
```

You can get the session ID from your ERPNext browser cookies (typically named `sid`).

### Query Endpoint (Non-Streaming)

```bash
curl -X POST http://localhost:8000/api/v1/query \
  -H "Authorization: Bearer <session_id>" \
  -H "Content-Type: application/json" \
  -d '{
    "question": "How many customers do we have?",
    "include_sql": true,
    "include_cost_info": false
  }'
```

### Chat Endpoint (Streaming)

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Authorization: Bearer <session_id>" \
  -H "Content-Type: application/json" \
  -d '{
    "question": "What are the top 5 customers by sales?",
    "stream": true
  }'
```

### List Available Tables

```bash
curl -X GET http://localhost:8000/api/v1/tables \
  -H "Authorization: Bearer <session_id>"
```

### Describe Table

```bash
curl -X GET http://localhost:8000/api/v1/table/tabCustomer \
  -H "Authorization: Bearer <session_id>"
```

### Health Check

```bash
curl http://localhost:8000/health
```

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `MARIADB_HOST` | MariaDB host | localhost |
| `MARIADB_PORT` | MariaDB port | 3306 |
| `MARIADB_USER` | Database user | read_only_user |
| `MARIADB_PASSWORD` | Database password | - |
| `MARIADB_DATABASE` | Database name | erpnext |
| `REDIS_HOST` | Redis host | localhost |
| `REDIS_PORT` | Redis port | 6379 |
| `OPENAI_API_KEY` | OpenAI API key | - |
| `OPENAI_MODEL` | OpenAI model | gpt-4-turbo-preview |
| `MAX_QUERY_COST` | Max query cost threshold | 1000 |
| `MAX_RESULT_ROWS` | Max result rows | 10000 |
| `CACHE_TTL` | Cache TTL (seconds) | 300 |
| `LOG_LEVEL` | Logging level | INFO |
| `ENABLE_DOCS` | Enable API docs | true |

## Security Considerations

1. **Read-Only Database User**: Create a dedicated read-only user for the application
2. **SQL Validation**: All queries are validated to ensure they're read-only
3. **Cost Estimation**: Expensive queries are rejected before execution
4. **Permission Enforcement**: User permissions are enforced based on ERPNext roles
5. **Query Timeout**: Queries have a configurable timeout (default 30s)
6. **Row Limits**: Results are limited to prevent memory issues

## Creating a Read-Only Database User

```sql
CREATE USER 'read_only_user'@'%' IDENTIFIED BY 'secure_password';
GRANT SELECT ON erpnext.* TO 'read_only_user'@'%';
FLUSH PRIVILEGES;
```

## Testing

```bash
# Install test dependencies
pip install pytest pytest-asyncio httpx

# Run tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=app --cov-report=html
```

## Troubleshooting

### Database Connection Issues

Check database connectivity:
```bash
curl http://localhost:8000/health
```

### Redis Connection Issues

Verify Redis is running:
```bash
docker ps | grep redis
```

### Authentication Failures

1. Verify session ID is valid (not expired)
2. Check user is enabled in ERPNext
3. Ensure database user has SELECT permissions

### Query Validation Errors

- Query cost too high: Add WHERE clauses to filter data
- Blocked functions: Remove any non-SELECT statements
- Permission denied: User lacks role-based access to table

## Project Structure

```
chat_agent/
├── app/
│   ├── main.py              # FastAPI application
│   ├── config.py            # Configuration
│   ├── api/                 # API routes
│   ├── agent/               # LangGraph agent
│   ├── tools/               # Schema exploration tools
│   ├── auth/                # Authentication
│   ├── permissions/         # Permission checking
│   ├── database/            # Database connection
│   ├── validators/          # SQL validation
│   ├── services/            # Business logic
│   ├── cache/               # Redis caching
│   ├── prompts/             # LLM prompts
│   └── models/              # Pydantic models
├── tests/                   # Test suite
├── docker/                  # Docker configuration
├── requirements.txt         # Python dependencies
└── README.md               # This file
```

## License

MIT License

## Support

For issues and questions, please open an issue on the GitHub repository.
