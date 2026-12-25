"""
Rate Limiting Middleware

This middleware enforces rate limits based on:
- IP address for unauthenticated requests
- Organization tier for authenticated requests (API key or JWT)
- Endpoint-specific limits for expensive operations

Requirements: 7.1-7.8, 8.1-8.5, 9.1-9.4
"""

import logging
from typing import Optional
from fastapi import Request, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from core.redis import get_redis
from services.rate_limiter import RateLimiter
from database import SessionLocal

logger = logging.getLogger(__name__)


def get_client_ip(request: Request) -> str:
    """
    Extract client IP address from request, handling proxies.
    
    Checks headers in order:
    1. X-Forwarded-For (proxy/load balancer)
    2. X-Real-IP (nginx proxy)
    3. Direct client IP
    
    Supports both IPv4 and IPv6 addresses.
    
    Requirements: 9.3
    """
    # Check for forwarded IP first (behind proxy/load balancer)
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # X-Forwarded-For can contain multiple IPs, use the first one (client IP)
        return forwarded.split(",")[0].strip()
    
    # Check X-Real-IP header (nginx proxy)
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    
    # Fall back to direct client IP
    if request.client and request.client.host:
        return request.client.host
    
    return "unknown"


def get_rate_limit_identifier(request: Request) -> tuple[str, str]:
    """
    Determine the identifier and limit type for rate limiting.
    
    Returns:
        Tuple of (identifier, limit_type) where:
        - For authenticated API key requests: (org_id, "tier")
        - For authenticated JWT requests: (org_id, "tier")
        - For unauthenticated requests: (ip_address, "ip")
    
    Requirements: 9.1-9.4
    """
    # Check if request is authenticated via API key (set by api_key_auth middleware)
    if hasattr(request.state, "is_api_key_auth") and request.state.is_api_key_auth:
        org_id = getattr(request.state, "organization_id", None)
        if org_id:
            return (str(org_id), "tier")
    
    # Check if request is authenticated via JWT (set by auth middleware)
    org_id = getattr(request.state, "organization_id", None)
    if org_id:
        return (str(org_id), "tier")
    
    # Unauthenticated request - use IP-based rate limiting
    ip_address = get_client_ip(request)
    return (ip_address, "ip")


async def rate_limit_middleware(request: Request, call_next):
    """
    Rate limiting middleware for FastAPI.
    
    This middleware:
    1. Extracts identifier (org_id or IP address) from request
    2. Determines appropriate rate limits (tier-based or IP-based)
    3. Checks endpoint-specific limits for expensive operations
    4. Adds rate limit headers to response
    5. Returns HTTP 429 when limits are exceeded
    
    Bypass conditions:
    - Health check endpoints (/, /health, /health/*)
    - Webhook endpoints (/api/billing/webhooks/*)
    
    Requirements: 7.1-7.8, 8.1-8.5, 9.1-9.4
    """
    # Bypass rate limiting for health and webhook endpoints
    path = request.url.path
    if (
        path == "/" or
        path.startswith("/health") or
        path.startswith("/api/billing/webhooks/")
    ):
        return await call_next(request)
    
    # Get Redis client
    redis_client = await get_redis()
    
    # If Redis is unavailable, allow request with warning
    # (graceful degradation as per Requirement 24.5)
    if not redis_client:
        logger.warning("Redis unavailable, bypassing rate limiting")
        response = await call_next(request)
        return response
    
    # Run the checks, then call the route outside the try block so a route
    # error is never caught here and the route never runs twice.
    tier_result = None
    db: Session = SessionLocal()
    
    try:
        # Initialize rate limiter
        rate_limiter = RateLimiter(redis_client, db)
        
        # Get identifier and limit type
        identifier, limit_type = get_rate_limit_identifier(request)
        
        logger.debug(f"Rate limit check: identifier={identifier}, type={limit_type}, path={path}")
        
        # Check tier/IP rate limits first
        tier_result = await rate_limiter.check_rate_limit(
            identifier=identifier,
            limit_type=limit_type,
            endpoint=None
        )
        
        if not tier_result.allowed:
            logger.info(
                f"Rate limit exceeded for {limit_type}:{identifier} - "
                f"{tier_result.limit} req/min limit"
            )
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": "rate_limit_exceeded",
                    "message": f"Rate limit exceeded: {tier_result.limit} requests per minute",
                    "limit": tier_result.limit,
                    "remaining": 0,
                    "reset_at": tier_result.reset_at,
                    "retry_after_seconds": tier_result.retry_after_seconds
                },
                headers={
                    "X-RateLimit-Limit": str(tier_result.limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(tier_result.reset_at),
                    "Retry-After": str(tier_result.retry_after_seconds)
                }
            )
        
        # Check endpoint-specific limits for expensive operations
        endpoint_limits = rate_limiter.get_endpoint_limits(path)
        if endpoint_limits:
            endpoint_result = await rate_limiter.check_rate_limit(
                identifier=identifier,
                limit_type="endpoint",
                endpoint=path
            )
            
            if not endpoint_result.allowed:
                logger.info(
                    f"Endpoint rate limit exceeded for {path} - "
                    f"{endpoint_result.limit} req/min limit"
                )
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "error": "endpoint_rate_limit_exceeded",
                        "message": f"Endpoint rate limit exceeded: {endpoint_result.limit} requests per minute for {path}",
                        "limit": endpoint_result.limit,
                        "remaining": 0,
                        "reset_at": endpoint_result.reset_at,
                        "retry_after_seconds": endpoint_result.retry_after_seconds
                    },
                    headers={
                        "X-RateLimit-Limit": str(endpoint_result.limit),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(endpoint_result.reset_at),
                        "Retry-After": str(endpoint_result.retry_after_seconds)
                    }
                )
        
    except Exception as e:
        logger.error(f"Rate limiting error: {e}")
        # On error, allow request (graceful degradation)
        tier_result = None
        
    finally:
        # Always close database session
        db.close()
    
    # Rate limits passed, process request
    response = await call_next(request)
    
    # Add rate limit headers to successful responses
    if tier_result is not None:
        response.headers["X-RateLimit-Limit"] = str(tier_result.limit)
        response.headers["X-RateLimit-Remaining"] = str(tier_result.remaining)
        response.headers["X-RateLimit-Reset"] = str(tier_result.reset_at)
    
    return response
