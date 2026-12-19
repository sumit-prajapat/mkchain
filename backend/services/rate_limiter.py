"""
Rate Limiter Service with Sliding Window Algorithm

This module provides sophisticated rate limiting using Redis sorted sets to implement
a sliding window counter algorithm. It enforces multi-tier rate limits based on
organization subscription tiers, endpoint-specific limits, and IP-based limits.

Features:
- Sliding window algorithm for accurate rate limiting
- Organization tier-based limits (Free, Pro, Enterprise)
- Endpoint-specific rate limiting for expensive operations
- IP-based rate limiting for unauthenticated requests
- Distributed rate limiting with Redis backend
- Automatic cleanup of expired counters

Requirements: 7.1-7.8, 9.1-9.4, 24.3
"""

import time
import logging
from typing import Optional, Dict, Any
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from models_billing import PlanTier, PLAN_LIMITS

logger = logging.getLogger(__name__)


@dataclass
class RateLimitResult:
    """Result of rate limit check"""
    allowed: bool
    remaining: int
    limit: int
    reset_at: int  # Unix timestamp
    retry_after_seconds: Optional[int] = None


@dataclass
class TierLimits:
    """Rate limits for a subscription tier"""
    requests_per_minute: int
    requests_per_hour: int
    requests_per_day: int


@dataclass
class EndpointLimits:
    """Endpoint-specific rate limits"""
    requests_per_minute: int
    requests_per_hour: int


class RateLimiter:
    """
    Distributed rate limiting service using Redis sorted sets.
    
    Implements sliding window algorithm for accurate rate limiting across
    multiple time windows (minute, hour, day). Supports:
    - Organization tier-based limits
    - Endpoint-specific limits for expensive operations
    - IP-based limits for unauthenticated requests
    
    Requirements: 7.1-7.8, 9.1-9.4, 24.3
    """
    
    # Tier-based rate limits
    TIER_LIMITS = {
        PlanTier.FREE: TierLimits(
            requests_per_minute=10,
            requests_per_hour=100,
            requests_per_day=1000,
        ),
        PlanTier.PRO: TierLimits(
            requests_per_minute=60,
            requests_per_hour=1000,
            requests_per_day=10000,
        ),
        PlanTier.ENTERPRISE: TierLimits(
            requests_per_minute=300,
            requests_per_hour=5000,
            requests_per_day=-1,  # Unlimited
        ),
    }
    
    # Endpoint-specific rate limits (stricter for expensive operations)
    # Requirements 8.2-8.3: Blockchain analysis 5 req/min, Report generation 10 req/hr
    ENDPOINT_LIMITS = {
        # Blockchain analysis endpoints: 5 req/min regardless of tier
        "/api/analysis/analyze": EndpointLimits(
            requests_per_minute=5,
            requests_per_hour=50,
        ),
        "/api/analysis/deep-analyze": EndpointLimits(
            requests_per_minute=5,
            requests_per_hour=50,
        ),
        # Report generation endpoints: 10 req/hr regardless of tier
        "/api/reports/generate": EndpointLimits(
            requests_per_minute=10,  # Higher minute limit to avoid blocking
            requests_per_hour=10,
        ),
    }
    
    # IP-based rate limits for unauthenticated requests
    IP_LIMITS = TierLimits(
        requests_per_minute=20,
        requests_per_hour=200,
        requests_per_day=2000,
    )
    
    def __init__(self, redis_client: Redis, db: Session):
        """
        Initialize RateLimiter with Redis and database connections.
        
        Args:
            redis_client: Redis client for storing counters
            db: Database session for querying organization tiers
        """
        self.redis = redis_client
        self.db = db
    
    async def check_rate_limit(
        self,
        identifier: str,
        limit_type: str,
        endpoint: Optional[str] = None
    ) -> RateLimitResult:
        """
        Check if request is within rate limit using sliding window algorithm.
        
        This is the main entry point for rate limit checking. It evaluates both
        tier-based limits and endpoint-specific limits (if applicable), returning
        the most restrictive result.
        
        Per Requirement 8.5: Evaluates BOTH tier limits AND endpoint limits,
        rejecting when EITHER is exceeded.
        
        Args:
            identifier: org_id, ip_address, or user_id to track
            limit_type: "tier", "endpoint", or "ip"
            endpoint: Optional endpoint path for endpoint-specific limits
            
        Returns:
            RateLimitResult with allowed status, remaining quota, and reset time
            
        Requirements: 7.1-7.8, 8.1-8.5, 9.1-9.4
        """
        if not self.redis:
            # Graceful degradation: allow requests if Redis is unavailable
            logger.warning("Redis unavailable, allowing request without rate limiting")
            return RateLimitResult(
                allowed=True,
                remaining=999,
                limit=1000,
                reset_at=int(time.time()) + 60
            )
        
        try:
            # Get appropriate limits based on type
            if limit_type == "tier":
                limits = await self._get_tier_limits_from_identifier(identifier)
            elif limit_type == "ip":
                limits = self.IP_LIMITS
            elif limit_type == "endpoint" and endpoint:
                endpoint_limit = self.ENDPOINT_LIMITS.get(endpoint)
                if endpoint_limit:
                    limits = TierLimits(
                        requests_per_minute=endpoint_limit.requests_per_minute,
                        requests_per_hour=endpoint_limit.requests_per_hour,
                        requests_per_day=-1  # No daily limit for endpoint-specific
                    )
                else:
                    # No endpoint-specific limit, allow through
                    return RateLimitResult(
                        allowed=True,
                        remaining=999,
                        limit=1000,
                        reset_at=int(time.time()) + 60
                    )
            else:
                logger.warning(f"Unknown limit type: {limit_type}, allowing request")
                return RateLimitResult(
                    allowed=True,
                    remaining=999,
                    limit=1000,
                    reset_at=int(time.time()) + 60
                )
            
            # Check minute window first (most restrictive)
            minute_result = await self._check_window(
                identifier=identifier,
                limit_type=limit_type,
                window="minute",
                window_seconds=60,
                limit=limits.requests_per_minute
            )
            
            if not minute_result.allowed:
                return minute_result
            
            # Check hour window
            hour_result = await self._check_window(
                identifier=identifier,
                limit_type=limit_type,
                window="hour",
                window_seconds=3600,
                limit=limits.requests_per_hour
            )
            
            if not hour_result.allowed:
                return hour_result
            
            # Check day window (if not unlimited)
            if limits.requests_per_day > 0:
                day_result = await self._check_window(
                    identifier=identifier,
                    limit_type=limit_type,
                    window="day",
                    window_seconds=86400,
                    limit=limits.requests_per_day
                )
                
                if not day_result.allowed:
                    return day_result
            
            # All checks passed, return minute window result (most granular)
            return minute_result
            
        except RedisError as e:
            logger.error(f"Redis error during rate limit check: {e}")
            # Graceful degradation
            return RateLimitResult(
                allowed=True,
                remaining=999,
                limit=1000,
                reset_at=int(time.time()) + 60
            )
        except Exception as e:
            logger.error(f"Unexpected error during rate limit check: {e}")
            return RateLimitResult(
                allowed=True,
                remaining=999,
                limit=1000,
                reset_at=int(time.time()) + 60
            )
    
    async def check_combined_rate_limit(
        self,
        org_id: str,
        endpoint: str
    ) -> RateLimitResult:
        """
        Check BOTH tier limits AND endpoint-specific limits.
        
        Per Requirement 8.5: Evaluates both tier limits and endpoint limits,
        rejecting when EITHER is exceeded.
        
        This method is the primary rate limit check for authenticated requests
        to ensure both organization tier quotas and endpoint-specific limits
        are enforced.
        
        Args:
            org_id: Organization identifier
            endpoint: Request endpoint path
            
        Returns:
            RateLimitResult - rejects if EITHER limit is exceeded
            
        Requirements: 8.1-8.5
        """
        if not self.redis:
            logger.warning("Redis unavailable, allowing request without rate limiting")
            return RateLimitResult(
                allowed=True,
                remaining=999,
                limit=1000,
                reset_at=int(time.time()) + 60
            )
        
        try:
            # Step 1: Check tier limits
            tier_result = await self.check_rate_limit(
                identifier=org_id,
                limit_type="tier",
                endpoint=None
            )
            
            if not tier_result.allowed:
                logger.info(f"Tier rate limit exceeded for org {org_id}")
                return tier_result
            
            # Step 2: Check endpoint-specific limits (if defined)
            endpoint_limits = self.get_endpoint_limits(endpoint)
            
            if endpoint_limits:
                # Endpoint has specific limits, check them
                endpoint_result = await self.check_rate_limit(
                    identifier=org_id,
                    limit_type="endpoint",
                    endpoint=endpoint
                )
                
                if not endpoint_result.allowed:
                    logger.info(f"Endpoint rate limit exceeded for {endpoint} (org {org_id})")
                    return endpoint_result
                
                # Both passed, return the more restrictive result (endpoint)
                return endpoint_result
            
            # No endpoint-specific limit, return tier result
            return tier_result
            
        except Exception as e:
            logger.error(f"Error checking combined rate limits: {e}")
            # Graceful degradation
            return RateLimitResult(
                allowed=True,
                remaining=999,
                limit=1000,
                reset_at=int(time.time()) + 60
            )
    
    async def _check_window(
        self,
        identifier: str,
        limit_type: str,
        window: str,
        window_seconds: int,
        limit: int
    ) -> RateLimitResult:
        """
        Check rate limit for a specific time window using sliding window algorithm.
        
        This method implements the sliding window algorithm using Redis sorted sets:
        1. Remove entries outside the current window (cleanup old data)
        2. Count entries within the current window
        3. Check if count exceeds limit
        4. If within limit, add new entry with current timestamp
        
        The sorted set uses timestamps as scores, allowing efficient range operations.
        
        Args:
            identifier: Unique identifier to track (org_id, ip, etc.)
            limit_type: Type of limit being checked
            window: Window name (minute, hour, day)
            window_seconds: Window duration in seconds
            limit: Maximum requests allowed in window
            
        Returns:
            RateLimitResult with allowed status and metadata
            
        Requirements: 7.1-7.8, 24.3
        """
        current_time = time.time()
        window_start = current_time - window_seconds
        
        # Construct Redis key
        redis_key = f"ratelimit:{limit_type}:{identifier}:{window}"
        
        try:
            # Use pipeline for atomic operations
            pipe = self.redis.pipeline()
            
            # Step 1: Remove entries outside the sliding window (cleanup)
            pipe.zremrangebyscore(redis_key, 0, window_start)
            
            # Step 2: Count entries in current window
            pipe.zcard(redis_key)
            
            # Execute pipeline
            results = await pipe.execute()
            current_count = results[1]
            
            # Calculate remaining and reset time
            remaining = max(0, limit - current_count)
            reset_at = int(current_time + window_seconds)
            
            # Step 3: Check if limit exceeded
            if current_count >= limit:
                # Calculate retry after (time until oldest entry expires)
                oldest_entries = await self.redis.zrange(redis_key, 0, 0, withscores=True)
                if oldest_entries:
                    oldest_timestamp = oldest_entries[0][1]
                    retry_after = int(oldest_timestamp + window_seconds - current_time) + 1
                else:
                    retry_after = window_seconds
                
                return RateLimitResult(
                    allowed=False,
                    remaining=0,
                    limit=limit,
                    reset_at=reset_at,
                    retry_after_seconds=max(1, retry_after)
                )
            
            # Step 4: Add current request to sorted set
            # Use unique member by combining timestamp with random component
            member = f"{current_time}:{id(self)}"
            await self.redis.zadd(redis_key, {member: current_time})
            
            # Set TTL on key (window duration + 60 second buffer)
            await self.redis.expire(redis_key, window_seconds + 60)
            
            # Request allowed
            return RateLimitResult(
                allowed=True,
                remaining=remaining - 1,  # Subtract 1 for current request
                limit=limit,
                reset_at=reset_at
            )
            
        except RedisError as e:
            logger.error(f"Redis error in _check_window: {e}")
            raise
    
    async def get_tier_limits(self, org_id: UUID) -> TierLimits:
        """
        Get rate limits for organization's subscription tier.
        
        Queries the database to determine the organization's subscription tier
        and returns the corresponding rate limits.
        
        Args:
            org_id: Organization UUID
            
        Returns:
            TierLimits for the organization's subscription tier
            
        Requirements: 7.1-7.3
        """
        try:
            # Import here to avoid circular dependency
            from models_billing import Subscription
            
            # Query organization's subscription
            subscription = self.db.query(Subscription).filter(
                Subscription.org_id == org_id
            ).first()
            
            if not subscription:
                logger.warning(f"No subscription found for org {org_id}, defaulting to FREE tier")
                return self.TIER_LIMITS[PlanTier.FREE]
            
            # Get tier limits
            tier = subscription.plan_tier
            limits = self.TIER_LIMITS.get(tier, self.TIER_LIMITS[PlanTier.FREE])
            
            return limits
            
        except Exception as e:
            logger.error(f"Error getting tier limits for org {org_id}: {e}")
            # Default to FREE tier on error
            return self.TIER_LIMITS[PlanTier.FREE]
    
    async def _get_tier_limits_from_identifier(self, identifier: str) -> TierLimits:
        """
        Helper to get tier limits from identifier (handles UUID conversion).
        
        Args:
            identifier: Organization ID as string
            
        Returns:
            TierLimits for the organization
        """
        try:
            org_uuid = UUID(identifier)
            return await self.get_tier_limits(org_uuid)
        except ValueError:
            logger.warning(f"Invalid UUID identifier: {identifier}, defaulting to FREE tier")
            return self.TIER_LIMITS[PlanTier.FREE]
    
    def get_endpoint_limits(self, endpoint: str) -> Optional[EndpointLimits]:
        """
        Get endpoint-specific rate limits if defined.
        
        Args:
            endpoint: Endpoint path (e.g., "/api/analysis/analyze")
            
        Returns:
            EndpointLimits if endpoint has specific limits, None otherwise
            
        Requirements: 8.1-8.5
        """
        return self.ENDPOINT_LIMITS.get(endpoint)
    
    async def increment_counter(
        self,
        identifier: str,
        limit_type: str,
        window_seconds: int
    ) -> None:
        """
        Increment rate limit counter using sliding window.
        
        Note: This is handled automatically by check_rate_limit.
        This method is provided for compatibility but delegates to _check_window.
        
        Args:
            identifier: Unique identifier to track
            limit_type: Type of limit (tier, endpoint, ip)
            window_seconds: Window duration in seconds
        """
        # This is handled automatically in _check_window
        # Provided for API compatibility
        pass
    
    async def reset_counter(
        self,
        identifier: str,
        limit_type: str
    ) -> None:
        """
        Reset rate limit counter (admin function).
        
        Removes all rate limit data for the given identifier.
        Use with caution - this is for administrative purposes only.
        
        Args:
            identifier: Unique identifier to reset
            limit_type: Type of limit to reset
            
        Requirements: 7.1-7.8
        """
        if not self.redis:
            logger.warning("Redis unavailable, cannot reset counter")
            return
        
        try:
            # Delete all windows for this identifier
            patterns = [
                f"ratelimit:{limit_type}:{identifier}:minute",
                f"ratelimit:{limit_type}:{identifier}:hour",
                f"ratelimit:{limit_type}:{identifier}:day",
            ]
            
            for pattern in patterns:
                await self.redis.delete(pattern)
            
            logger.info(f"Reset rate limit counters for {limit_type}:{identifier}")
            
        except RedisError as e:
            logger.error(f"Error resetting counter: {e}")
    
    async def get_current_usage(
        self,
        identifier: str,
        limit_type: str
    ) -> Dict[str, int]:
        """
        Get current usage counts for all windows.
        
        Args:
            identifier: Unique identifier to check
            limit_type: Type of limit
            
        Returns:
            Dictionary with counts for minute, hour, day windows
        """
        if not self.redis:
            return {"minute": 0, "hour": 0, "day": 0}
        
        try:
            current_time = time.time()
            usage = {}
            
            for window, window_seconds in [
                ("minute", 60),
                ("hour", 3600),
                ("day", 86400)
            ]:
                redis_key = f"ratelimit:{limit_type}:{identifier}:{window}"
                window_start = current_time - window_seconds
                
                # Count entries in window
                count = await self.redis.zcount(redis_key, window_start, current_time)
                usage[window] = count
            
            return usage
            
        except RedisError as e:
            logger.error(f"Error getting current usage: {e}")
            return {"minute": 0, "hour": 0, "day": 0}
