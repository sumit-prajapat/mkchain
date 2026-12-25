"""
Unit Tests for Rate Limiting Middleware

Tests rate limiting middleware with focus on:
- IP-based rate limiting for unauthenticated requests
- Organization tier-based rate limiting for authenticated requests
- Endpoint-specific rate limiting
- IPv4 and IPv6 support
- Rate limit headers
- Graceful degradation

Requirements: 7.1-7.8, 8.1-8.5, 9.1-9.4
"""

import pytest
import time
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from fastapi import Request, Response
from fastapi.responses import JSONResponse

from middleware.rate_limit import (
    rate_limit_middleware,
    get_client_ip,
    get_rate_limit_identifier
)
from services.rate_limiter import RateLimitResult


class MockRequest:
    """Mock FastAPI Request for testing"""
    
    def __init__(self, path="/api/test", headers=None, client_host="192.168.1.1"):
        self.url = Mock()
        self.url.path = path
        self.headers = headers or {}
        self.client = Mock()
        self.client.host = client_host
        self.state = Mock()
        # Default: no authentication
        self.state.organization_id = None
        self.state.is_api_key_auth = False


@pytest.mark.asyncio
async def test_unauthenticated_request_uses_ip_rate_limiting():
    """
    Test that unauthenticated requests use IP-based rate limiting.
    
    Requirements: 9.1, 9.2
    """
    request = MockRequest(path="/api/analysis/test", client_host="192.168.1.100")
    
    # Should use IP address as identifier
    identifier, limit_type = get_rate_limit_identifier(request)
    
    assert identifier == "192.168.1.100"
    assert limit_type == "ip"


@pytest.mark.asyncio
async def test_authenticated_api_key_uses_tier_rate_limiting():
    """
    Test that authenticated API key requests use organization tier rate limiting.
    
    Requirements: 9.3
    """
    request = MockRequest(path="/api/analysis/test", client_host="192.168.1.100")
    request.state.is_api_key_auth = True
    request.state.organization_id = "550e8400-e29b-41d4-a716-446655440000"
    
    # Should use org_id as identifier
    identifier, limit_type = get_rate_limit_identifier(request)
    
    assert identifier == "550e8400-e29b-41d4-a716-446655440000"
    assert limit_type == "tier"


@pytest.mark.asyncio
async def test_authenticated_jwt_uses_tier_rate_limiting():
    """
    Test that authenticated JWT requests use organization tier rate limiting.
    
    Requirements: 9.3
    """
    request = MockRequest(path="/api/analysis/test", client_host="192.168.1.100")
    request.state.organization_id = "550e8400-e29b-41d4-a716-446655440000"
    
    # Should use org_id as identifier
    identifier, limit_type = get_rate_limit_identifier(request)
    
    assert identifier == "550e8400-e29b-41d4-a716-446655440000"
    assert limit_type == "tier"


@pytest.mark.asyncio
async def test_ipv4_address_extraction():
    """
    Test IPv4 address extraction from request.
    
    Requirements: 9.4
    """
    request = MockRequest(client_host="192.168.1.1")
    ip = get_client_ip(request)
    
    assert ip == "192.168.1.1"


@pytest.mark.asyncio
async def test_ipv6_address_extraction():
    """
    Test IPv6 address extraction from request.
    
    Requirements: 9.4
    """
    request = MockRequest(client_host="2001:0db8:85a3:0000:0000:8a2e:0370:7334")
    ip = get_client_ip(request)
    
    assert ip == "2001:0db8:85a3:0000:0000:8a2e:0370:7334"


@pytest.mark.asyncio
async def test_x_forwarded_for_header_takes_precedence():
    """
    Test that X-Forwarded-For header is used when present (proxy support).
    
    Requirements: 9.4
    """
    request = MockRequest(
        client_host="10.0.0.1",
        headers={"X-Forwarded-For": "203.0.113.1, 198.51.100.1"}
    )
    ip = get_client_ip(request)
    
    # Should use first IP in X-Forwarded-For chain (client IP)
    assert ip == "203.0.113.1"


@pytest.mark.asyncio
async def test_x_real_ip_header():
    """
    Test that X-Real-IP header is used when X-Forwarded-For is not present.
    
    Requirements: 9.4
    """
    request = MockRequest(
        client_host="10.0.0.1",
        headers={"X-Real-IP": "203.0.113.2"}
    )
    ip = get_client_ip(request)
    
    assert ip == "203.0.113.2"


@pytest.mark.asyncio
async def test_ip_rate_limit_enforced_20_per_minute():
    """
    Test that IP-based rate limiting enforces 20 req/min limit.
    
    Requirements: 9.2
    """
    request = MockRequest(path="/api/analysis/test", client_host="192.168.1.1")
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Mock Redis and rate limiter
    with patch('middleware.rate_limit.get_redis') as mock_redis, \
         patch('middleware.rate_limit.SessionLocal') as mock_session:
        
        mock_redis.return_value = MagicMock()
        mock_session.return_value = MagicMock()
        
        with patch('middleware.rate_limit.RateLimiter') as MockRateLimiter:
            mock_limiter = MockRateLimiter.return_value
            
            # Simulate rate limit exceeded (20 req/min for IP)
            mock_limiter.check_rate_limit = AsyncMock(return_value=RateLimitResult(
                allowed=False,
                remaining=0,
                limit=20,
                reset_at=int(time.time()) + 60,
                retry_after_seconds=45
            ))
            mock_limiter.get_endpoint_limits = AsyncMock(return_value=None)
            
            # Call middleware
            response = await rate_limit_middleware(request, call_next)
            
            # Should return 429
            assert response.status_code == 429
            
            # Check headers
            assert response.headers["X-RateLimit-Limit"] == "20"
            assert response.headers["X-RateLimit-Remaining"] == "0"
            assert response.headers["Retry-After"] == "45"


@pytest.mark.asyncio
async def test_authenticated_request_switches_to_tier_limits():
    """
    Test that providing API key switches from IP limits to tier limits.
    
    Requirements: 9.3
    """
    request = MockRequest(path="/api/analysis/test", client_host="192.168.1.1")
    request.state.is_api_key_auth = True
    request.state.organization_id = "550e8400-e29b-41d4-a716-446655440000"
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Mock Redis and rate limiter
    with patch('middleware.rate_limit.get_redis') as mock_redis, \
         patch('middleware.rate_limit.SessionLocal') as mock_session:
        
        mock_redis.return_value = MagicMock()
        mock_session.return_value = MagicMock()
        
        with patch('middleware.rate_limit.RateLimiter') as MockRateLimiter:
            mock_limiter = MockRateLimiter.return_value
            
            # Simulate tier-based limit (60 req/min for Pro tier, for example)
            mock_limiter.check_rate_limit = AsyncMock(return_value=RateLimitResult(
                allowed=True,
                remaining=45,
                limit=60,
                reset_at=int(time.time()) + 60
            ))
            mock_limiter.get_endpoint_limits = Mock(return_value=None)
            
            # Call middleware
            response = await rate_limit_middleware(request, call_next)
            
            # Should succeed with tier limits
            assert response.status_code == 200
            assert response.headers["X-RateLimit-Limit"] == "60"
            assert response.headers["X-RateLimit-Remaining"] == "45"
            
            # Verify rate limiter was called with tier type
            mock_limiter.check_rate_limit.assert_called_with(
                identifier="550e8400-e29b-41d4-a716-446655440000",
                limit_type="tier",
                endpoint=None
            )


@pytest.mark.asyncio
async def test_endpoint_specific_rate_limit_overrides():
    """
    Test that endpoint-specific limits are checked in addition to tier limits.
    
    Requirements: 8.1-8.5
    """
    request = MockRequest(
        path="/api/analysis/analyze",
        client_host="192.168.1.1"
    )
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Mock Redis and rate limiter
    with patch('middleware.rate_limit.get_redis') as mock_redis, \
         patch('middleware.rate_limit.SessionLocal') as mock_session:
        
        mock_redis.return_value = MagicMock()
        mock_session.return_value = MagicMock()
        
        with patch('middleware.rate_limit.RateLimiter') as MockRateLimiter:
            mock_limiter = MockRateLimiter.return_value
            
            # Tier limit OK
            mock_limiter.check_rate_limit = AsyncMock(side_effect=[
                # First call: tier check passes
                RateLimitResult(
                    allowed=True,
                    remaining=15,
                    limit=20,
                    reset_at=int(time.time()) + 60
                ),
                # Second call: endpoint check fails (5 req/min for expensive endpoint)
                RateLimitResult(
                    allowed=False,
                    remaining=0,
                    limit=5,
                    reset_at=int(time.time()) + 60,
                    retry_after_seconds=30
                )
            ])
            
            # Simulate endpoint has specific limits
            from services.rate_limiter import EndpointLimits
            mock_limiter.get_endpoint_limits = AsyncMock(return_value=EndpointLimits(
                requests_per_minute=5,
                requests_per_hour=50
            ))
            
            # Call middleware
            response = await rate_limit_middleware(request, call_next)
            
            # Should return 429 due to endpoint limit
            assert response.status_code == 429
            
            # Check that both tier and endpoint checks were called
            assert mock_limiter.check_rate_limit.call_count == 2


@pytest.mark.asyncio
async def test_rate_limit_headers_added_to_successful_response():
    """
    Test that rate limit headers are added to successful responses.
    
    Requirements: 7.6, 7.7
    """
    request = MockRequest(path="/api/test", client_host="192.168.1.1")
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Mock Redis and rate limiter
    with patch('middleware.rate_limit.get_redis') as mock_redis, \
         patch('middleware.rate_limit.SessionLocal') as mock_session:
        
        mock_redis.return_value = MagicMock()
        mock_session.return_value = MagicMock()
        
        with patch('middleware.rate_limit.RateLimiter') as MockRateLimiter:
            mock_limiter = MockRateLimiter.return_value
            
            reset_time = int(time.time()) + 60
            mock_limiter.check_rate_limit = AsyncMock(return_value=RateLimitResult(
                allowed=True,
                remaining=15,
                limit=20,
                reset_at=reset_time
            ))
            mock_limiter.get_endpoint_limits = AsyncMock(return_value=None)
            
            # Call middleware
            response = await rate_limit_middleware(request, call_next)
            
            # Check headers
            assert response.headers["X-RateLimit-Limit"] == "20"
            assert response.headers["X-RateLimit-Remaining"] == "15"
            assert response.headers["X-RateLimit-Reset"] == str(reset_time)


@pytest.mark.asyncio
async def test_health_endpoint_bypasses_rate_limiting():
    """
    Test that health check endpoints bypass rate limiting.
    
    Requirements: 24.5
    """
    request = MockRequest(path="/health")
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Don't mock Redis - it shouldn't be called for health endpoints
    with patch('middleware.rate_limit.get_redis') as mock_redis:
        mock_redis.return_value = None  # Simulate Redis unavailable
        
        # Call middleware
        response = await rate_limit_middleware(request, call_next)
        
        # Should bypass and succeed
        assert response.status_code == 200
        
        # Redis should not have been called
        mock_redis.assert_not_called()


@pytest.mark.asyncio
async def test_webhook_endpoint_bypasses_rate_limiting():
    """
    Test that webhook endpoints bypass rate limiting.
    
    Requirements: 24.5
    """
    request = MockRequest(path="/api/billing/webhooks/stripe")
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Don't mock Redis - it shouldn't be called for webhook endpoints
    with patch('middleware.rate_limit.get_redis') as mock_redis:
        mock_redis.return_value = None  # Simulate Redis unavailable
        
        # Call middleware
        response = await rate_limit_middleware(request, call_next)
        
        # Should bypass and succeed
        assert response.status_code == 200
        
        # Redis should not have been called
        mock_redis.assert_not_called()


@pytest.mark.asyncio
async def test_graceful_degradation_when_redis_unavailable():
    """
    Test that requests are allowed when Redis is unavailable (graceful degradation).
    
    Requirements: 24.5
    """
    request = MockRequest(path="/api/analysis/test", client_host="192.168.1.1")
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Mock Redis as unavailable
    with patch('middleware.rate_limit.get_redis') as mock_redis:
        mock_redis.return_value = None
        
        # Call middleware
        response = await rate_limit_middleware(request, call_next)
        
        # Should allow request despite Redis being unavailable
        assert response.status_code == 200


@pytest.mark.asyncio
async def test_different_ips_have_separate_rate_limits():
    """
    Test that different IP addresses have independent rate limit counters.
    
    Requirements: 9.1
    """
    request1 = MockRequest(path="/api/test", client_host="192.168.1.1")
    request2 = MockRequest(path="/api/test", client_host="192.168.1.2")
    
    # Get identifiers
    id1, type1 = get_rate_limit_identifier(request1)
    id2, type2 = get_rate_limit_identifier(request2)
    
    # Should be different identifiers
    assert id1 != id2
    assert id1 == "192.168.1.1"
    assert id2 == "192.168.1.2"
    assert type1 == "ip"
    assert type2 == "ip"


@pytest.mark.asyncio
async def test_retry_after_header_in_429_response():
    """
    Test that Retry-After header is included when rate limit is exceeded.
    
    Requirements: 7.5
    """
    request = MockRequest(path="/api/test", client_host="192.168.1.1")
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Mock Redis and rate limiter
    with patch('middleware.rate_limit.get_redis') as mock_redis, \
         patch('middleware.rate_limit.SessionLocal') as mock_session:
        
        mock_redis.return_value = MagicMock()
        mock_session.return_value = MagicMock()
        
        with patch('middleware.rate_limit.RateLimiter') as MockRateLimiter:
            mock_limiter = MockRateLimiter.return_value
            
            mock_limiter.check_rate_limit = AsyncMock(return_value=RateLimitResult(
                allowed=False,
                remaining=0,
                limit=20,
                reset_at=int(time.time()) + 60,
                retry_after_seconds=42
            ))
            mock_limiter.get_endpoint_limits = AsyncMock(return_value=None)
            
            # Call middleware
            response = await rate_limit_middleware(request, call_next)
            
            # Check Retry-After header
            assert "Retry-After" in response.headers
            assert response.headers["Retry-After"] == "42"


@pytest.mark.asyncio
async def test_x_ratelimit_reset_unix_timestamp():
    """
    Test that X-RateLimit-Reset header contains Unix timestamp.
    
    Requirements: 7.7
    """
    request = MockRequest(path="/api/test", client_host="192.168.1.1")
    
    # Mock call_next
    async def call_next(req):
        return Response(status_code=200, content=b"OK")
    
    # Mock Redis and rate limiter
    with patch('middleware.rate_limit.get_redis') as mock_redis, \
         patch('middleware.rate_limit.SessionLocal') as mock_session:
        
        mock_redis.return_value = MagicMock()
        mock_session.return_value = MagicMock()
        
        with patch('middleware.rate_limit.RateLimiter') as MockRateLimiter:
            mock_limiter = MockRateLimiter.return_value
            
            reset_time = 1704067200  # Fixed Unix timestamp
            mock_limiter.check_rate_limit = AsyncMock(return_value=RateLimitResult(
                allowed=True,
                remaining=10,
                limit=20,
                reset_at=reset_time
            ))
            mock_limiter.get_endpoint_limits = AsyncMock(return_value=None)
            
            # Call middleware
            response = await rate_limit_middleware(request, call_next)
            
            # Check reset timestamp
            assert response.headers["X-RateLimit-Reset"] == "1704067200"
            
            # Should be a valid Unix timestamp (can be converted to int)
            assert int(response.headers["X-RateLimit-Reset"]) == reset_time
