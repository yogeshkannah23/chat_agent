# Deployment Guide

## Pre-Deployment Checklist

### Security

- [ ] Create dedicated read-only database user
- [ ] Verify database user has ONLY SELECT permissions
- [ ] Configure strong passwords for all services
- [ ] Set up firewall rules to restrict database access
- [ ] Enable Redis password authentication (if exposing externally)
- [ ] Review and restrict CORS origins in production
- [ ] Set up SSL/TLS certificates for HTTPS
- [ ] Implement rate limiting (consider nginx/API gateway)
- [ ] Review and sanitize error messages (don't expose internal details)

### Configuration

- [ ] Set production environment variables
- [ ] Configure appropriate `MAX_QUERY_COST` threshold
- [ ] Set `MAX_RESULT_ROWS` limit
- [ ] Configure `QUERY_TIMEOUT` based on workload
- [ ] Set appropriate Redis `CACHE_TTL` values
- [ ] Configure database connection pool sizes
- [ ] Set `ENABLE_DOCS=false` in production (or protect endpoint)
- [ ] Configure appropriate `LOG_LEVEL` (INFO or WARNING)

### Infrastructure

- [ ] Set up Docker host with adequate resources
  - Minimum: 2 CPU cores, 4GB RAM
  - Recommended: 4 CPU cores, 8GB RAM
- [ ] Configure Redis persistence (RDB or AOF)
- [ ] Set up log rotation for container logs
- [ ] Configure container restart policies
- [ ] Set up monitoring and alerting
- [ ] Configure backup strategy for Redis data
- [ ] Set up reverse proxy (nginx/traefik) for SSL termination

### Database

- [ ] Create read-only database user
- [ ] Test database connectivity from application host
- [ ] Verify user can access all required tables
- [ ] Set up database connection pooling
- [ ] Configure query timeout at database level
- [ ] Test with production-like data volumes

### Testing

- [ ] Run all unit tests: `pytest tests/unit -v`
- [ ] Run integration tests: `pytest tests/integration -v`
- [ ] Load test with expected concurrent users
- [ ] Test with various query patterns
- [ ] Verify permission enforcement works correctly
- [ ] Test session expiration handling
- [ ] Verify cost estimator rejects expensive queries
- [ ] Test error handling and recovery

## Production Deployment Steps

### 1. Create Read-Only Database User

```sql
-- Connect to MariaDB as root
CREATE USER 'ai_reporting_user'@'%' IDENTIFIED BY 'STRONG_PASSWORD_HERE';
GRANT SELECT ON erpnext.* TO 'ai_reporting_user'@'%';
FLUSH PRIVILEGES;

-- Test the user
-- mysql -u ai_reporting_user -p -h localhost erpnext
```

### 2. Prepare Environment Configuration

```bash
# Create production .env file
cat > .env << EOF
# Database
MARIADB_HOST=production-db-host
MARIADB_PORT=3306
MARIADB_USER=ai_reporting_user
MARIADB_PASSWORD=STRONG_PASSWORD_HERE
MARIADB_DATABASE=erpnext
DB_POOL_SIZE=20
DB_MAX_OVERFLOW=40
DB_POOL_TIMEOUT=30
QUERY_TIMEOUT=30

# Redis
REDIS_HOST=redis
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=STRONG_REDIS_PASSWORD
CACHE_TTL=300

# OpenAI
OPENAI_API_KEY=sk-YOUR-API-KEY
OPENAI_MODEL=gpt-4-turbo-preview

# Application
APP_HOST=0.0.0.0
APP_PORT=8000
LOG_LEVEL=INFO
ENABLE_DOCS=false

# Query Safety
MAX_QUERY_COST=1000
MAX_RESULT_ROWS=10000
EOF

# Secure the file
chmod 600 .env
```

### 3. Deploy with Docker Compose

```bash
# Pull latest images
docker-compose -f docker/docker-compose.yml pull

# Build application
docker-compose -f docker/docker-compose.yml build

# Start services
docker-compose -f docker/docker-compose.yml up -d

# Check logs
docker-compose -f docker/docker-compose.yml logs -f

# Verify health
curl http://localhost:8000/health
```

### 4. Set Up Reverse Proxy (Nginx Example)

```nginx
# /etc/nginx/sites-available/ai-reporting

upstream ai_reporting {
    server localhost:8000;
}

server {
    listen 443 ssl http2;
    server_name ai-reporting.yourdomain.com;

    ssl_certificate /path/to/fullchain.pem;
    ssl_certificate_key /path/to/privkey.pem;

    # Security headers
    add_header X-Frame-Options "SAMEORIGIN" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-XSS-Protection "1; mode=block" always;

    # Rate limiting
    limit_req_zone $binary_remote_addr zone=ai_reporting:10m rate=10r/s;
    limit_req zone=ai_reporting burst=20 nodelay;

    location / {
        proxy_pass http://ai_reporting;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Timeouts for long-running queries
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
    }

    # Health check endpoint (no auth required)
    location /health {
        proxy_pass http://ai_reporting/health;
        access_log off;
    }
}

# Redirect HTTP to HTTPS
server {
    listen 80;
    server_name ai-reporting.yourdomain.com;
    return 301 https://$server_name$request_uri;
}
```

Enable and restart nginx:
```bash
ln -s /etc/nginx/sites-available/ai-reporting /etc/nginx/sites-enabled/
nginx -t
systemctl restart nginx
```

### 5. Set Up Monitoring

#### Docker Health Checks

Add to `docker-compose.yml`:
```yaml
services:
  ai-reporting:
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 40s
```

#### Log Monitoring

```bash
# Set up log rotation
cat > /etc/logrotate.d/ai-reporting << EOF
/var/lib/docker/containers/*/*.log {
    rotate 7
    daily
    compress
    size=10M
    missingok
    delaycompress
    copytruncate
}
EOF
```

#### Application Monitoring (Optional)

Consider integrating:
- Prometheus for metrics
- Grafana for dashboards
- ELK stack for log aggregation
- Sentry for error tracking

### 6. Backup Strategy

```bash
# Backup Redis data (if using persistence)
docker exec erpnext-ai-redis redis-cli BGSAVE

# Backup script
cat > /usr/local/bin/backup-ai-reporting.sh << 'EOF'
#!/bin/bash
BACKUP_DIR="/backups/ai-reporting"
DATE=$(date +%Y%m%d_%H%M%S)

mkdir -p "$BACKUP_DIR"

# Backup Redis data
docker exec erpnext-ai-redis redis-cli SAVE
docker cp erpnext-ai-redis:/data/dump.rdb "$BACKUP_DIR/redis_$DATE.rdb"

# Compress old backups
find "$BACKUP_DIR" -name "*.rdb" -mtime +7 -exec gzip {} \;

# Delete backups older than 30 days
find "$BACKUP_DIR" -name "*.rdb.gz" -mtime +30 -delete
EOF

chmod +x /usr/local/bin/backup-ai-reporting.sh

# Add to crontab (daily at 2 AM)
echo "0 2 * * * /usr/local/bin/backup-ai-reporting.sh" | crontab -
```

## Post-Deployment Verification

### 1. Health Checks

```bash
# Basic health
curl https://ai-reporting.yourdomain.com/health

# Database connectivity
curl -H "Authorization: Bearer $SESSION_ID" \
     https://ai-reporting.yourdomain.com/api/v1/tables

# Full query test
curl -X POST https://ai-reporting.yourdomain.com/api/v1/query \
     -H "Authorization: Bearer $SESSION_ID" \
     -H "Content-Type: application/json" \
     -d '{"question": "How many customers do we have?"}'
```

### 2. Performance Testing

```bash
# Install Apache Bench
apt-get install apache2-utils

# Run load test (100 requests, 10 concurrent)
ab -n 100 -c 10 -H "Authorization: Bearer $SESSION_ID" \
   https://ai-reporting.yourdomain.com/api/v1/tables
```

### 3. Security Verification

```bash
# SSL/TLS check
nmap --script ssl-enum-ciphers -p 443 ai-reporting.yourdomain.com

# Headers check
curl -I https://ai-reporting.yourdomain.com

# Verify docs are disabled
curl https://ai-reporting.yourdomain.com/docs
# Should return 404
```

## Monitoring and Maintenance

### Daily Tasks

- Check application logs for errors
- Monitor API response times
- Review query costs and patterns
- Check Redis memory usage

### Weekly Tasks

- Review user access patterns
- Analyze slow queries
- Check disk space and container resources
- Review security logs

### Monthly Tasks

- Update dependencies (security patches)
- Review and optimize expensive queries
- Analyze cache hit rates
- Capacity planning review

## Troubleshooting

### High Memory Usage

```bash
# Check container memory
docker stats erpnext-ai-reporting

# Reduce connection pool sizes in .env
DB_POOL_SIZE=10
DB_MAX_OVERFLOW=20

# Restart services
docker-compose -f docker/docker-compose.yml restart
```

### Slow Queries

```bash
# Check query costs
# Enable cost_info in requests
# Review EXPLAIN output in logs

# Adjust threshold
MAX_QUERY_COST=500
```

### Redis Issues

```bash
# Check Redis memory
docker exec erpnext-ai-redis redis-cli INFO memory

# Clear cache if needed
docker exec erpnext-ai-redis redis-cli FLUSHDB

# Restart Redis
docker-compose -f docker/docker-compose.yml restart redis
```

## Rollback Procedure

```bash
# Stop current deployment
docker-compose -f docker/docker-compose.yml down

# Restore previous version
docker-compose -f docker/docker-compose.yml up -d --force-recreate

# Verify rollback
curl http://localhost:8000/health
```

## Security Incident Response

1. **Suspected breach:**
   - Immediately disable API access via nginx
   - Review logs for suspicious activity
   - Rotate all credentials
   - Investigate and patch vulnerability

2. **Database compromise:**
   - Revoke database user permissions
   - Create new read-only user with different credentials
   - Update application configuration
   - Audit database access logs

3. **API key leak:**
   - Rotate OpenAI API key immediately
   - Update .env file
   - Restart application
   - Review API usage for suspicious activity

## Support and Escalation

For production issues:
1. Check health endpoint
2. Review application logs
3. Check Redis and database connectivity
4. Review recent deployments/changes
5. Contact development team with logs and error details
