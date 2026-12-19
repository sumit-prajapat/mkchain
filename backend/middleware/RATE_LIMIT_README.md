# Rate Limiting Middleware

## Overview

The rate limiting middleware provides comprehensive request rate limiting for the MKChain platform with support for:
- **IP-based rate limiting** for unauthenticated requests
- **Organization tier-based rate limiting** for authenticated requests  
- **Endpoint-specific rate limiting** for expensive operations
- **IPv4 and IPv6 support**
- **Graceful degradation** when Redis is unavailable

## Requirements

Implements requirements: 7.1-7.8, 8.1-8.5, 9.1-9.4

## Architecture

### Rate Limiting Strategy

The middleware uses a **sliding window algorithm** implemented with Redis sorted sets to provide accurate rate limiting across multiple time windows (minute, hour, day).

### Identifier Selection

The middleware determines the rate limiting identifier and type based on authentication status:

| Authentication Method | Identifier | Limit Type | Rate Limits |
|----------------------|------------|------------|-------------|
| Unauthenticated      | IP Address | `ip`       | 20 req/min, 200 req/hr |
| API Key              | Organization ID | `tier` | Based on subscription tier |
| JWT Token            | Organization ID | `tier` | Based on subscription tier |

### Subscription Tier Limits

| Tier       | Requests/Minute | Requests/Hour | Requests/Day |
|------------|-----------------|---------------|--------------|
| Free       | 10              | 100           | 1,000        |
| Pro        | 60              | 1,000         | 10,000       |
| Enterprise | 300             | 5,000         | Unlimited    |

### Endpoint-Specific Limits

Expensive operations have stricter limits regardless of tier:

| Endpoint                    | Requests/Minute | Requests/Hour |
|-----------------------------|-----------------|---------------|
| `/api/analysis/analyze`     | 5               | 50            |
| `/api/reports/generate`     | 2               | 10            |
| `/api/analysis/deep-analyze`| 5               | 50            |

## Usage

### Integration

Add the middleware to your FastAPI application:

```python
from fastapi import FastAPI
from middleware.rate_limit import rate_limit_middleware

app = FastAPI()

# Add rate limiting middleware
app.middleware('http')(rate_limit_middleware)
```

### Bypassed Endpoints

The following endpoints bypass rate limiting:
- Health check endpoints (`/`, `/health`, `/health/*`)
- Webhook endpoints (`/api/billing/webhooks/*`)

### Rate Limit Headers

All responses include rate limit information in headers:

```
X-RateLimit-Limit: 20
X-RateLimit-Remaining: 15
X-RateLimit-Reset: 1704067200
```

When rate limit is exceeded (HTTP 429):

```
X-RateLimit-Limit: 20
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1704067200
Retry-After: 30
```

### Response Format

#### Successful Request

```http
HTTP/1.1 200 OK
X-RateLimit-Limit: 20
X-RateLimit-Remaining: 15
X-RateLimit-Reset: 1704067200

{
  "message": "success"
}
```

#### Rate Limit Exceeded

```http
HTTP/1.1 429 Too Many Requests
X-RateLimit-Limit: 20
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1704067200
Retry-After: 30

{
  "error": "rate_limit_exceeded",
  "message": "Rate limit exceeded: 20 requests per minute",
  "limit": 20,
  "remaining": 0,
  "reset_at": 1704067200,
  "retry_after_seconds": 30
}
```

## IP Address Extraction

The middleware extracts client IP addresses with proxy support:

1. **X-Forwarded-For header** (first IP in chain - client IP)
2. **X-Real-IP header** (nginx proxy)
3. **Direct client IP** (fallback)

This supports both **IPv4** and **IPv6** addresses.

### Example Headers

```http
# Behind proxy/load balancer
X-Forwarded-For: 203.0.113.1, 198.51.100.1
# Uses: 203.0.113.1 (client IP)

# Behind nginx
X-Real-IP: 203.0.113.2
# Uses: 203.0.113.2

# Direct connection
# Uses: request.client.host
```

## Switching Between IP and Tier Limits

### Scenario: Unauthenticated Request

```python
# No authentication
GET /api/analysis/test
# Rate limited by IP: 20 req/min
```

### Scenario: Authenticated with API Key

```python
# With API key
GET /api/analysis/test
Authorization: Bearer mkc_abc12345_xyz...
# Rate limited by organization tier (e.g., Pro: 60 req/min)
```

### Scenario: Authenticated with JWT

```python
# With JWT token
GET /api/analysis/test
Authorization: Bearer eyJhbGciOiJIUzI1NiIs...
# Rate limited by organization tier
```

## Testing

### Unit Tests

Run unit tests to verify middleware logic:

```bash
pytest tests/test_rate_limit_middleware.py -v
```

Tests cover:
- IP-based rate limiting for unauthenticated requests (9.1, 9.2)
- Tier-based rate limiting for authenticated requests (9.3)
- IPv4 and IPv6 support (9.4)
- Proxy header handling (X-Forwarded-For, X-Real-IP)
- Endpoint-specific rate limiting (8.1-8.5)
- Rate limit headers (7.6, 7.7)
- Retry-After header (7.5)
- Graceful degradation (24.5)
- Health and webhook endpoint bypassing

### Manual Testing

#### Test Unauthenticated Rate Limiting

```bash
# Make 21 requests quickly (exceeds 20 req/min limit)
for i in {1..21}; do
  curl -i http://localhost:8000/api/test
done
# 21st request should return 429
```

#### Test Authenticated Rate Limiting

```bash
# With API key (Pro tier: 60 req/min)
for i in {1..65}; do
  curl -i -H "Authorization: Bearer mkc_xyz..." http://localhost:8000/api/test
done
# 65th request should return 429
```

#### Test IPv6

```bash
curl -i -6 http://localhost:8000/api/test
# Should work with IPv6 address
```

## Graceful Degradation

When Redis is unavailable, the middleware allows requests to proceed without rate limiting:

```python
# Redis unavailable
logger.warning("Redis unavailable, bypassing rate limiting")
return await call_next(request)
```

This ensures the platform remains operational even if Redis fails (Requirement 24.5).

## Implementation Details

### Middleware Flow

1. **Check bypass conditions** (health, webhooks)
2. **Get Redis client** (graceful degradation if unavailable)
3. **Determine identifier** (IP or org_id) and limit type
4. **Check tier/IP rate limits**
5. **Check endpoint-specific limits** (if applicable)
6. **Add rate limit headers** to response
7. **Return 429** if exceeded, otherwise continue

### Redis Key Schema

```
# Tier-based rate limiting
ratelimit:tier:{org_id}:minute:{timestamp}
ratelimit:tier:{org_id}:hour:{timestamp}
ratelimit:tier:{org_id}:day:{timestamp}

# IP-based rate limiting
ratelimit:ip:{ip_address}:minute:{timestamp}
ratelimit:ip:{ip_address}:hour:{timestamp}
ratelimit:ip:{ip_address}:day:{timestamp}

# Endpoint-specific rate limiting
ratelimit:endpoint:{endpoint}:{org_id}:minute:{timestamp}
ratelimit:endpoint:{endpoint}:{org_id}:hour:{timestamp}
```

### Sliding Window Algorithm

The middleware uses Redis sorted sets with timestamps as scores:

1. Remove entries outside the time window
2. Count entries in the current window
3. Compare count to limit
4. Add new entry if allowed
5. Set TTL on key (window + 60s buffer)

This provides accurate rate limiting without the drawbacks of fixed windows.

## Requirements Mapping

| Requirement | Description | Implementation |
|-------------|-------------|----------------|
| 7.1-7.3 | Organization tier rate limits | `RateLimiter.TIER_LIMITS` |
| 7.4 | HTTP 429 when exceeded | `rate_limit_middleware` returns 429 |
| 7.5 | Retry-After header | Included in 429 response |
| 7.6 | X-RateLimit-Remaining header | Added to all responses |
| 7.7 | X-RateLimit-Reset header | Unix timestamp in response |
| 7.8 | Track limits per Organization | Identifier is org_id for tier limits |
| 8.1-8.5 | Endpoint-specific limits | `RateLimiter.ENDPOINT_LIMITS` |
| 9.1 | Track by IP for unauthenticated | `get_client_ip()` extraction |
| 9.2 | 20 req/min per IP | `RateLimiter.IP_LIMITS` |
| 9.3 | Switch to tier when authenticated | `get_rate_limit_identifier()` logic |
| 9.4 | Support IPv4 and IPv6 | IP extraction supports both |

## Security Considerations

1. **IP Spoofing**: Trust X-Forwarded-For only from trusted proxies/load balancers
2. **Distributed Attacks**: IP-based limiting helps prevent DDoS from multiple IPs
3. **API Key Sharing**: Tier-based limiting per organization prevents abuse
4. **Resource Protection**: Endpoint-specific limits protect expensive operations

## Performance

- **Redis Operations**: O(log N) sorted set operations per request
- **Latency Target**: <50ms rate limit check (Requirement 19.3)
- **TTL Cleanup**: Automatic expiry prevents unbounded growth
- **Connection Pooling**: Redis connection pool (max 50 connections)

## Troubleshooting

### High 429 Rate

Check if legitimate traffic is being rate limited:

```python
# Get current usage
usage = await rate_limiter.get_current_usage(identifier, limit_type)
print(f"Minute: {usage['minute']}, Hour: {usage['hour']}")
```

### Redis Connection Issues

Check Redis health:

```bash
curl http://localhost:8000/health/redis
```

### IP Extraction Issues

Verify proxy headers are being set correctly:

```bash
curl -i -H "X-Forwarded-For: 1.2.3.4" http://localhost:8000/api/test
# Check logs for extracted IP
```

## Future Enhancements

- **Rate limit exemptions** for specific users/IPs
- **Dynamic rate limits** based on system load
- **Rate limit analytics** dashboard
- **Burst allowance** for occasional spikes
- **Whitelist/blacklist** IP ranges
