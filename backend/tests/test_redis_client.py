"""
Unit tests for Redis client configuration and health checks.

Tests cover:
- Connection pool initialization
- Health check functionality
- Graceful degradation when Redis unavailable
- Connection lifecycle management

Requirements: 7.1-7.8, 24.3
"""

import pytest
import os
from unittest.mock import patch, AsyncMock, MagicMock
from redis.exceptions import ConnectionError, TimeoutError, RedisError

from core.redis import (
    RedisClient,
    redis_manager,
    get_redis,
    check_redis_health,
    shutdown_redis
)


@pytest.fixture
def mock_redis_url():
    """Fixture to set REDIS_URL environment variable"""
    with patch.dict(os.environ, {'REDIS_URL': 'redis://localhost:6379/0'}):
        yield


@pytest.fixture
def reset_redis_client():
    """Reset RedisClient singleton between tests"""
    RedisClient._instance = None
    RedisClient._pool = None
    RedisClient._redis = None
    yield
    RedisClient._instance = None
    RedisClient._pool = None
    RedisClient._redis = None


class TestRedisClientInitialization:
    """Test Redis client initialization and singleton pattern"""
    
    def test_singleton_pattern(self, reset_redis_client):
        """Test that RedisClient follows singleton pattern"""
        client1 = RedisClient()
        client2 = RedisClient()
        
        assert client1 is client2
        assert id(client1) == id(client2)
    
    @patch('core.redis.ConnectionPool.from_url')
    @patch('core.redis.redis.Redis')
    def test_successful_initialization(self, mock_redis_class, mock_pool, mock_redis_url, reset_redis_client):
        """Test successful Redis connection pool initialization"""
        mock_pool_instance = MagicMock()
        mock_pool.return_value = mock_pool_instance
        mock_redis_instance = MagicMock()
        mock_redis_class.return_value = mock_redis_instance
        
        client = RedisClient()
        
        # Verify pool was created with correct parameters
        mock_pool.assert_called_once()
        call_args = mock_pool.call_args
        assert call_args[0][0] == 'redis://localhost:6379/0'
        assert call_args[1]['max_connections'] == 50
        assert call_args[1]['decode_responses'] is True
        assert call_args[1]['socket_keepalive'] is True
        assert call_args[1]['socket_connect_timeout'] == 5
        assert call_args[1]['retry_on_timeout'] is True
        assert call_args[1]['health_check_interval'] == 30
        
        # Verify Redis client was created with pool
        mock_redis_class.assert_called_once_with(connection_pool=mock_pool_instance)
        assert client._redis is not None
        assert client._pool is not None
    
    @patch('core.redis.ConnectionPool.from_url')
    def test_initialization_failure_graceful_degradation(self, mock_pool, mock_redis_url, reset_redis_client):
        """Test graceful degradation when Redis initialization fails"""
        mock_pool.side_effect = Exception("Connection failed")
        
        client = RedisClient()
        
        # Client should initialize but without Redis connection
        assert client._redis is None
        assert client._pool is None
    
    def test_default_redis_url(self, reset_redis_client):
        """Test default REDIS_URL when not set in environment"""
        with patch.dict(os.environ, {}, clear=True):
            with patch('core.redis.ConnectionPool.from_url') as mock_pool:
                mock_pool.return_value = MagicMock()
                
                RedisClient()
                
                # Should use default localhost URL
                call_args = mock_pool.call_args
                assert call_args[0][0] == 'redis://localhost:6379/0'


class TestRedisClientMethods:
    """Test Redis client methods"""
    
    @pytest.mark.asyncio
    async def test_get_client_when_available(self, reset_redis_client):
        """Test get_client returns Redis instance when available"""
        mock_redis_instance = MagicMock()
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis_instance):
                client = RedisClient()
                redis_client = await client.get_client()
                
                assert redis_client is mock_redis_instance
    
    @pytest.mark.asyncio
    async def test_get_client_when_unavailable(self, reset_redis_client):
        """Test get_client returns None when Redis unavailable"""
        with patch('core.redis.ConnectionPool.from_url', side_effect=Exception("Failed")):
            client = RedisClient()
            redis_client = await client.get_client()
            
            assert redis_client is None
    
    @pytest.mark.asyncio
    async def test_is_available_true(self, reset_redis_client):
        """Test is_available returns True when Redis initialized"""
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis'):
                client = RedisClient()
                available = await client.is_available()
                
                assert available is True
    
    @pytest.mark.asyncio
    async def test_is_available_false(self, reset_redis_client):
        """Test is_available returns False when Redis not initialized"""
        with patch('core.redis.ConnectionPool.from_url', side_effect=Exception("Failed")):
            client = RedisClient()
            available = await client.is_available()
            
            assert available is False


class TestRedisHealthCheck:
    """Test Redis health check functionality"""
    
    @pytest.mark.asyncio
    async def test_health_check_success(self, reset_redis_client):
        """Test health check returns True when Redis responds to PING"""
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(return_value=True)
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                healthy = await client.health_check()
                
                assert healthy is True
                mock_redis.ping.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_health_check_ping_false(self, reset_redis_client):
        """Test health check returns False when PING returns False"""
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(return_value=False)
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                healthy = await client.health_check()
                
                assert healthy is False
    
    @pytest.mark.asyncio
    async def test_health_check_connection_error(self, reset_redis_client):
        """Test health check returns False on ConnectionError"""
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(side_effect=ConnectionError("Connection failed"))
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                healthy = await client.health_check()
                
                assert healthy is False
    
    @pytest.mark.asyncio
    async def test_health_check_timeout_error(self, reset_redis_client):
        """Test health check returns False on TimeoutError"""
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(side_effect=TimeoutError("Timeout"))
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                healthy = await client.health_check()
                
                assert healthy is False
    
    @pytest.mark.asyncio
    async def test_health_check_redis_error(self, reset_redis_client):
        """Test health check returns False on generic RedisError"""
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(side_effect=RedisError("Redis error"))
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                healthy = await client.health_check()
                
                assert healthy is False
    
    @pytest.mark.asyncio
    async def test_health_check_unexpected_exception(self, reset_redis_client):
        """Test health check returns False on unexpected exception"""
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(side_effect=Exception("Unexpected"))
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                healthy = await client.health_check()
                
                assert healthy is False
    
    @pytest.mark.asyncio
    async def test_health_check_when_client_not_initialized(self, reset_redis_client):
        """Test health check returns False when Redis client not initialized"""
        with patch('core.redis.ConnectionPool.from_url', side_effect=Exception("Failed")):
            client = RedisClient()
            healthy = await client.health_check()
            
            assert healthy is False


class TestRedisConnectionLifecycle:
    """Test Redis connection lifecycle management"""
    
    @pytest.mark.asyncio
    async def test_close_redis_connection(self, reset_redis_client):
        """Test closing Redis connection properly"""
        mock_redis = AsyncMock()
        mock_pool = AsyncMock()
        
        with patch('core.redis.ConnectionPool.from_url', return_value=mock_pool):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                await client.close()
                
                mock_redis.aclose.assert_called_once()
                mock_pool.aclose.assert_called_once()
                assert client._redis is None
                assert client._pool is None
    
    @pytest.mark.asyncio
    async def test_close_with_error_handling(self, reset_redis_client):
        """Test close handles exceptions gracefully"""
        mock_redis = AsyncMock()
        mock_redis.close = AsyncMock(side_effect=Exception("Close failed"))
        mock_pool = AsyncMock()
        
        with patch('core.redis.ConnectionPool.from_url', return_value=mock_pool):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                
                # Should not raise exception
                await client.close()
                
                # Connection should still be cleaned up
                assert client._redis is None
                assert client._pool is None
    
    @pytest.mark.asyncio
    async def test_get_connection_context_manager(self, reset_redis_client):
        """Test get_connection context manager provides Redis connection"""
        mock_redis = AsyncMock()
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                
                async with client.get_connection() as conn:
                    assert conn is mock_redis
    
    @pytest.mark.asyncio
    async def test_get_connection_when_unavailable(self, reset_redis_client):
        """Test get_connection returns None when Redis unavailable"""
        with patch('core.redis.ConnectionPool.from_url', side_effect=Exception("Failed")):
            client = RedisClient()
            
            async with client.get_connection() as conn:
                assert conn is None
    
    @pytest.mark.asyncio
    async def test_get_connection_handles_redis_error(self, reset_redis_client):
        """Test get_connection propagates RedisError"""
        mock_redis = AsyncMock()
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                client = RedisClient()
                
                with pytest.raises(RedisError):
                    async with client.get_connection() as conn:
                        raise RedisError("Redis operation failed")


class TestHelperFunctions:
    """Test module-level helper functions"""
    
    @pytest.mark.asyncio
    async def test_get_redis_dependency(self, reset_redis_client):
        """Test get_redis dependency function"""
        mock_redis = AsyncMock()
        mock_pool = MagicMock()
        
        with patch('core.redis.ConnectionPool.from_url', return_value=mock_pool):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                # Initialize new instance with mocks
                client = RedisClient()
                
                redis_client = await get_redis()
                assert redis_client is mock_redis
    
    @pytest.mark.asyncio
    async def test_check_redis_health_healthy(self, reset_redis_client):
        """Test check_redis_health returns healthy status"""
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(return_value=True)
        mock_pool = MagicMock()
        
        with patch('core.redis.ConnectionPool.from_url', return_value=mock_pool):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                # Initialize the manager with mocks
                client = RedisClient()
                
                result = await check_redis_health()
                
                assert result['available'] is True
                assert result['healthy'] is True
                assert result['status'] == 'healthy'
                assert 'operational' in result['message']
    
    @pytest.mark.asyncio
    async def test_check_redis_health_degraded(self, reset_redis_client):
        """Test check_redis_health returns degraded status"""
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(return_value=False)
        
        with patch('core.redis.ConnectionPool.from_url'):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                RedisClient._instance = None
                RedisClient._pool = None
                RedisClient._redis = None
                
                result = await check_redis_health()
                
                assert result['available'] is True
                assert result['healthy'] is False
                assert result['status'] == 'degraded'
    
    @pytest.mark.asyncio
    async def test_check_redis_health_unavailable(self, reset_redis_client):
        """Test check_redis_health returns unavailable status"""
        with patch('core.redis.ConnectionPool.from_url', side_effect=Exception("Failed")):
            # Initialize with failure - singleton will have _redis = None
            client = RedisClient()
            
            result = await check_redis_health()
            
            assert result['available'] is False
            assert result['healthy'] is False
            assert result['status'] == 'unavailable'
    
    @pytest.mark.asyncio
    async def test_shutdown_redis(self, reset_redis_client):
        """Test shutdown_redis calls close on redis_manager"""
        mock_redis = AsyncMock()
        mock_pool = AsyncMock()
        
        with patch('core.redis.ConnectionPool.from_url', return_value=mock_pool):
            with patch('core.redis.redis.Redis', return_value=mock_redis):
                # Initialize the manager with mocks
                client = RedisClient()
                
                # Call shutdown
                await shutdown_redis()
                
                mock_redis.aclose.assert_called_once()
                mock_pool.aclose.assert_called_once()


class TestConnectionPoolConfiguration:
    """Test connection pool configuration parameters"""
    
    @patch('core.redis.ConnectionPool.from_url')
    @patch('core.redis.redis.Redis')
    def test_connection_pool_parameters(self, mock_redis_class, mock_pool, mock_redis_url, reset_redis_client):
        """Test that connection pool is configured with optimal parameters"""
        mock_pool.return_value = MagicMock()
        mock_redis_class.return_value = MagicMock()
        
        RedisClient()
        
        call_kwargs = mock_pool.call_args[1]
        
        # Verify all required parameters for performance and reliability
        assert call_kwargs['max_connections'] == 50  # Sufficient for FastAPI workers
        assert call_kwargs['decode_responses'] is True  # Automatic UTF-8 decoding
        assert call_kwargs['socket_keepalive'] is True  # Detect dead connections
        assert call_kwargs['socket_connect_timeout'] == 5  # Connection timeout
        assert call_kwargs['socket_timeout'] == 5  # Socket operation timeout
        assert call_kwargs['retry_on_timeout'] is True  # Automatic retry
        assert call_kwargs['health_check_interval'] == 30  # Regular health checks
