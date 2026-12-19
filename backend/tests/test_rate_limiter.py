"""
Unit tests for Rate Limiter with endpoint-specific rate limiting.

Tests cover:
- Tier-based rate limiting (Free, Pro, Enterprise)
- Endpoint-specific rate limiting for expensive operations
- Combined tier + endpoint limit enforcement
- IP-based rate limiting for unauthenticated requests
- Sliding window algorithm correctness
- Redis key TTL management
- Graceful degradation when Redis unavailable

Requirements: 7.1-7.8, 8.1-8.5, 9.1-9.4, 24.3
"""

import pytest
import time
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone
from uuid import uuid4, UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from services.rate_limiter import (
    RateLimiter,
    RateLimitResult,
    TierLimits,
    EndpointLimits
)
from models_billing import PlanTier, Subscription


@pytest.fixture
def mock_redis():
    """Mock Redis client for testing"""
    redis_mock = AsyncMock(spec=Redis)
    redis_mock.pipeline = MagicMock()
    
    # Mock pipeline
    pipeline_mock = AsyncMock()
    pipeline_mock.execute = AsyncMock(return_value=[None, 0])  # [zremrangebyscore result, zcard result]
    pipeline_mock.zremrangebyscore = MagicMock(return_value=pipeline_mock)
    pipeline_mock.zcard = MagicMock(return_value=pipeline_mock)
    
    redis_mock.pipeline.return_value = pipeline_mock
    redis_mock.zadd = AsyncMock()
    redis_mock.expire = AsyncMock()
    redis_mock.zrange = AsyncMock(return_value=[])
    redis_mock.zcount = AsyncMock(return_value=0)
    redis_mock.delete = AsyncMock()
    
    return redis_mock


@pytest.fixture
def mock_db():
    """Mock database session"""
    db_mock = MagicMock(spec=Session)
    return db_mock


@pytest.fixture
def rate_limiter(mock_redis, mock_db):
    """Create RateLimiter instance with mocked dependencies"""
    return RateLimiter(redis_client=mock_redis, db=mock_db)


class TestEndpointLimitsConfiguration:
    """Test endpoint-specific rate limit configuration"""
    
    def test_endpoint_limits_defined_for_blockchain_analysis(self, rate_limiter):
        """Test blockchain analysis endpoints have 5 req/min limit (Requirement 8.2)"""
        # Check /api/analysis/analyze
        limits = rate_limiter.get_endpoint_limits("/api/analysis/analyze")
        assert limits is not None
        assert limits.requests_per_minute == 5
        assert limits.requests_per_hour == 50
        
        # Check /api/analysis/deep-analyze
        limits = rate_limiter.get_endpoint_limits("/api/analysis/deep-analyze")
        assert limits is not None
        assert limits.requests_per_minute == 5
    
    def test_endpoint_limits_defined_for_report_generation(self, rate_limiter):
        """Test report generation endpoints have 10 req/hr limit (Requirement 8.3)"""
        limits = rate_limiter.get_endpoint_limits("/api/reports/generate")
        assert limits is not None
        assert limits.requests_per_hour == 10
    
    def test_endpoint_without_limits_returns_none(self, rate_limiter):
        """Test endpoints without specific limits return None"""
        limits = rate_limiter.get_endpoint_limits("/api/users/profile")
        assert limits is None
    
    def test_get_endpoint_limits_is_synchronous(self, rate_limiter):
        """Test get_endpoint_limits is a synchronous method"""
        # Should not need to await
        limits = rate_limiter.get_endpoint_limits("/api/analysis/analyze")
        assert isinstance(limits, EndpointLimits)


class TestTierBasedRateLimiting:
    """Test organization tier-based rate limiting"""
    
    @pytest.mark.asyncio
    async def test_free_tier_limits(self, rate_limiter, mock_db):
        """Test Free tier: 10 req/min, 100 req/hr (Requirement 7.1)"""
        org_id = uuid4()
        
        # Mock subscription query
        mock_subscription = MagicMock()
        mock_subscription.plan_tier = PlanTier.FREE
        mock_db.query.return_value.filter.return_value.first.return_value = mock_subscription
        
        limits = await rate_limiter.get_tier_limits(org_id)
        
        assert limits.requests_per_minute == 10
        assert limits.requests_per_hour == 100
        assert limits.requests_per_day == 1000
    
    @pytest.mark.asyncio
    async def test_pro_tier_limits(self, rate_limiter, mock_db):
        """Test Pro tier: 60 req/min, 1000 req/hr (Requirement 7.2)"""
        org_id = uuid4()
        
        mock_subscription = MagicMock()
        mock_subscription.plan_tier = PlanTier.PRO
        mock_db.query.return_value.filter.return_value.first.return_value = mock_subscription
        
        limits = await rate_limiter.get_tier_limits(org_id)
        
        assert limits.requests_per_minute == 60
        assert limits.requests_per_hour == 1000
        assert limits.requests_per_day == 10000
    
    @pytest.mark.asyncio
    async def test_enterprise_tier_limits(self, rate_limiter, mock_db):
        """Test Enterprise tier: 300 req/min, unlimited daily (Requirement 7.3)"""
        org_id = uuid4()
        
        mock_subscription = MagicMock()
        mock_subscription.plan_tier = PlanTier.ENTERPRISE
        mock_db.query.return_value.filter.return_value.first.return_value = mock_subscription
        
        limits = await rate_limiter.get_tier_limits(org_id)
        
        assert limits.requests_per_minute == 300
        assert limits.requests_per_hour == 5000
        assert limits.requests_per_day == -1  # Unlimited
    
    @pytest.mark.asyncio
    async def test_no_subscription_defaults_to_free(self, rate_limiter, mock_db):
        """Test organizations without subscription default to Free tier"""
        org_id = uuid4()
        
        # No subscription found
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        limits = await rate_limiter.get_tier_limits(org_id)
        
        assert limits.requests_per_minute == 10
        assert limits.requests_per_hour == 100


class TestEndpointSpecificRateLimiting:
    """Test endpoint-specific rate limiting overrides"""
    
    @pytest.mark.asyncio
    async def test_endpoint_specific_check_for_expensive_operation(self, rate_limiter, mock_redis):
        """Test endpoint-specific limits are enforced (Requirement 8.2)"""
        org_id = str(uuid4())
        endpoint = "/api/analysis/analyze"
        
        # Simulate 0 requests in current window
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.return_value = [None, 0]
        
        result = await rate_limiter.check_rate_limit(
            identifier=org_id,
            limit_type="endpoint",
            endpoint=endpoint
        )
        
        assert result.allowed is True
        assert result.limit == 5  # Endpoint-specific limit
    
    @pytest.mark.asyncio
    async def test_endpoint_limit_exceeded(self, rate_limiter, mock_redis):
        """Test endpoint-specific limit rejection when exceeded"""
        org_id = str(uuid4())
        endpoint = "/api/analysis/analyze"
        
        # Simulate 5 requests already in window (at limit)
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.return_value = [None, 5]
        
        # Mock oldest entry for retry calculation
        current_time = time.time()
        mock_redis.zrange.return_value = [(f"{current_time-30}:123", current_time-30)]
        
        result = await rate_limiter.check_rate_limit(
            identifier=org_id,
            limit_type="endpoint",
            endpoint=endpoint
        )
        
        assert result.allowed is False
        assert result.remaining == 0
        assert result.retry_after_seconds is not None
        assert result.retry_after_seconds > 0


class TestCombinedRateLimiting:
    """Test combined tier + endpoint rate limiting (Requirement 8.5)"""
    
    @pytest.mark.asyncio
    async def test_both_limits_checked_tier_exceeded_first(self, rate_limiter, mock_redis, mock_db):
        """Test tier limit rejected before checking endpoint limit"""
        org_id = str(uuid4())
        endpoint = "/api/analysis/analyze"
        
        # Mock Pro tier subscription
        mock_subscription = MagicMock()
        mock_subscription.plan_tier = PlanTier.PRO
        mock_db.query.return_value.filter.return_value.first.return_value = mock_subscription
        
        # Simulate tier limit exceeded (60 requests in minute window)
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.return_value = [None, 60]
        
        current_time = time.time()
        mock_redis.zrange.return_value = [(f"{current_time-30}:123", current_time-30)]
        
        result = await rate_limiter.check_combined_rate_limit(
            org_id=org_id,
            endpoint=endpoint
        )
        
        assert result.allowed is False
        assert result.limit == 60  # Tier limit
    
    @pytest.mark.asyncio
    async def test_both_limits_checked_endpoint_exceeded_after_tier_passes(self, rate_limiter, mock_redis, mock_db):
        """Test endpoint limit rejected even when tier limit passes (Requirement 8.5)"""
        org_id = str(uuid4())
        endpoint = "/api/analysis/analyze"
        
        # Mock Pro tier subscription (60/min tier limit)
        mock_subscription = MagicMock()
        mock_subscription.plan_tier = PlanTier.PRO
        mock_db.query.return_value.filter.return_value.first.return_value = mock_subscription
        
        # Setup mock to return different values for tier vs endpoint checks
        # Each check has 3 windows (minute, hour, day), but we reject on first window
        pipeline_mock = mock_redis.pipeline.return_value
        
        # Tier check: 10 requests in minute window (passes - within 60/min)
        # Endpoint check: 5 requests in minute window (fails - at 5/min limit)
        call_count = [0]
        
        def execute_side_effect():
            call_count[0] += 1
            if call_count[0] == 1:
                # Tier minute check: 10 requests (passes)
                return [None, 10]
            elif call_count[0] == 2:
                # Tier hour check: passes
                return [None, 50]
            elif call_count[0] == 3:
                # Tier day check: passes
                return [None, 500]
            elif call_count[0] == 4:
                # Endpoint minute check: 5 requests (at limit)
                return [None, 5]
            else:
                return [None, 0]
        
        pipeline_mock.execute.side_effect = execute_side_effect
        
        current_time = time.time()
        mock_redis.zrange.return_value = [(f"{current_time-30}:123", current_time-30)]
        
        result = await rate_limiter.check_combined_rate_limit(
            org_id=str(org_id),
            endpoint=endpoint
        )
        
        assert result.allowed is False
        assert result.limit == 5  # Endpoint-specific limit
    
    @pytest.mark.asyncio
    async def test_both_limits_pass_returns_success(self, rate_limiter, mock_redis, mock_db):
        """Test request allowed when both tier and endpoint limits pass"""
        org_id = str(uuid4())
        endpoint = "/api/analysis/analyze"
        
        # Mock Pro tier subscription
        mock_subscription = MagicMock()
        mock_subscription.plan_tier = PlanTier.PRO
        mock_db.query.return_value.filter.return_value.first.return_value = mock_subscription
        
        # Setup mock: both checks pass
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.side_effect = [
            [None, 5],   # Tier check: 5 requests (well within 60/min)
            [None, 2],   # Endpoint check: 2 requests (within 5/min)
        ]
        
        result = await rate_limiter.check_combined_rate_limit(
            org_id=org_id,
            endpoint=endpoint
        )
        
        assert result.allowed is True
        assert result.remaining >= 0
    
    @pytest.mark.asyncio
    async def test_endpoint_without_specific_limits_only_checks_tier(self, rate_limiter, mock_redis, mock_db):
        """Test endpoints without specific limits only check tier limits"""
        org_id = str(uuid4())
        endpoint = "/api/users/profile"  # No specific limits
        
        # Mock Free tier subscription
        mock_subscription = MagicMock()
        mock_subscription.plan_tier = PlanTier.FREE
        mock_db.query.return_value.filter.return_value.first.return_value = mock_subscription
        
        # Only tier check should happen
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.return_value = [None, 5]  # 5 requests (within 10/min)
        
        result = await rate_limiter.check_combined_rate_limit(
            org_id=org_id,
            endpoint=endpoint
        )
        
        assert result.allowed is True
        assert result.limit == 10  # Free tier minute limit


class TestIPBasedRateLimiting:
    """Test IP-based rate limiting for unauthenticated requests"""
    
    @pytest.mark.asyncio
    async def test_ip_rate_limiting_enforced(self, rate_limiter, mock_redis):
        """Test IP-based rate limiting: 20 req/min (Requirement 9.2)"""
        ip_address = "192.168.1.100"
        
        # Simulate 0 requests
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.return_value = [None, 0]
        
        result = await rate_limiter.check_rate_limit(
            identifier=ip_address,
            limit_type="ip",
            endpoint=None
        )
        
        assert result.allowed is True
        assert result.limit == 20  # IP limit per minute
    
    @pytest.mark.asyncio
    async def test_ip_limit_exceeded(self, rate_limiter, mock_redis):
        """Test IP rate limit rejection when exceeded"""
        ip_address = "192.168.1.100"
        
        # Simulate 20 requests (at limit)
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.return_value = [None, 20]
        
        current_time = time.time()
        mock_redis.zrange.return_value = [(f"{current_time-30}:123", current_time-30)]
        
        result = await rate_limiter.check_rate_limit(
            identifier=ip_address,
            limit_type="ip",
            endpoint=None
        )
        
        assert result.allowed is False
        assert result.remaining == 0


class TestSlidingWindowAlgorithm:
    """Test sliding window algorithm correctness"""
    
    @pytest.mark.asyncio
    async def test_old_requests_are_cleaned_up(self, rate_limiter, mock_redis):
        """Test sliding window removes old entries (Requirement 24.3)"""
        org_id = str(uuid4())
        
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.return_value = [None, 5]
        
        await rate_limiter.check_rate_limit(
            identifier=org_id,
            limit_type="tier",
            endpoint=None
        )
        
        # Verify zremrangebyscore was called to clean old entries
        assert pipeline_mock.zremrangebyscore.called
    
    @pytest.mark.asyncio
    async def test_redis_key_ttl_set_correctly(self, rate_limiter, mock_redis):
        """Test Redis keys have appropriate TTL (window + buffer)"""
        org_id = str(uuid4())
        
        pipeline_mock = mock_redis.pipeline.return_value
        pipeline_mock.execute.return_value = [None, 0]
        
        await rate_limiter.check_rate_limit(
            identifier=org_id,
            limit_type="tier",
            endpoint=None
        )
        
        # Verify TTL was set - should be called for each window (minute, hour, day)
        # Check that expire was called at least once
        assert mock_redis.expire.called
        
        # The TTL values should be window_seconds + 60 buffer
        # For minute: 60 + 60 = 120
        # For hour: 3600 + 60 = 3660
        # For day: 86400 + 60 = 86460
        call_args_list = [call[0][1] for call in mock_redis.expire.call_args_list]
        assert 120 in call_args_list or 3660 in call_args_list or 86460 in call_args_list


class TestGracefulDegradation:
    """Test graceful degradation when Redis unavailable"""
    
    @pytest.mark.asyncio
    async def test_allows_requests_when_redis_unavailable(self, mock_db):
        """Test requests allowed when Redis is None (Requirement 24.3)"""
        rate_limiter = RateLimiter(redis_client=None, db=mock_db)
        
        result = await rate_limiter.check_rate_limit(
            identifier=str(uuid4()),
            limit_type="tier",
            endpoint=None
        )
        
        assert result.allowed is True
    
    @pytest.mark.asyncio
    async def test_combined_check_allows_when_redis_unavailable(self, mock_db):
        """Test combined check gracefully degrades"""
        rate_limiter = RateLimiter(redis_client=None, db=mock_db)
        
        result = await rate_limiter.check_combined_rate_limit(
            org_id=str(uuid4()),
            endpoint="/api/analysis/analyze"
        )
        
        assert result.allowed is True
    
    @pytest.mark.asyncio
    async def test_redis_error_allows_request(self, rate_limiter, mock_redis):
        """Test Redis errors are caught and allow request"""
        org_id = str(uuid4())
        
        # Simulate Redis error
        mock_redis.pipeline.side_effect = RedisError("Connection failed")
        
        result = await rate_limiter.check_rate_limit(
            identifier=org_id,
            limit_type="tier",
            endpoint=None
        )
        
        assert result.allowed is True


class TestRateLimitReset:
    """Test rate limit counter reset (admin function)"""
    
    @pytest.mark.asyncio
    async def test_reset_counter_deletes_all_windows(self, rate_limiter, mock_redis):
        """Test reset removes all window counters"""
        org_id = str(uuid4())
        
        await rate_limiter.reset_counter(
            identifier=org_id,
            limit_type="tier"
        )
        
        # Verify delete was called for all windows (minute, hour, day)
        assert mock_redis.delete.call_count == 3


class TestCurrentUsageTracking:
    """Test current usage retrieval"""
    
    @pytest.mark.asyncio
    async def test_get_current_usage_returns_all_windows(self, rate_limiter, mock_redis):
        """Test current usage returns counts for all windows"""
        org_id = str(uuid4())
        
        mock_redis.zcount.return_value = 5
        
        usage = await rate_limiter.get_current_usage(
            identifier=org_id,
            limit_type="tier"
        )
        
        assert "minute" in usage
        assert "hour" in usage
        assert "day" in usage
        assert usage["minute"] == 5
        assert usage["hour"] == 5
        assert usage["day"] == 5
