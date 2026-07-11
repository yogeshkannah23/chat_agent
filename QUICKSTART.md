# Quick Start Guide

## Prerequisites Checklist

- [ ] Python 3.11 or higher installed
- [ ] Docker and Docker Compose installed
- [ ] Access to ERPNext MariaDB database
- [ ] OpenAI API key
- [ ] ERPNext session token (for testing)

## Setup Steps

### 1. Environment Configuration

```bash
# Copy environment template
cp .env.example .env

# Edit .env with your credentials
nano .env
```

Required variables:
```env
MARIADB_HOST=your-erpnext-host
MARIADB_USER=read_only_user
MARIADB_PASSWORD=your-password
MARIADB_DATABASE=erpnext
OPENAI_API_KEY=sk-your-key
```

### 2. Create Read-Only Database User

Connect to your MariaDB instance and run:

```sql
CREATE USER 'read_only_user'@'%' IDENTIFIED BY 'secure_password';
GRANT SELECT ON erpnext.* TO 'read_only_user'@'%';
FLUSH PRIVILEGES;
```

### 3. Start with Docker Compose

```bash
# Make sure you're in the project directory
cd /home/erp/Desktop/chat_agent

# Start services
docker-compose -f docker/docker-compose.yml up -d

# Check logs
docker-compose -f docker/docker-compose.yml logs -f ai-reporting

# Check health
curl http://localhost:8000/health
```

### 4. Get ERPNext Session Token

1. Open your ERPNext instance in browser
2. Open Developer Tools (F12)
3. Go to Application → Cookies
4. Find cookie named `sid`
5. Copy its value

### 5. Test the API

```bash
# Replace <YOUR_SESSION_ID> with actual session ID
SESSION_ID="your-session-id-here"

# Test authentication
curl http://localhost:8000/health

# List available tables
curl -H "Authorization: Bearer $SESSION_ID" \
     http://localhost:8000/api/v1/tables

# Ask a question
curl -X POST http://localhost:8000/api/v1/query \
     -H "Authorization: Bearer $SESSION_ID" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "How many customers do we have?",
       "include_sql": true
     }'
```

### 6. Access API Documentation

Open your browser to:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## Development Setup

If you want to run without Docker:

```bash
# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Start Redis (required)
redis-server

# Run development server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Troubleshooting

### Connection Errors

**Database connection fails:**
```bash
# Test database connectivity
docker exec -it erpnext-ai-reporting python -c "
from app.database.connection import init_db, check_db_health
import asyncio
asyncio.run(init_db())
print(asyncio.run(check_db_health()))
"
```

**Redis connection fails:**
```bash
# Check Redis is running
docker ps | grep redis

# Restart Redis
docker-compose -f docker/docker-compose.yml restart redis
```

### Authentication Errors

**Session invalid:**
- Get a fresh session token from browser
- Check user is enabled in ERPNext
- Verify session hasn't expired

**Permission denied:**
- Ensure database user has SELECT privileges
- Check user has appropriate ERPNext roles

### Query Errors

**Query cost too high:**
- Add WHERE clauses to filter data
- Limit date ranges
- Query specific records instead of all

**Table not found:**
- Check table name starts with `tab`
- Verify table exists: `SHOW TABLES LIKE 'tab%'`
- User may lack permission for that DocType

## Example Questions to Try

- "How many customers do we have?"
- "What are the top 5 items by sales value?"
- "Show me sales by month for this year"
- "List all active suppliers"
- "What is the total value of pending sales orders?"
- "Show me customers with outstanding invoices"
- "List items that are out of stock"

## Next Steps

1. **Configure Permissions**: Set up appropriate ERPNext roles for users
2. **Monitoring**: Set up log aggregation and monitoring
3. **Rate Limiting**: Implement rate limiting for production use
4. **Backup**: Configure Redis persistence for audit logs
5. **SSL/TLS**: Set up HTTPS in production environment

## Support

For issues:
1. Check logs: `docker-compose -f docker/docker-compose.yml logs`
2. Verify health: `curl http://localhost:8000/health`
3. Review README.md for detailed documentation
4. Open GitHub issue with error details
