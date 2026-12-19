"""
Comprehensive Unit Tests for SessionManager

Tests all SessionManager methods and edge cases including:
- Session creation with device information capture
- Concurrent session limit enforcement terminating oldest sessions
- Session validation checking expiry and revocation
- revoke_all_sessions preserving current session
- Session binding validation
- Redis caching and graceful degradation

Requirements: 10.1-10.7, 11.1-11.5, 12.1-12.5
"""
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, AsyncMock, patch, call
import uuid
import json

from services.session_manager import SessionManager
from models_auth_security import Session
from models_organization import Organization
from services.audit_logger import AuditLogger


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def mock_db():
    """Create mock database session"""
    db = Mock()
    db.add = Mock()
    db.commit = Mock()
    db.refresh = Mock()
    db.query = Mock()
    return db


@pytest.fixture
def mock_redis():
    """Create mock Redis client with async methods"""
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    redis.setex = AsyncMock()
    redis.delete = AsyncMock()
    return redis


@pytest.fixture
def mock_audit_logger():
    """Create mock audit logger"""
    logger = Mock(spec=AuditLogger)
    logger.log_event = AsyncMock()
    logger.EVENT_SESSION_REVOKED = "session_revoked"
    logger.CATEGORY_SESSION = "session"
    logger.RESULT_SUCCESS = "success"
    logger.SEVERITY_INFO = "info"
    return logger


@pytest.fixture
def session_manager(mock_db, mock_redis, mock_audit_logger):
    """Create SessionManager instance with all mocks"""
    return SessionManager(mock_db, mock_redis, mock_audit_logger)


@pytest.fixture
def session_manager_no_redis(mock_db, mock_audit_logger):
    """Create SessionManager without Redis for degradation tests"""
    return SessionManager(mock_db, None, mock_audit_logger)


@pytest.fixture
def session_manager_no_audit(mock_db, mock_redis):
    """Create SessionManager without audit logger"""
    return SessionManager(mock_db, mock_redis, None)


def create_session_mock(
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    is_active: bool = True,
    last_activity_offset_minutes: int = 5,
    expires_in_days: int = 7
) -> Session:
    """
    Helper to create a mock Session object
    
    Args:
        user_id: User UUID
        org_id: Organization UUID
        is_active: Session active status
        last_activity_offset_minutes: Minutes ago for last_activity_at
        expires_in_days: Days from now for expires_at
    
    Returns:
        Mock Session object
    """
    now = datetime.now(timezone.utc)
    session = Mock(spec=Session)
    session.id = uuid.uuid4()
    session.user_id = user_id
    session.org_id = org_id
    session.ip_address = "192.168.1.100"
    session.user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"
    session.device_type = "desktop"
    session.browser = "Chrome 120"
    session.os = "Windows 10"
    session.country = None
    session.city = None
    session.is_active = is_active
    session.created_at = now - timedelta(hours=1)
    session.last_activity_at = now - timedelta(minutes=last_activity_offset_minutes)
    session.expires_at = now + timedelta(days=expires_in_days)
    session.revoked_at = None
    return session


# =============================================================================
# Test Session Creation with Device Information
# =============================================================================

class TestSessionCreationCapturesDeviceInfo:
    """Test that session creation captures device information (Req 10.1-10.7)"""
    
    @pytest.mark.asyncio
    async def test_create_session_captures_chrome_desktop(self, session_manager, mock_db, mock_redis):
        """Test session creation captures Chrome desktop device information"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        ip_address = "192.168.1.100"
        user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        
        # Mock organization query
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions to return empty list
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = []
            
            # Create session
            session = await session_manager.create_session(
                user_id=user_id,
                org_id=org_id,
                ip_address=ip_address,
                user_agent=user_agent
            )
        
        # Verify device information was captured
        assert session.user_id == user_id
        assert session.org_id == org_id
        assert session.ip_address == ip_address
        assert session.user_agent == user_agent
        assert session.device_type == "desktop"
        assert "Chrome" in session.browser
        assert "Windows" in session.os
        assert session.is_active is True
        
        # Verify session was added to database
        mock_db.add.assert_called_once()
        mock_db.commit.assert_called()
    
    @pytest.mark.asyncio
    async def test_create_session_captures_mobile_safari(self, session_manager, mock_db, mock_redis):
        """Test session creation captures mobile Safari device information"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        user_agent = "Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.0 Mobile/15E148 Safari/604.1"
        
        # Mock organization
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "pro"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = []
            
            session = await session_manager.create_session(
                user_id=user_id,
                org_id=org_id,
                ip_address="10.0.0.50",
                user_agent=user_agent
            )
        
        # Verify mobile device was detected
        assert session.device_type in ["mobile", "tablet"]
        assert session.user_agent == user_agent
    
    @pytest.mark.asyncio
    async def test_create_session_handles_missing_user_agent(self, session_manager, mock_db, mock_redis):
        """Test session creation handles missing user agent gracefully"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = []
            
            session = await session_manager.create_session(
                user_id=user_id,
                org_id=org_id,
                ip_address="192.168.1.1",
                user_agent=None
            )
        
        # Verify default values for unknown device
        assert session.device_type == "unknown"
        assert session.browser == "Unknown"
        assert session.os == "Unknown"
    
    @pytest.mark.asyncio
    async def test_create_session_sets_expiry_correctly(self, session_manager, mock_db, mock_redis):
        """Test session creation sets expiry time correctly"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = []
            
            # Create session with default expiry
            session = await session_manager.create_session(
                user_id=user_id,
                org_id=org_id,
                ip_address="192.168.1.1"
            )
        
        # Verify expiry is set to 7 days from now (default)
        now = datetime.now(timezone.utc)
        expected_expiry = now + timedelta(days=7)
        
        # Allow 1 minute tolerance for test execution time
        assert abs((session.expires_at - expected_expiry).total_seconds()) < 60
    
    @pytest.mark.asyncio
    async def test_create_session_custom_expiry(self, session_manager, mock_db, mock_redis):
        """Test session creation with custom expiry days"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = []
            
            # Create session with 30 day expiry
            session = await session_manager.create_session(
                user_id=user_id,
                org_id=org_id,
                ip_address="192.168.1.1",
                expiry_days=30
            )
        
        # Verify expiry is set to 30 days
        now = datetime.now(timezone.utc)
        expected_expiry = now + timedelta(days=30)
        assert abs((session.expires_at - expected_expiry).total_seconds()) < 60
    
    @pytest.mark.asyncio
    async def test_create_session_caches_in_redis(self, session_manager, mock_db, mock_redis):
        """Test session creation caches data in Redis"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = []
            
            session = await session_manager.create_session(
                user_id=user_id,
                org_id=org_id,
                ip_address="192.168.1.1"
            )
        
        # Verify Redis caching was called
        mock_redis.setex.assert_called_once()
        
        # Verify cache key format
        call_args = mock_redis.setex.call_args
        cache_key = call_args[0][0]
        ttl = call_args[0][1]
        cached_data = call_args[0][2]
        
        assert cache_key == f"session:{session.id}"
        assert ttl > 0
        assert ttl <= session_manager.cache_ttl_seconds
        
        # Verify cached data contains session info
        cached_context = json.loads(cached_data)
        assert cached_context["user_id"] == str(user_id)
        assert cached_context["org_id"] == str(org_id)


# =============================================================================
# Test Concurrent Session Limit Enforcement
# =============================================================================

class TestConcurrentSessionLimitTerminatesOldest:
    """Test concurrent session limit enforcement (Req 12.1-12.5)"""
    
    @pytest.mark.asyncio
    async def test_enforce_limit_terminates_oldest_session(self, session_manager, mock_db, mock_audit_logger):
        """Test that oldest session is terminated when limit exceeded"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock free tier organization (limit of 2)
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Create 3 sessions with different activity times
        oldest_session = create_session_mock(user_id, org_id, last_activity_offset_minutes=120)
        middle_session = create_session_mock(user_id, org_id, last_activity_offset_minutes=60)
        newest_session = create_session_mock(user_id, org_id, last_activity_offset_minutes=5)
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = [oldest_session, middle_session, newest_session]
            
            # Enforce limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify oldest session was terminated
        assert oldest_session.is_active is False
        assert oldest_session.revoked_at is not None
        
        # Verify newer sessions remain active
        assert middle_session.is_active is True
        assert newest_session.is_active is True
        
        # Verify database commit
        mock_db.commit.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_enforce_limit_terminates_multiple_sessions(self, session_manager, mock_db, mock_audit_logger):
        """Test that multiple oldest sessions are terminated"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock free tier organization (limit of 2)
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Create 5 sessions
        sessions = [
            create_session_mock(user_id, org_id, last_activity_offset_minutes=i * 20)
            for i in range(5, 0, -1)  # 100, 80, 60, 40, 20 minutes ago
        ]
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = sessions
            
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify 3 oldest sessions were terminated (5 - 2 limit = 3)
        assert sessions[0].is_active is False
        assert sessions[1].is_active is False
        assert sessions[2].is_active is False
        
        # Verify 2 newest remain active
        assert sessions[3].is_active is True
        assert sessions[4].is_active is True
    
    @pytest.mark.asyncio
    async def test_enforce_limit_no_termination_within_limit(self, session_manager, mock_db, mock_audit_logger):
        """Test no sessions terminated when within limit"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock free tier (limit of 2)
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Create only 2 sessions (at limit)
        session1 = create_session_mock(user_id, org_id, last_activity_offset_minutes=30)
        session2 = create_session_mock(user_id, org_id, last_activity_offset_minutes=5)
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = [session1, session2]
            
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify both sessions remain active
        assert session1.is_active is True
        assert session2.is_active is True
        
        # Verify no audit events
        mock_audit_logger.log_event.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_enforce_limit_respects_tier_limits(self, session_manager, mock_db, mock_audit_logger):
        """Test different limits for different tiers"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Test pro tier (limit of 5)
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "pro"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Create 7 sessions
        sessions = [
            create_session_mock(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(7, 0, -1)
        ]
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = sessions
            
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify 2 oldest terminated (7 - 5 = 2)
        assert sessions[0].is_active is False
        assert sessions[1].is_active is False
        
        # Verify 5 newest remain active
        for session in sessions[2:]:
            assert session.is_active is True


# =============================================================================
# Test Session Validation Checks Expiry and Revocation
# =============================================================================

class TestSessionValidationChecksExpiryAndRevocation:
    """Test session validation checks (Req 10.3-10.7, 11.1)"""
    
    @pytest.mark.asyncio
    async def test_validate_session_rejects_expired(self, session_manager, mock_db, mock_redis):
        """Test validation rejects expired session"""
        session_id = uuid.uuid4()
        
        # Create expired session
        now = datetime.now(timezone.utc)
        expired_session = create_session_mock(uuid.uuid4(), uuid.uuid4())
        expired_session.id = session_id
        expired_session.expires_at = now - timedelta(hours=1)  # Expired
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = expired_session
        
        # Validate session
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Should return None for expired session
        assert result is None
        
        # Verify session was marked inactive
        assert expired_session.is_active is False
        mock_db.commit.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_validate_session_rejects_revoked(self, session_manager, mock_db, mock_redis):
        """Test validation rejects revoked session"""
        session_id = uuid.uuid4()
        
        # Create revoked session
        revoked_session = create_session_mock(uuid.uuid4(), uuid.uuid4())
        revoked_session.id = session_id
        revoked_session.revoked_at = datetime.now(timezone.utc)
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = revoked_session
        
        # Validate session
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Should return None for revoked session
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_session_rejects_inactive(self, session_manager, mock_db, mock_redis):
        """Test validation rejects inactive session"""
        session_id = uuid.uuid4()
        
        # Create inactive session
        inactive_session = create_session_mock(uuid.uuid4(), uuid.uuid4(), is_active=False)
        inactive_session.id = session_id
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = inactive_session
        
        # Validate session
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Should return None for inactive session
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_session_accepts_valid(self, session_manager, mock_db, mock_redis):
        """Test validation accepts valid session"""
        session_id = uuid.uuid4()
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Create valid session
        valid_session = create_session_mock(user_id, org_id)
        valid_session.id = session_id
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = valid_session
        
        # Validate session
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Should return session context
        assert result is not None
        assert result["session_id"] == str(session_id)
        assert result["user_id"] == str(user_id)
        assert result["org_id"] == str(org_id)
        assert result["is_active"] is True
    
    @pytest.mark.asyncio
    async def test_validate_session_not_found(self, session_manager, mock_db, mock_redis):
        """Test validation returns None for non-existent session"""
        session_id = uuid.uuid4()
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query returning None
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        # Validate session
        result = await session_manager.validate_session(session_id, enforce_binding=False)
        
        # Should return None
        assert result is None


# =============================================================================
# Test revoke_all_sessions Preserves Current Session
# =============================================================================

class TestRevokeAllSessionsPreservesCurrent:
    """Test revoke_all_sessions preserves current session (Req 11.2-11.3)"""
    
    @pytest.mark.asyncio
    async def test_revoke_all_preserves_current_session(self, session_manager, mock_db, mock_redis):
        """Test that current session is preserved when revoking all"""
        user_id = uuid.uuid4()
        current_session_id = uuid.uuid4()
        
        # Create sessions
        current_session = create_session_mock(user_id, uuid.uuid4())
        current_session.id = current_session_id
        
        other_session1 = create_session_mock(user_id, uuid.uuid4())
        other_session2 = create_session_mock(user_id, uuid.uuid4())
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.filter.return_value.all.return_value = [
            other_session1, other_session2
        ]
        mock_db.query.return_value = mock_query
        
        # Revoke all except current
        count = await session_manager.revoke_all_sessions(user_id, except_session_id=current_session_id)
        
        # Verify count
        assert count == 2
        
        # Verify other sessions were revoked
        assert other_session1.is_active is False
        assert other_session1.revoked_at is not None
        assert other_session2.is_active is False
        assert other_session2.revoked_at is not None
        
        # Verify database commit
        mock_db.commit.assert_called_once()
        
        # Verify Redis cache invalidation for revoked sessions
        assert mock_redis.delete.call_count == 2
    
    @pytest.mark.asyncio
    async def test_revoke_all_without_exception(self, session_manager, mock_db, mock_redis):
        """Test revoking all sessions without preserving any"""
        user_id = uuid.uuid4()
        
        # Create sessions
        session1 = create_session_mock(user_id, uuid.uuid4())
        session2 = create_session_mock(user_id, uuid.uuid4())
        session3 = create_session_mock(user_id, uuid.uuid4())
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.all.return_value = [session1, session2, session3]
        mock_db.query.return_value = mock_query
        
        # Revoke all sessions
        count = await session_manager.revoke_all_sessions(user_id, except_session_id=None)
        
        # Verify all were revoked
        assert count == 3
        assert session1.is_active is False
        assert session2.is_active is False
        assert session3.is_active is False
    
    @pytest.mark.asyncio
    async def test_revoke_all_returns_zero_when_no_sessions(self, session_manager, mock_db, mock_redis):
        """Test revoke_all returns 0 when user has no active sessions"""
        user_id = uuid.uuid4()
        
        # Mock database query returning empty list
        mock_query = Mock()
        mock_query.filter.return_value.all.return_value = []
        mock_db.query.return_value = mock_query
        
        # Revoke all sessions
        count = await session_manager.revoke_all_sessions(user_id)
        
        # Should return 0
        assert count == 0
        
        # No commit should be made
        mock_db.commit.assert_called_once()  # Still commits even with no changes


# =============================================================================
# Test Session Binding Validation
# =============================================================================

class TestSessionBindingValidation:
    """Test session binding validation (Req 10.4)"""
    
    @pytest.mark.asyncio
    async def test_binding_validation_accepts_matching_ip_and_ua(self, session_manager, mock_db, mock_redis):
        """Test binding validation accepts matching IP and User-Agent"""
        session_id = uuid.uuid4()
        
        # Create session
        session = create_session_mock(uuid.uuid4(), uuid.uuid4())
        session.id = session_id
        session.ip_address = "192.168.1.100"
        session.user_agent = "Mozilla/5.0 Chrome/120.0.0.0"
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = session
        
        # Validate with matching IP and UA
        result = await session_manager.validate_session(
            session_id,
            current_ip="192.168.1.100",
            current_user_agent="Mozilla/5.0 Chrome/120.0.0.0",
            enforce_binding=True
        )
        
        # Should accept
        assert result is not None
        assert result["session_id"] == str(session_id)
    
    @pytest.mark.asyncio
    async def test_binding_validation_rejects_ip_mismatch(self, session_manager, mock_db, mock_redis):
        """Test binding validation rejects IP address mismatch"""
        session_id = uuid.uuid4()
        
        # Create session
        session = create_session_mock(uuid.uuid4(), uuid.uuid4())
        session.id = session_id
        session.ip_address = "192.168.1.100"
        session.user_agent = "Mozilla/5.0 Chrome/120.0.0.0"
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = session
        
        # Validate with different IP
        result = await session_manager.validate_session(
            session_id,
            current_ip="10.0.0.50",  # Different IP
            current_user_agent="Mozilla/5.0 Chrome/120.0.0.0",
            enforce_binding=True
        )
        
        # Should reject
        assert result is None
    
    @pytest.mark.asyncio
    async def test_binding_validation_rejects_user_agent_mismatch(self, session_manager, mock_db, mock_redis):
        """Test binding validation rejects User-Agent mismatch"""
        session_id = uuid.uuid4()
        
        # Create session
        session = create_session_mock(uuid.uuid4(), uuid.uuid4())
        session.id = session_id
        session.ip_address = "192.168.1.100"
        session.user_agent = "Mozilla/5.0 Chrome/120.0.0.0"
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = session
        
        # Validate with different User-Agent
        result = await session_manager.validate_session(
            session_id,
            current_ip="192.168.1.100",
            current_user_agent="Mozilla/5.0 Safari/15.0",  # Different UA
            enforce_binding=True
        )
        
        # Should reject
        assert result is None
    
    @pytest.mark.asyncio
    async def test_binding_validation_disabled_allows_mismatch(self, session_manager, mock_db, mock_redis):
        """Test that binding validation can be disabled"""
        session_id = uuid.uuid4()
        
        # Create session
        session = create_session_mock(uuid.uuid4(), uuid.uuid4())
        session.id = session_id
        session.ip_address = "192.168.1.100"
        session.user_agent = "Mozilla/5.0 Chrome/120.0.0.0"
        
        # Mock cache miss
        mock_redis.get.return_value = None
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = session
        
        # Validate with different IP/UA but binding disabled
        result = await session_manager.validate_session(
            session_id,
            current_ip="10.0.0.50",
            current_user_agent="Different User Agent",
            enforce_binding=False  # Disabled
        )
        
        # Should accept
        assert result is not None


# =============================================================================
# Test Additional Session Manager Methods
# =============================================================================

class TestAdditionalSessionManagerMethods:
    """Test other SessionManager methods"""
    
    @pytest.mark.asyncio
    async def test_revoke_session_success(self, session_manager, mock_db, mock_redis):
        """Test successful session revocation"""
        user_id = uuid.uuid4()
        session_id = uuid.uuid4()
        
        # Create session
        session = create_session_mock(user_id, uuid.uuid4())
        session.id = session_id
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = session
        
        # Revoke session
        result = await session_manager.revoke_session(session_id, user_id)
        
        # Verify success
        assert result is True
        assert session.is_active is False
        assert session.revoked_at is not None
        
        # Verify database commit
        mock_db.commit.assert_called_once()
        
        # Verify cache invalidation
        mock_redis.delete.assert_called_once_with(f"session:{session_id}")
    
    @pytest.mark.asyncio
    async def test_revoke_session_unauthorized(self, session_manager, mock_db, mock_redis):
        """Test revoking session of different user fails"""
        user_id = uuid.uuid4()
        other_user_id = uuid.uuid4()
        session_id = uuid.uuid4()
        
        # Create session owned by other user
        session = create_session_mock(other_user_id, uuid.uuid4())
        session.id = session_id
        
        # Mock database query returns None (authorization check in filter)
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        # Attempt to revoke
        result = await session_manager.revoke_session(session_id, user_id)
        
        # Should fail
        assert result is False
        
        # No commit or cache invalidation
        mock_db.commit.assert_not_called()
        mock_redis.delete.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_get_active_sessions_filters_correctly(self, session_manager, mock_db):
        """Test get_active_sessions returns only active, non-expired sessions"""
        user_id = uuid.uuid4()
        
        # Create mock sessions
        active_session1 = create_session_mock(user_id, uuid.uuid4())
        active_session2 = create_session_mock(user_id, uuid.uuid4())
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.order_by.return_value.all.return_value = [
            active_session1, active_session2
        ]
        
        # Get active sessions
        sessions = await session_manager.get_active_sessions(user_id)
        
        # Verify results
        assert len(sessions) == 2
        assert active_session1 in sessions
        assert active_session2 in sessions
    
    @pytest.mark.asyncio
    async def test_update_last_activity_success(self, session_manager, mock_db, mock_redis):
        """Test updating last activity timestamp"""
        session_id = uuid.uuid4()
        
        # Create session
        session = create_session_mock(uuid.uuid4(), uuid.uuid4())
        session.id = session_id
        original_activity = session.last_activity_at
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = session
        
        # Update activity
        await session_manager.update_last_activity(session_id)
        
        # Verify timestamp was updated
        assert session.last_activity_at > original_activity
        
        # Verify database commit
        mock_db.commit.assert_called_once()
        
        # Verify cache invalidation
        mock_redis.delete.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_update_last_activity_inactive_session_no_update(self, session_manager, mock_db, mock_redis):
        """Test updating activity on inactive session does nothing"""
        session_id = uuid.uuid4()
        
        # Create inactive session
        session = create_session_mock(uuid.uuid4(), uuid.uuid4(), is_active=False)
        session.id = session_id
        original_activity = session.last_activity_at
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = session
        
        # Update activity
        await session_manager.update_last_activity(session_id)
        
        # Verify no update
        assert session.last_activity_at == original_activity
        mock_db.commit.assert_not_called()
        mock_redis.delete.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_get_session_count(self, session_manager, mock_db):
        """Test getting active session count"""
        user_id = uuid.uuid4()
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.count.return_value = 3
        
        # Get count
        count = await session_manager.get_session_count(user_id)
        
        # Verify
        assert count == 3
    
    @pytest.mark.asyncio
    async def test_cleanup_expired_sessions(self, session_manager, mock_db):
        """Test cleanup of expired sessions"""
        # Create expired sessions
        expired1 = create_session_mock(uuid.uuid4(), uuid.uuid4())
        expired2 = create_session_mock(uuid.uuid4(), uuid.uuid4())
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.all.return_value = [expired1, expired2]
        
        # Cleanup
        count = await session_manager.cleanup_expired_sessions()
        
        # Verify
        assert count == 2
        assert expired1.is_active is False
        assert expired2.is_active is False
        mock_db.commit.assert_called_once()


# =============================================================================
# Test Graceful Degradation Without Redis
# =============================================================================

class TestGracefulDegradationWithoutRedis:
    """Test SessionManager works without Redis (Req 19.5, 24.4)"""
    
    @pytest.mark.asyncio
    async def test_create_session_without_redis(self, session_manager_no_redis, mock_db):
        """Test session creation works without Redis"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        with patch.object(session_manager_no_redis, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = []
            
            # Create session
            session = await session_manager_no_redis.create_session(
                user_id=user_id,
                org_id=org_id,
                ip_address="192.168.1.1"
            )
        
        # Should succeed without Redis
        assert session.user_id == user_id
        assert session.is_active is True
    
    @pytest.mark.asyncio
    async def test_validate_session_without_redis(self, session_manager_no_redis, mock_db):
        """Test session validation works without Redis"""
        session_id = uuid.uuid4()
        
        # Create valid session
        valid_session = create_session_mock(uuid.uuid4(), uuid.uuid4())
        valid_session.id = session_id
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.first.return_value = valid_session
        
        # Validate
        result = await session_manager_no_redis.validate_session(session_id, enforce_binding=False)
        
        # Should succeed
        assert result is not None
        assert result["session_id"] == str(session_id)


# =============================================================================
# Test Edge Cases
# =============================================================================

class TestEdgeCases:
    """Test edge cases and error conditions"""
    
    @pytest.mark.asyncio
    async def test_enforce_limit_without_audit_logger(self, session_manager_no_audit, mock_db):
        """Test enforcement works without audit logger"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "free"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Create 3 sessions
        sessions = [
            create_session_mock(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(3, 0, -1)
        ]
        
        with patch.object(session_manager_no_audit, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = sessions
            
            # Should not raise exception
            await session_manager_no_audit.enforce_concurrent_limit(user_id, org_id)
        
        # Verify oldest was terminated
        assert sessions[0].is_active is False
    
    @pytest.mark.asyncio
    async def test_enforce_limit_unknown_tier_defaults_to_free(self, session_manager, mock_db, mock_audit_logger):
        """Test unknown tier defaults to free tier limit"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with unknown tier
        mock_org = Mock(spec=Organization)
        mock_org.plan_tier = "unknown_tier"
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Create 3 sessions (over free tier limit of 2)
        sessions = [
            create_session_mock(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(3, 0, -1)
        ]
        
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = sessions
            
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Should default to free tier limit (2), terminating 1 session
        assert sessions[0].is_active is False
        assert sessions[1].is_active is True
        assert sessions[2].is_active is True


if __name__ == "__main__":
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
