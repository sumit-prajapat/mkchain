"""
Comprehensive tests for Session Validation and Activity Tracking (Task 10.4)

Tests cover:
- Session validation with Redis caching (5-minute TTL)
- Session binding validation (IP and User-Agent matching)
- Cache invalidation on activity updates
- Expired session handling
- Redis unavailability graceful degradation

Requirements: 10.1-10.7
"""
import pytest
import pytest_asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, AsyncMock, MagicMock, patch
import uuid
import json

from services.session_manager import SessionManager
from models_auth_security import Session


class TestSessionValidation:
    """Tests for session validation with caching and binding"""
    
    @pytest.fixture
    def db_mock(self):
        """Mock database session"""
        return Mock()
    
    @pytest.fixture
    def redis_mock(self):
        """Mock Redis client"""
        redis = AsyncMock()
        redis.get = AsyncMock(return_value=None)
        redis.setex = AsyncMock()
        redis.delete = AsyncMock()
        return redis
    
    @pytest.fixture
    def session_manager(self, db_mock, redis_mock):
        """Create SessionManager with mocked dependencies"""
        return SessionManager(db_mock, redis_mock)
    
    @pytest.fixture
    def valid_session(self):
        """Create a valid session object"""
        now = datetime.now(timezone.utc)
        session_id = uuid.uuid4()
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        session = Session()
        session.id = session_id
        session.user_id = user_id
        session.org_id = org_id
        session.ip_address = "192.168.1.100"
        session.user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"
        session.device_type = "desktop"
        session.browser = "Chrome 120"
        session.os = "Windows 10"
        session.is_active = True
        session.created_at = now - timedelta(hours=1)
        session.last_activity_at = now - timedelta(minutes=5)
        session.expires_at = now + timedelta(days=7)
        session.revoked_at = None
        
        return session
    
    @pytest.mark.asyncio
    async def test_validate_session_cache_hit(self, session_manager, redis_mock, valid_session):
        """Test session validation with Redis cache hit"""
        session_id = valid_session.id
        now = datetime.now(timezone.utc)
        
        # Mock cached data
        cached_context = {
            "session_id": str(session_id),
            "user_id": str(valid_session.user_id),
            "org_id": str(valid_session.org_id),
            "ip_address": "192.168.1.100",
            "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
            "device_type": "desktop",
            "browser": "Chrome 120",
            "os": "Windows 10",
            "is_active": True,
            "created_at": (now - timedelta(hours=1)).isoformat(),
            "last_activity_at": (now - timedelta(minutes=5)).isoformat(),
            "expires_at": (now + timedelta(days=7)).isoformat()
        }
        
        redis_mock.get.return_value = json.dumps(cached_context)
        
        # Validate session without binding enforcement
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Verify result
        assert result is not None
        assert result["session_id"] == str(session_id)
        assert result["ip_address"] == "192.168.1.100"
        
        # Verify Redis was queried
        redis_mock.get.assert_called_once_with(f"session:{session_id}")
        
        # Verify database was NOT queried (cache hit)
        session_manager.db.query.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_validate_session_cache_miss_db_lookup(self, session_manager, redis_mock, db_mock, valid_session):
        """Test session validation with cache miss falls back to database"""
        session_id = valid_session.id
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate session without binding
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Verify result
        assert result is not None
        assert result["session_id"] == str(session_id)
        assert result["user_id"] == str(valid_session.user_id)
        assert result["ip_address"] == valid_session.ip_address
        
        # Verify database was queried
        db_mock.query.assert_called_once()
        
        # Verify result was cached with 5-minute TTL
        redis_mock.setex.assert_called_once()
        call_args = redis_mock.setex.call_args
        assert call_args[0][0] == f"session:{session_id}"
        assert call_args[0][1] == 300  # 5 minutes
        assert "session_id" in call_args[0][2]
    
    @pytest.mark.asyncio
    async def test_validate_session_binding_valid(self, session_manager, redis_mock, db_mock, valid_session):
        """Test session validation with matching IP and User-Agent"""
        session_id = valid_session.id
        
        # Mock cache miss to force DB lookup
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate with matching IP and User-Agent
        result = await session_manager.validate_session(
            session_id,
            current_ip="192.168.1.100",
            current_user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
            enforce_binding=True
        )
        
        # Should succeed - binding matches
        assert result is not None
        assert result["session_id"] == str(session_id)
    
    @pytest.mark.asyncio
    async def test_validate_session_binding_ip_mismatch(self, session_manager, redis_mock, db_mock, valid_session):
        """Test session validation rejects IP mismatch"""
        session_id = valid_session.id
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate with different IP address
        result = await session_manager.validate_session(
            session_id,
            current_ip="10.0.0.50",  # Different IP
            current_user_agent=valid_session.user_agent,
            enforce_binding=True
        )
        
        # Should fail - IP mismatch
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_session_binding_user_agent_mismatch(self, session_manager, redis_mock, db_mock, valid_session):
        """Test session validation rejects User-Agent mismatch"""
        session_id = valid_session.id
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate with different User-Agent
        result = await session_manager.validate_session(
            session_id,
            current_ip=valid_session.ip_address,
            current_user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 15_0) Mobile Safari",  # Different UA
            enforce_binding=True
        )
        
        # Should fail - User-Agent mismatch
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_session_binding_disabled(self, session_manager, redis_mock, db_mock, valid_session):
        """Test session validation allows mismatches when binding disabled"""
        session_id = valid_session.id
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate with different IP and UA but binding disabled
        result = await session_manager.validate_session(
            session_id,
            current_ip="10.0.0.50",
            current_user_agent="Different User Agent",
            enforce_binding=False  # Binding disabled
        )
        
        # Should succeed - binding check skipped
        assert result is not None
    
    @pytest.mark.asyncio
    async def test_validate_session_expired(self, session_manager, redis_mock, db_mock, valid_session):
        """Test expired session is automatically invalidated"""
        session_id = valid_session.id
        
        # Make session expired
        valid_session.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate session
        result = await session_manager.validate_session(session_id)
        
        # Should be None - session expired
        assert result is None
        
        # Verify session was marked inactive
        assert valid_session.is_active == False
        db_mock.commit.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_validate_session_revoked(self, session_manager, redis_mock, db_mock, valid_session):
        """Test revoked session is rejected"""
        session_id = valid_session.id
        
        # Mark session as revoked
        valid_session.revoked_at = datetime.now(timezone.utc)
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate session
        result = await session_manager.validate_session(session_id)
        
        # Should be None - session revoked
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_session_inactive(self, session_manager, redis_mock, db_mock, valid_session):
        """Test inactive session is rejected"""
        session_id = valid_session.id
        
        # Mark session as inactive
        valid_session.is_active = False
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate session
        result = await session_manager.validate_session(session_id)
        
        # Should be None - session inactive
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_session_not_found(self, session_manager, redis_mock, db_mock):
        """Test validation returns None for non-existent session"""
        session_id = uuid.uuid4()
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query returning None
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = None
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate session
        result = await session_manager.validate_session(session_id)
        
        # Should be None - not found
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_session_cache_ttl_limited_by_expiry(self, session_manager, redis_mock, db_mock, valid_session):
        """Test cache TTL is limited to session expiry time"""
        session_id = valid_session.id
        now = datetime.now(timezone.utc)
        
        # Set session to expire in 60 seconds
        valid_session.expires_at = now + timedelta(seconds=60)
        
        # Mock cache miss
        redis_mock.get.return_value = None
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate session
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Verify caching used shorter TTL (60 seconds instead of 300)
        redis_mock.setex.assert_called_once()
        call_args = redis_mock.setex.call_args
        assert call_args[0][1] == 60  # Should use session expiry, not cache_ttl_seconds
    
    @pytest.mark.asyncio
    async def test_validate_session_redis_unavailable(self, db_mock, valid_session):
        """Test validation works without Redis (graceful degradation)"""
        session_id = valid_session.id
        
        # Create manager without Redis
        session_manager = SessionManager(db_mock, redis_client=None)
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = valid_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Validate session
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Should succeed without Redis
        assert result is not None
        assert result["session_id"] == str(session_id)


class TestUpdateLastActivity:
    """Tests for update_last_activity with cache invalidation"""
    
    @pytest.fixture
    def db_mock(self):
        """Mock database session"""
        return Mock()
    
    @pytest.fixture
    def redis_mock(self):
        """Mock Redis client"""
        redis = AsyncMock()
        redis.delete = AsyncMock()
        return redis
    
    @pytest.fixture
    def session_manager(self, db_mock, redis_mock):
        """Create SessionManager with mocked dependencies"""
        return SessionManager(db_mock, redis_mock)
    
    @pytest.fixture
    def active_session(self):
        """Create an active session"""
        session = Session()
        session.id = uuid.uuid4()
        session.user_id = uuid.uuid4()
        session.org_id = uuid.uuid4()
        session.is_active = True
        session.last_activity_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        return session
    
    @pytest.mark.asyncio
    async def test_update_last_activity_success(self, session_manager, db_mock, redis_mock, active_session):
        """Test updating last activity timestamp"""
        session_id = active_session.id
        original_activity = active_session.last_activity_at
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = active_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Update activity
        await session_manager.update_last_activity(session_id)
        
        # Verify last_activity_at was updated
        assert active_session.last_activity_at > original_activity
        
        # Verify database commit
        db_mock.commit.assert_called_once()
        
        # Verify cache was invalidated
        redis_mock.delete.assert_called_once_with(f"session:{session_id}")
    
    @pytest.mark.asyncio
    async def test_update_last_activity_inactive_session(self, session_manager, db_mock, redis_mock, active_session):
        """Test updating activity for inactive session does nothing"""
        session_id = active_session.id
        original_activity = active_session.last_activity_at
        
        # Mark session inactive
        active_session.is_active = False
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = active_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Update activity
        await session_manager.update_last_activity(session_id)
        
        # Verify last_activity_at was NOT updated
        assert active_session.last_activity_at == original_activity
        
        # Verify no commit or cache invalidation
        db_mock.commit.assert_not_called()
        redis_mock.delete.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_update_last_activity_not_found(self, session_manager, db_mock, redis_mock):
        """Test updating activity for non-existent session"""
        session_id = uuid.uuid4()
        
        # Mock database query returning None
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = None
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Update activity - should not raise exception
        await session_manager.update_last_activity(session_id)
        
        # Verify no commit or cache invalidation
        db_mock.commit.assert_not_called()
        redis_mock.delete.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_update_last_activity_redis_unavailable(self, db_mock, active_session):
        """Test activity update works without Redis"""
        session_id = active_session.id
        
        # Create manager without Redis
        session_manager = SessionManager(db_mock, redis_client=None)
        
        # Mock database query
        query_mock = Mock()
        filter_mock = Mock()
        filter_mock.first.return_value = active_session
        query_mock.filter.return_value = filter_mock
        db_mock.query.return_value = query_mock
        
        # Update activity
        await session_manager.update_last_activity(session_id)
        
        # Should succeed and commit
        db_mock.commit.assert_called_once()


class TestSessionBindingValidation:
    """Tests for session binding validation helper"""
    
    @pytest.fixture
    def session_manager(self):
        """Create SessionManager for testing helper methods"""
        db_mock = Mock()
        return SessionManager(db_mock)
    
    def test_binding_validation_match(self, session_manager):
        """Test binding validation with matching IP and UA"""
        context = {
            "ip_address": "192.168.1.100",
            "user_agent": "Mozilla/5.0 Chrome/120.0.0.0"
        }
        
        result = session_manager._validate_session_binding(
            context,
            "192.168.1.100",
            "Mozilla/5.0 Chrome/120.0.0.0"
        )
        
        assert result == True
    
    def test_binding_validation_ip_mismatch(self, session_manager):
        """Test binding validation detects IP mismatch"""
        context = {
            "ip_address": "192.168.1.100",
            "user_agent": "Mozilla/5.0 Chrome/120.0.0.0"
        }
        
        result = session_manager._validate_session_binding(
            context,
            "10.0.0.50",  # Different IP
            "Mozilla/5.0 Chrome/120.0.0.0"
        )
        
        assert result == False
    
    def test_binding_validation_user_agent_mismatch(self, session_manager):
        """Test binding validation detects User-Agent mismatch"""
        context = {
            "ip_address": "192.168.1.100",
            "user_agent": "Mozilla/5.0 Chrome/120.0.0.0"
        }
        
        result = session_manager._validate_session_binding(
            context,
            "192.168.1.100",
            "Mozilla/5.0 Safari/15.0"  # Different UA
        )
        
        assert result == False
    
    def test_binding_validation_missing_current_context(self, session_manager):
        """Test binding validation allows when current context missing"""
        context = {
            "ip_address": "192.168.1.100",
            "user_agent": "Mozilla/5.0 Chrome/120.0.0.0"
        }
        
        # Missing IP
        result = session_manager._validate_session_binding(
            context,
            None,
            "Mozilla/5.0 Chrome/120.0.0.0"
        )
        assert result == True
        
        # Missing UA
        result = session_manager._validate_session_binding(
            context,
            "192.168.1.100",
            None
        )
        assert result == True
    
    def test_binding_validation_missing_session_context(self, session_manager):
        """Test binding validation handles missing session context"""
        context = {}
        
        result = session_manager._validate_session_binding(
            context,
            "192.168.1.100",
            "Mozilla/5.0 Chrome/120.0.0.0"
        )
        
        # Should return True when session context is missing
        # (validation can't be performed)
        assert result == True


if __name__ == "__main__":
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
