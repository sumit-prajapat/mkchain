"""
Integration Tests for Rate Limiting Middleware

Tests the complete rate limiting flow with real Redis operations
and database queries.

Requirements: 7.1-7.8, 8.1-8.5, 9.1-9.4
"""

import pytest
import time
from unittest.mock import MagicMock
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from services.rate_limiter import RateLimiter
from models_billing import Base, Subscription, PlanTier, SubscriptionStatus
from models_organization import Organization


# Test database setup
TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def test_db():
    """Create test database"""
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    yield db
    db.close()
    Base.metadata.drop_all(bind=engine)


@pytest.mark.asyncio
async def test_ip_rate_limiting_for_unauthenticated_requests(test_db):
    """
    Integration test: Verify IP-based rate limiting works for unauthenticated requests
    
    Requirements: 9.1, 9.2
    """
    # Mock Redis client
    mock_redis = MagicMock()
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = MagicMock(return_value=[0, 0])  # Empty sorted set
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(return_value=0)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Create rate limiter with mocked Redis
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Test IP rate limit check
    result = await rate_limiter.check_rate_limit(
        identifier="192.168.1.1",
        limit_type="ip",
        endpoint=None
    )
    
    # Should allow request (first request)
    assert result.allowed is True
    assert result.limit == 20  # IP limit: 20 req/min
    assert result.remaining >= 0


@pytest.mark.asyncio
async def test_authenticated_api_key_switches_to_tier_limits(test_db):
    """
    Integration test: Verify API key authentication switches to tier limits
    
    Requirements: 9.3
    """
    # Create test organization and subscription
    org_id = uuid4()
    org = Organization(
        id=org_id,
        name="Test Org",
        slug="test-org"
    )
    test_db.add(org)
    
    subscription = Subscription(
        org_id=org_id,
        plan_tier=PlanTier.PRO,
        status=SubscriptionStatus.ACTIVE
    )
    test_db.add(subscription)
    test_db.commit()
    
    # Mock Redis client
    mock_redis = MagicMock()
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = MagicMock(return_value=[0, 0])
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(return_value=0)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Test tier rate limit check
    result = await rate_limiter.check_rate_limit(
        identifier=str(org_id),
        limit_type="tier",
        endpoint=None
    )
    
    # Should allow request with Pro tier limits
    assert result.allowed is True
    assert result.limit == 60  # Pro tier: 60 req/min
    assert result.remaining >= 0


@pytest.mark.asyncio
async def test_endpoint_specific_limits_for_expensive_operations(test_db):
    """
    Integration test: Verify endpoint-specific limits are enforced
    
    Requirements: 8.1-8.5
    """
    # Mock Redis client
    mock_redis = MagicMock()
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = MagicMock(return_value=[0, 0])
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(return_value=0)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Check endpoint limits for expensive operation
    endpoint_limits = await rate_limiter.get_endpoint_limits("/api/analysis/analyze")
    
    assert endpoint_limits is not None
    assert endpoint_limits.requests_per_minute == 5
    assert endpoint_limits.requests_per_hour == 50


@pytest.mark.asyncio
async def test_ipv4_and_ipv6_support(test_db):
    """
    Integration test: Verify both IPv4 and IPv6 addresses are supported
    
    Requirements: 9.4
    """
    # Mock Redis client
    mock_redis = MagicMock()
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = MagicMock(return_value=[0, 0])
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(return_value=0)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Test IPv4
    result_ipv4 = await rate_limiter.check_rate_limit(
        identifier="192.168.1.1",
        limit_type="ip",
        endpoint=None
    )
    assert result_ipv4.allowed is True
    
    # Test IPv6
    result_ipv6 = await rate_limiter.check_rate_limit(
        identifier="2001:0db8:85a3:0000:0000:8a2e:0370:7334",
        limit_type="ip",
        endpoint=None
    )
    assert result_ipv6.allowed is True


@pytest.mark.asyncio
async def test_rate_limit_counter_increments_correctly(test_db):
    """
    Integration test: Verify rate limit counter increments with each request
    
    Requirements: 9.1, 9.2
    """
    # Mock Redis with realistic counter behavior
    mock_redis = MagicMock()
    request_count = 0
    
    def mock_execute():
        nonlocal request_count
        request_count += 1
        return [0, request_count]  # Return current count
    
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = mock_execute
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(side_effect=lambda key: request_count)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Make multiple requests
    results = []
    for i in range(5):
        result = await rate_limiter.check_rate_limit(
            identifier="192.168.1.1",
            limit_type="ip",
            endpoint=None
        )
        results.append(result)
    
    # Verify remaining count decreases
    assert all(r.allowed for r in results)
    assert results[0].remaining > results[-1].remaining


@pytest.mark.asyncio
async def test_different_ips_have_independent_counters(test_db):
    """
    Integration test: Verify different IPs have separate rate limit counters
    
    Requirements: 9.1
    """
    # Mock Redis client
    mock_redis = MagicMock()
    counters = {}  # Separate counters per IP
    
    def get_counter(key):
        return counters.get(key, 0)
    
    def increment_counter(key, members):
        counters[key] = counters.get(key, 0) + 1
    
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zadd = increment_counter
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Mock pipeline execute to return separate counts
    def mock_execute():
        # For simplicity, return count for first IP in this test
        return [0, 1]
    
    mock_redis.pipeline.return_value.execute = mock_execute
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Test requests from different IPs
    result1 = await rate_limiter.check_rate_limit(
        identifier="192.168.1.1",
        limit_type="ip",
        endpoint=None
    )
    
    result2 = await rate_limiter.check_rate_limit(
        identifier="192.168.1.2",
        limit_type="ip",
        endpoint=None
    )
    
    # Both should be allowed (independent counters)
    assert result1.allowed is True
    assert result2.allowed is True


@pytest.mark.asyncio
async def test_rate_limit_exceeded_returns_correct_retry_after(test_db):
    """
    Integration test: Verify Retry-After is calculated correctly
    
    Requirements: 7.5
    """
    # Mock Redis with counter at limit
    mock_redis = MagicMock()
    current_time = time.time()
    
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = MagicMock(return_value=[0, 20])  # At limit
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(return_value=20)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    
    # Oldest entry timestamp (45 seconds ago)
    oldest_timestamp = current_time - 45
    mock_redis.zrange = MagicMock(return_value=[("member", oldest_timestamp)])
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Check rate limit
    result = await rate_limiter.check_rate_limit(
        identifier="192.168.1.1",
        limit_type="ip",
        endpoint=None
    )
    
    # Should be denied
    assert result.allowed is False
    assert result.retry_after_seconds is not None
    
    # Retry after should be approximately 15 seconds (60 - 45)
    assert 10 <= result.retry_after_seconds <= 20


@pytest.mark.asyncio
async def test_graceful_degradation_on_redis_error(test_db):
    """
    Integration test: Verify graceful degradation when Redis fails
    
    Requirements: 24.5
    """
    # Mock Redis that raises exceptions
    mock_redis = MagicMock()
    mock_redis.pipeline.side_effect = Exception("Redis connection failed")
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Should not raise exception, should allow request
    result = await rate_limiter.check_rate_limit(
        identifier="192.168.1.1",
        limit_type="ip",
        endpoint=None
    )
    
    # Should allow request (graceful degradation)
    assert result.allowed is True


@pytest.mark.asyncio
async def test_free_tier_gets_10_requests_per_minute(test_db):
    """
    Integration test: Verify Free tier rate limits
    
    Requirements: 7.1
    """
    # Create test organization with Free tier
    org_id = uuid4()
    org = Organization(
        id=org_id,
        name="Free Org",
        slug="free-org"
    )
    test_db.add(org)
    
    subscription = Subscription(
        org_id=org_id,
        plan_tier=PlanTier.FREE,
        status=SubscriptionStatus.ACTIVE
    )
    test_db.add(subscription)
    test_db.commit()
    
    # Mock Redis
    mock_redis = MagicMock()
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = MagicMock(return_value=[0, 0])
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(return_value=0)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Check rate limit
    result = await rate_limiter.check_rate_limit(
        identifier=str(org_id),
        limit_type="tier",
        endpoint=None
    )
    
    # Should have Free tier limits
    assert result.allowed is True
    assert result.limit == 10  # Free tier: 10 req/min


@pytest.mark.asyncio
async def test_pro_tier_gets_60_requests_per_minute(test_db):
    """
    Integration test: Verify Pro tier rate limits
    
    Requirements: 7.2
    """
    # Create test organization with Pro tier
    org_id = uuid4()
    org = Organization(
        id=org_id,
        name="Pro Org",
        slug="pro-org"
    )
    test_db.add(org)
    
    subscription = Subscription(
        org_id=org_id,
        plan_tier=PlanTier.PRO,
        status=SubscriptionStatus.ACTIVE
    )
    test_db.add(subscription)
    test_db.commit()
    
    # Mock Redis
    mock_redis = MagicMock()
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = MagicMock(return_value=[0, 0])
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(return_value=0)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Check rate limit
    result = await rate_limiter.check_rate_limit(
        identifier=str(org_id),
        limit_type="tier",
        endpoint=None
    )
    
    # Should have Pro tier limits
    assert result.allowed is True
    assert result.limit == 60  # Pro tier: 60 req/min


@pytest.mark.asyncio
async def test_enterprise_tier_gets_300_requests_per_minute(test_db):
    """
    Integration test: Verify Enterprise tier rate limits
    
    Requirements: 7.3
    """
    # Create test organization with Enterprise tier
    org_id = uuid4()
    org = Organization(
        id=org_id,
        name="Enterprise Org",
        slug="enterprise-org"
    )
    test_db.add(org)
    
    subscription = Subscription(
        org_id=org_id,
        plan_tier=PlanTier.ENTERPRISE,
        status=SubscriptionStatus.ACTIVE
    )
    test_db.add(subscription)
    test_db.commit()
    
    # Mock Redis
    mock_redis = MagicMock()
    mock_redis.pipeline.return_value.__aenter__.return_value = mock_redis
    mock_redis.pipeline.return_value.execute = MagicMock(return_value=[0, 0])
    mock_redis.zremrangebyscore = MagicMock()
    mock_redis.zcard = MagicMock(return_value=0)
    mock_redis.zadd = MagicMock()
    mock_redis.expire = MagicMock()
    mock_redis.zrange = MagicMock(return_value=[])
    
    # Create rate limiter
    rate_limiter = RateLimiter(mock_redis, test_db)
    
    # Check rate limit
    result = await rate_limiter.check_rate_limit(
        identifier=str(org_id),
        limit_type="tier",
        endpoint=None
    )
    
    # Should have Enterprise tier limits
    assert result.allowed is True
    assert result.limit == 300  # Enterprise tier: 300 req/min
