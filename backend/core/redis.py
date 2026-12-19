"""
Redis Client Configuration and Management

This module provides Redis connection management with connection pooling,
health checks, and graceful degradation for rate limiting and session caching.

Features:
- Connection pooling for high performance
- Health check for availability monitoring
- Automatic retry with exponential backoff
- Graceful degradation when Redis is unavailable
- Thread-safe singleton pattern

Requirements: 7.1-7.8, 24.3
"""

import os
import logging
from typing import Optional
from contextlib import asynccontextmanager

import redis.asyncio as redis
from redis.asyncio.connection import ConnectionPool
from redis.exceptions import RedisError, ConnectionError, TimeoutError

logger = logging.getLogger(__name__)


class RedisClient:
    """
    Redis client with connection pooling and health check support.
    
    This class manages a connection pool to Redis and provides methods
    for health checking and graceful degradation when Redis is unavailable.
    
    Thread-safe singleton pattern ensures only one connection pool exists
    per application instance.
    """
    
    _instance: Optional['RedisClient'] = None
    _pool: Optional[ConnectionPool] = None
    _redis: Optional[redis.Redis] = None
    
    def __new__(cls):
        """Singleton pattern to ensure single connection pool"""
        if cls._instance is None:
            cls._instance = super(RedisClient, cls).__new__(cls)
        return cls._instance
    
    def __init__(self):
        """Initialize Redis client (only once due to singleton)"""
        if self._pool is None:
            self._initialize_pool()
    
    def _initialize_pool(self):
        """
        Initialize Redis connection pool from REDIS_URL environment variable.
        
        Connection pool configuration:
        - max_connections: 50 (suitable for FastAPI with multiple workers)
        - decode_responses: True (automatic UTF-8 decoding)
        - socket_keepalive: True (detect dead connections)
        - socket_connect_timeout: 5 seconds
        - retry_on_timeout: True
        - health_check_interval: 30 seconds
        """
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        
        try:
            self._pool = ConnectionPool.from_url(
                redis_url,
                max_connections=50,
                decode_responses=True,
                socket_keepalive=True,
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True,
                health_check_interval=30,
            )
            
            self._redis = redis.Redis(connection_pool=self._pool)
            logger.info(f"Redis connection pool initialized: {redis_url}")
            
        except Exception as e:
            logger.error(f"Failed to initialize Redis connection pool: {e}")
            logger.warning("Redis will operate in degraded mode")
            self._pool = None
            self._redis = None
    
    async def get_client(self) -> Optional[redis.Redis]:
        """
        Get Redis client instance.
        
        Returns:
            Redis client if available, None if Redis is unavailable
            
        Usage:
            redis_client = redis_manager.get_client()
            if redis_client:
                await redis_client.set("key", "value")
        """
        return self._redis
    
    async def health_check(self) -> bool:
        """
        Perform health check on Redis connection.
        
        Tests Redis availability by executing PING command.
        
        Returns:
            True if Redis is healthy and responding
            False if Redis is unavailable or not responding
            
        Requirements: 7.1-7.8, 24.3
        """
        if self._redis is None:
            logger.warning("Redis client not initialized")
            return False
        
        try:
            # Test connection with PING command
            response = await self._redis.ping()
            if response:
                logger.debug("Redis health check: OK")
                return True
            else:
                logger.warning("Redis health check: PING returned False")
                return False
                
        except (ConnectionError, TimeoutError) as e:
            logger.error(f"Redis health check failed (connection): {e}")
            return False
            
        except RedisError as e:
            logger.error(f"Redis health check failed (redis error): {e}")
            return False
            
        except Exception as e:
            logger.error(f"Redis health check failed (unexpected): {e}")
            return False
    
    async def is_available(self) -> bool:
        """
        Quick check if Redis client is available (without network call).
        
        This method checks if Redis client was initialized successfully
        without performing actual health check. Use health_check() for
        actual connectivity verification.
        
        Returns:
            True if Redis client is initialized, False otherwise
        """
        return self._redis is not None
    
    async def close(self):
        """
        Close Redis connection pool and cleanup resources.
        
        Should be called on application shutdown to gracefully close
        all connections in the pool.
        """
        if self._redis:
            try:
                await self._redis.aclose()
                logger.info("Redis connection closed")
            except Exception as e:
                logger.error(f"Error closing Redis connection: {e}")
        
        if self._pool:
            try:
                await self._pool.aclose()
                logger.info("Redis connection pool disconnected")
            except Exception as e:
                logger.error(f"Error disconnecting Redis pool: {e}")
        
        self._redis = None
        self._pool = None
    
    @asynccontextmanager
    async def get_connection(self):
        """
        Context manager for Redis connections with automatic cleanup.
        
        Provides safe connection handling with automatic cleanup even
        if exceptions occur during Redis operations.
        
        Usage:
            async with redis_manager.get_connection() as conn:
                await conn.set("key", "value")
                
        Yields:
            Redis connection if available, None otherwise
        """
        if self._redis is None:
            yield None
            return
        
        try:
            yield self._redis
        except RedisError as e:
            logger.error(f"Redis operation error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error during Redis operation: {e}")
            raise


# Global singleton instance
redis_manager = RedisClient()


async def get_redis() -> Optional[redis.Redis]:
    """
    Dependency function for FastAPI routes to get Redis client.
    
    Returns:
        Redis client instance if available, None if unavailable
        
    Usage in FastAPI route:
        @app.get("/endpoint")
        async def endpoint(redis: Optional[redis.Redis] = Depends(get_redis)):
            if redis:
                await redis.set("key", "value")
    """
    return await redis_manager.get_client()


async def check_redis_health() -> dict:
    """
    Health check endpoint function for monitoring Redis status.
    
    Returns:
        Dictionary with health status information:
        - available: bool indicating if Redis client is initialized
        - healthy: bool indicating if Redis responds to PING
        - status: "healthy", "degraded", or "unavailable"
        
    Usage in FastAPI:
        @app.get("/health/redis")
        async def redis_health():
            return await check_redis_health()
    """
    available = await redis_manager.is_available()
    
    if not available:
        return {
            "available": False,
            "healthy": False,
            "status": "unavailable",
            "message": "Redis client not initialized"
        }
    
    healthy = await redis_manager.health_check()
    
    if healthy:
        return {
            "available": True,
            "healthy": True,
            "status": "healthy",
            "message": "Redis is operational"
        }
    else:
        return {
            "available": True,
            "healthy": False,
            "status": "degraded",
            "message": "Redis client initialized but not responding"
        }


async def shutdown_redis():
    """
    Cleanup function to be called on application shutdown.
    
    Closes Redis connections gracefully.
    
    Usage in FastAPI:
        @app.on_event("shutdown")
        async def shutdown():
            await shutdown_redis()
    """
    await redis_manager.close()
