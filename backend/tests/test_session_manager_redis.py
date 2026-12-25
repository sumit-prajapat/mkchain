"""
Comprehensive tests for SessionManager with Redis caching
Tests session creation with device fingerprinting and Redis caching integration
"""
import pytest
import pytest_asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, AsyncMock, patch, MagicMock
import uuid
import json

from services.session_manager import SessionManager
from models_auth_security import Session
from models_organization import Organization


@pytest.fixture
def mock_db():
    """Create mock database session"""
    db = Mock()
    return db


@pytest.fixture
def mock_redis():
    """Create mock Redis client"""
    redis = AsyncMock()
    return redis


@pytest.fixture
def session_manager(mock_db, mock_redis):
    """Create SessionManager instance with mocks"""
    return SessionManager(mock_db, mock_redis)


@pytest.fixture
def sample_user_agent():
    """Sample Chrome user agent string"""
    return "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


@pytest.fixture
def sample_mobile_user_agent():
    """Sample mobile Safari user agent string"""
    return "Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.0 Mobile/15E148 Safari/604.1"


class TestSessionCreationWithRedis:
    """Test session creation with Redis caching"""
    
    @pytest.mark.asyncio
    async def test_create_session_basic(self, session_manager, mock_db, mock_redis, sample_user_agent):
        """Test basic session creation with Redis caching"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        ip_address = "192.168.1.100"
        
        # Mock database operations
        mock_db.add = Mock()
        mock_db.commit = Mock()
        mock_db.refresh = Mock()
        
        # Mock organization query for enforce_concurrent_limit
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_org
        mock_db.query.return_value = mock_query
        
        # Mock active sessions query (returns empty list)
        mock_sessions_query = Mock()
        mock_sessions_query.filter.return_value.order_by.return_value.all.return_value = []
        
        # Setup query mock to handle both Organization and Session queries
        def query_side_effect(model):
            if model == Organization:
                return mock_query
            elif model == Session:
                return mock_sessions_query
            return Mock()
        
        mock_db.query.side_effect = query_side_effect
        
        # Create session
        session = await session_manager.create_session(
            user_id=user_id,
            org_id=org_id,
            ip_address=ip_address,
            user_agent=sample_user_agent
        )
        
        # Verify session was created with correct attributes
        assert session.user_id == user_id
        assert session.org_id == org_id
        assert session.ip_address == ip_address
        assert session.user_agent == sample_user_agent
        assert session.device_type == "desktop"
        assert "Chrome" in session.browser
        assert "Windows" in session.os
        assert session.is_active is True
        
        # Verify database operations
        mock_db.add.assert_called_once()
        mock_db.commit.assert_called()
        
        # Verify Redis caching was called
        assert mock_redis.setex.called
        
        # Verify cache key format and data
        call_args = mock_redis.setex.call_args
        cache_key = call_args[0][0]
        ttl = call_args[0][1]
        cached_data = call_args[0][2]
        
        assert cache_key.startswith("session:")
        assert ttl > 0
        assert ttl <= session_manager.cache_ttl_seconds
        
        # Verify cached data structure
        cached_context = json.loads(cached_data)
        assert cached_context["user_id"] == str(user_id)
        assert cached_context["org_id"] == str(org_id)
        assert cached_context["ip_address"] == ip_address
        assert cached_context["device_type"] == "desktop"
        assert cached_context["is_active"] is True
    
    @pytest.mark.asyncio
    async def test_create_session_mobile_device(self, session_manager, mock_db, mock_redis, sample_mobile_user_agent):
        """Test session creation with mobile device fingerprinting"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        ip_address = "10.0.0.50"
        
        # Mock database and organization
        mock_db.add = Mock()
        mock_db.commit = Mock()
        mock_db.refresh = Mock()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "pro"
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_org
        
        mock_sessions_query = Mock()
        mock_sessions_query.filter.return_value.order_by.return_value.all.return_value = []
        
        def query_side_effect(model):
            if model == Organization:
                return mock_query
            elif model == Session:
                return mock_sessions_query
            return Mock()
        
        mock_db.query.side_effect = query_side_effect
        
        # Create session
        session = await session_manager.create_session(
            user_id=user_id,
            org_id=org_id,
            ip_address=ip_address,
            user_agent=sample_mobile_user_agent
        )
        
        # Verify mobile device detection
        assert session.device_type in ["mobile", "tablet"]
        assert session.user_agent == sample_mobile_user_agent
        
        # Verify Redis caching
        assert mock_redis.setex.called
    
    @pytest.mark.asyncio
    async def test_create_session_custom_expiry(self, session_manager, mock_db, mock_redis, sample_user_agent):
        """Test session creation with custom expiry days"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        ip_address = "172.16.0.1"
        custom_expiry_days = 30
        
        # Mock database and organization
        mock_db.add = Mock()
        mock_db.commit = Mock()
        mock_db.refresh = Mock()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "enterprise"
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_org
        
        mock_sessions_query = Mock()
        mock_sessions_query.filter.return_value.order_by.return_value.all.return_value = []
        
        def query_side_effect(model):
            if model == Organization:
                return mock_query
            elif model == Session:
                return mock_sessions_query
            return Mock()
        
        mock_db.query.side_effect = query_side_effect
        
        # Create session with custom expiry
        session = await session_manager.create_session(
            user_id=user_id,
            org_id=org_id,
            ip_address=ip_address,
            user_agent=sample_user_agent,
            expiry_days=custom_expiry_days
        )
        
        # Verify expiry is approximately 30 days from now
        expected_expiry = datetime.now(timezone.utc) + timedelta(days=custom_expiry_days)
        time_diff = abs((session.expires_at - expected_expiry).total_seconds())
        assert time_diff < 5  # Within 5 seconds
        
        # Verify Redis caching
        assert mock_redis.setex.called
    
    @pytest.mark.asyncio
    async def test_create_session_without_user_agent(self, session_manager, mock_db, mock_redis):
        """Test session creation without user agent (should use defaults)"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        ip_address = "203.0.113.42"
        
        # Mock database and organization
        mock_db.add = Mock()
        mock_db.commit = Mock()
        mock_db.refresh = Mock()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_org
        
        mock_sessions_query = Mock()
        mock_sessions_query.filter.return_value.order_by.return_value.all.return_value = []
        
        def query_side_effect(model):
            if model == Organization:
                return mock_query
            elif model == Session:
                return mock_sessions_query
            return Mock()
        
        mock_db.query.side_effect = query_side_effect
        
        # Create session without user agent
        session = await session_manager.create_session(
            user_id=user_id,
            org_id=org_id,
            ip_address=ip_address,
            user_agent=None
        )
        
        # Verify unknown device defaults
        assert session.device_type == "unknown"
        assert session.browser == "Unknown"
        assert session.os == "Unknown"
        
        # Verify Redis caching still works
        assert mock_redis.setex.called
    
    @pytest.mark.asyncio
    async def test_create_session_redis_unavailable(self, session_manager, mock_db, sample_user_agent):
        """Test session creation when Redis is unavailable (graceful degradation)"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        ip_address = "192.168.1.100"
        
        # Set Redis to None to simulate unavailability
        session_manager.redis = None
        
        # Mock database and organization
        mock_db.add = Mock()
        mock_db.commit = Mock()
        mock_db.refresh = Mock()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_org
        
        mock_sessions_query = Mock()
        mock_sessions_query.filter.return_value.order_by.return_value.all.return_value = []
        
        def query_side_effect(model):
            if model == Organization:
                return mock_query
            elif model == Session:
                return mock_sessions_query
            return Mock()
        
        mock_db.query.side_effect = query_side_effect
        
        # Create session (should succeed without Redis)
        session = await session_manager.create_session(
            user_id=user_id,
            org_id=org_id,
            ip_address=ip_address,
            user_agent=sample_user_agent
        )
        
        # Verify session was created successfully
        assert session.user_id == user_id
        assert session.org_id == org_id
        assert session.is_active is True
        
        # Verify database operations succeeded
        mock_db.add.assert_called_once()
        mock_db.commit.assert_called()
    
    @pytest.mark.asyncio
    async def test_create_session_redis_error(self, session_manager, mock_db, mock_redis, sample_user_agent):
        """Test session creation when Redis caching fails (should not block creation)"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        ip_address = "192.168.1.100"
        
        # Mock Redis to raise error
        mock_redis.setex.side_effect = Exception("Redis connection error")
        
        # Mock database and organization
        mock_db.add = Mock()
        mock_db.commit = Mock()
        mock_db.refresh = Mock()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_org
        
        mock_sessions_query = Mock()
        mock_sessions_query.filter.return_value.order_by.return_value.all.return_value = []
        
        def query_side_effect(model):
            if model == Organization:
                return mock_query
            elif model == Session:
                return mock_sessions_query
            return Mock()
        
        mock_db.query.side_effect = query_side_effect
        
        # Create session (should succeed despite Redis error)
        session = await session_manager.create_session(
            user_id=user_id,
            org_id=org_id,
            ip_address=ip_address,
            user_agent=sample_user_agent
        )
        
        # Verify session was created successfully
        assert session.user_id == user_id
        assert session.is_active is True
        
        # Verify Redis was attempted
        assert mock_redis.setex.called


class TestSessionValidationWithRedis:
    """Test session validation with Redis caching"""
    
    @pytest.mark.asyncio
    async def test_validate_session_cache_hit(self, session_manager, mock_db, mock_redis):
        """Test session validation with Redis cache hit"""
        session_id = uuid.uuid4()
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock cached session data
        cached_context = {
            "session_id": str(session_id),
            "user_id": str(user_id),
            "org_id": str(org_id),
            "ip_address": "192.168.1.100",
            "device_type": "desktop",
            "browser": "Chrome 120",
            "os": "Windows 10",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "last_activity_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
            "is_active": True
        }
        
        mock_redis.get.return_value = json.dumps(cached_context)
        
        # Validate session
        context = await session_manager.validate_session(session_id)
        
        # Verify context was returned from cache
        assert context is not None
        assert context["session_id"] == str(session_id)
        assert context["user_id"] == str(user_id)
        assert context["org_id"] == str(org_id)
        
        # Verify Redis was queried
        mock_redis.get.assert_called_once_with(f"session:{session_id}")
        
        # Verify database was NOT queried (cache hit)
        mock_db.query.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_validate_session_cache_miss(self, session_manager, mock_db, mock_redis):
        """Test session validation with Redis cache miss (falls back to DB)"""
        session_id = uuid.uuid4()
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database session with proper attribute setup
        mock_session = Mock(spec=Session)
        mock_session.id = session_id
        mock_session.user_id = user_id
        mock_session.org_id = org_id
        mock_session.ip_address = "192.168.1.100"
        mock_session.user_agent = "Mozilla/5.0 Test"
        mock_session.device_type = "desktop"
        mock_session.browser = "Chrome 120"
        mock_session.os = "Windows 10"
        mock_session.is_active = True
        mock_session.revoked_at = None
        mock_session.created_at = datetime.now(timezone.utc)
        mock_session.last_activity_at = datetime.now(timezone.utc)
        mock_session.expires_at = datetime.now(timezone.utc) + timedelta(days=7)
        
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_session
        mock_db.query.return_value = mock_query
        
        # Validate session without binding enforcement to simplify test
        context = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Verify context was returned from database
        assert context is not None
        assert context["session_id"] == str(session_id)
        assert context["user_id"] == str(user_id)
        assert context["org_id"] == str(org_id)
        
        # Verify Redis was queried first
        mock_redis.get.assert_called_once()
        
        # Verify database was queried (cache miss)
        mock_db.query.assert_called_once()
        
        # Verify result was cached for next time
        assert mock_redis.setex.called
    
    @pytest.mark.asyncio
    async def test_validate_session_expired_in_cache(self, session_manager, mock_db, mock_redis):
        """Test session validation when cached session is expired"""
        session_id = uuid.uuid4()
        
        # Mock cached session data with expired timestamp
        cached_context = {
            "session_id": str(session_id),
            "user_id": str(uuid.uuid4()),
            "org_id": str(uuid.uuid4()),
            "ip_address": "192.168.1.100",
            "device_type": "desktop",
            "browser": "Chrome 120",
            "os": "Windows 10",
            "created_at": (datetime.now(timezone.utc) - timedelta(days=8)).isoformat(),
            "last_activity_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),  # Expired
            "is_active": True
        }
        
        mock_redis.get.return_value = json.dumps(cached_context)
        
        # Mock database query returns None (session doesn't exist or was cleaned up)
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = None
        mock_db.query.return_value = mock_query
        
        # Validate session
        context = await session_manager.validate_session(session_id)
        
        # Verify None was returned (expired)
        assert context is None
        
        # Verify cache was invalidated
        assert mock_redis.delete.called
    
    @pytest.mark.asyncio
    async def test_validate_session_inactive_in_cache(self, session_manager, mock_db, mock_redis):
        """Test session validation when cached session is inactive"""
        session_id = uuid.uuid4()
        
        # Mock cached session data with is_active=False
        cached_context = {
            "session_id": str(session_id),
            "user_id": str(uuid.uuid4()),
            "org_id": str(uuid.uuid4()),
            "ip_address": "192.168.1.100",
            "device_type": "desktop",
            "browser": "Chrome 120",
            "os": "Windows 10",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "last_activity_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
            "is_active": False  # Inactive
        }
        
        mock_redis.get.return_value = json.dumps(cached_context)
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = None
        mock_db.query.return_value = mock_query
        
        # Validate session
        context = await session_manager.validate_session(session_id)
        
        # Verify None was returned (inactive)
        assert context is None
        
        # Verify cache was invalidated
        assert mock_redis.delete.called
    
    @pytest.mark.asyncio
    async def test_validate_session_not_found(self, session_manager, mock_db, mock_redis):
        """Test session validation when session doesn't exist"""
        session_id = uuid.uuid4()
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query returns None
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = None
        mock_db.query.return_value = mock_query
        
        # Validate session
        context = await session_manager.validate_session(session_id)
        
        # Verify None was returned
        assert context is None
    
    @pytest.mark.asyncio
    async def test_validate_session_redis_error(self, session_manager, mock_db, mock_redis):
        """Test session validation when Redis has error (falls back to DB)"""
        session_id = uuid.uuid4()
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock Redis error
        mock_redis.get.side_effect = Exception("Redis connection error")
        
        # Mock database session
        mock_session = Mock(spec=Session)
        mock_session.id = session_id
        mock_session.user_id = user_id
        mock_session.org_id = org_id
        mock_session.ip_address = "192.168.1.100"
        mock_session.device_type = "desktop"
        mock_session.browser = "Chrome 120"
        mock_session.os = "Windows 10"
        mock_session.is_active = True
        mock_session.revoked_at = None
        mock_session.created_at = datetime.now(timezone.utc)
        mock_session.last_activity_at = datetime.now(timezone.utc)
        mock_session.expires_at = datetime.now(timezone.utc) + timedelta(days=7)
        
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_session
        mock_db.query.return_value = mock_query
        
        # Validate session (should succeed despite Redis error)
        context = await session_manager.validate_session(session_id)
        
        # Verify context was returned from database
        assert context is not None
        assert context["session_id"] == str(session_id)
        
        # Verify database was queried
        mock_db.query.assert_called_once()


class TestSessionRevocationWithRedis:
    """Test session revocation with Redis cache invalidation"""
    
    @pytest.mark.asyncio
    async def test_revoke_session_invalidates_cache(self, session_manager, mock_db, mock_redis):
        """Test that revoking a session invalidates Redis cache"""
        session_id = uuid.uuid4()
        user_id = uuid.uuid4()
        
        # Mock database session
        mock_session = Mock(spec=Session)
        mock_session.id = session_id
        mock_session.user_id = user_id
        
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_session
        mock_db.query.return_value = mock_query
        
        # Revoke session
        result = await session_manager.revoke_session(session_id, user_id)
        
        # Verify revocation succeeded
        assert result is True
        assert mock_session.is_active is False
        assert mock_session.revoked_at is not None
        
        # Verify cache was invalidated
        mock_redis.delete.assert_called_once_with(f"session:{session_id}")
    
    @pytest.mark.asyncio
    async def test_revoke_all_sessions_invalidates_caches(self, session_manager, mock_db, mock_redis):
        """Test that revoking all sessions invalidates all Redis caches"""
        user_id = uuid.uuid4()
        current_session_id = uuid.uuid4()
        session_id_1 = uuid.uuid4()
        session_id_2 = uuid.uuid4()
        
        # Mock database sessions
        mock_session_1 = Mock(spec=Session)
        mock_session_1.id = session_id_1
        mock_session_1.is_active = True
        
        mock_session_2 = Mock(spec=Session)
        mock_session_2.id = session_id_2
        mock_session_2.is_active = True
        
        mock_query = Mock()
        mock_query.filter.return_value.filter.return_value.all.return_value = [mock_session_1, mock_session_2]
        mock_db.query.return_value = mock_query
        
        # Revoke all except current
        count = await session_manager.revoke_all_sessions(user_id, except_session_id=current_session_id)
        
        # Verify revocation
        assert count == 2
        
        # Verify caches were invalidated for both sessions
        assert mock_redis.delete.call_count == 2
    
    @pytest.mark.asyncio
    async def test_update_last_activity_invalidates_cache(self, session_manager, mock_db, mock_redis):
        """Test that updating last activity invalidates cache"""
        session_id = uuid.uuid4()
        
        # Mock database session
        mock_session = Mock(spec=Session)
        mock_session.id = session_id
        mock_session.is_active = True
        
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_session
        mock_db.query.return_value = mock_query
        
        # Update last activity
        await session_manager.update_last_activity(session_id)
        
        # Verify last_activity_at was updated
        assert mock_session.last_activity_at is not None
        
        # Verify cache was invalidated
        mock_redis.delete.assert_called_once_with(f"session:{session_id}")


class TestCacheTTL:
    """Test Redis cache TTL calculation"""
    
    @pytest.mark.asyncio
    async def test_cache_ttl_respects_session_expiry(self, session_manager, mock_db, mock_redis, sample_user_agent):
        """Test that cache TTL does not exceed session expiry"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        ip_address = "192.168.1.100"
        
        # Set short expiry (1 hour)
        expiry_days = 1/24  # 1 hour in days
        
        # Mock database and organization
        mock_db.add = Mock()
        mock_db.commit = Mock()
        mock_db.refresh = Mock()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_org
        
        mock_sessions_query = Mock()
        mock_sessions_query.filter.return_value.order_by.return_value.all.return_value = []
        
        def query_side_effect(model):
            if model == Organization:
                return mock_query
            elif model == Session:
                return mock_sessions_query
            return Mock()
        
        mock_db.query.side_effect = query_side_effect
        
        # Create session with short expiry
        session = await session_manager.create_session(
            user_id=user_id,
            org_id=org_id,
            ip_address=ip_address,
            user_agent=sample_user_agent,
            expiry_days=expiry_days
        )
        
        # Verify cache TTL
        call_args = mock_redis.setex.call_args
        ttl = call_args[0][1]
        
        # TTL should be less than or equal to session expiry (in seconds)
        expected_max_ttl = int(expiry_days * 24 * 3600)
        assert ttl <= expected_max_ttl


if __name__ == "__main__":
    # Run tests
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
