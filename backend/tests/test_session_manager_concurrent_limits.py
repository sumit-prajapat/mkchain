"""
Tests for SessionManager concurrent session limit enforcement
Tests requirement 12.1-12.5: Concurrent Session Limits
"""
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, AsyncMock, MagicMock, patch
import uuid

from services.session_manager import SessionManager
from models_auth_security import Session
from models_organization import Organization
from services.audit_logger import AuditLogger


@pytest.fixture
def mock_db():
    """Create mock database session"""
    return Mock()


@pytest.fixture
def mock_redis():
    """Create mock Redis client"""
    return Mock()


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
    """Create SessionManager instance with mocks"""
    return SessionManager(mock_db, mock_redis, mock_audit_logger)


def create_mock_session(user_id: uuid.UUID, org_id: uuid.UUID, last_activity_offset_minutes: int = 0):
    """
    Helper to create a mock Session object
    
    Args:
        user_id: User UUID
        org_id: Organization UUID
        last_activity_offset_minutes: Minutes to subtract from now for last_activity_at
    
    Returns:
        Mock Session object
    """
    now = datetime.now(timezone.utc)
    session = Mock(spec=Session)
    session.id = uuid.uuid4()
    session.user_id = user_id
    session.org_id = org_id
    session.ip_address = "192.168.1.1"
    session.user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"
    session.device_type = "desktop"
    session.browser = "Chrome 120"
    session.os = "Windows 10"
    session.is_active = True
    session.created_at = now - timedelta(days=1)
    session.last_activity_at = now - timedelta(minutes=last_activity_offset_minutes)
    session.expires_at = now + timedelta(days=6)
    session.revoked_at = None
    return session


class TestConcurrentSessionLimits:
    """Tests for concurrent session limit enforcement (Requirement 12.1-12.5)"""
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_free_tier(self, session_manager, mock_db, mock_audit_logger):
        """
        Test: Free tier allows 2 concurrent sessions
        Requirement 12.1: WHERE an Organization has Free tier, THE Session_Manager SHALL allow 2 concurrent sessions per User
        """
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with free tier
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "free"
        
        # Create 3 active sessions (oldest to newest by last_activity)
        session1 = create_mock_session(user_id, org_id, last_activity_offset_minutes=60)  # Oldest
        session2 = create_mock_session(user_id, org_id, last_activity_offset_minutes=30)  # Middle
        session3 = create_mock_session(user_id, org_id, last_activity_offset_minutes=5)   # Newest
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions to return all 3 sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = [session1, session2, session3]
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: Only session1 (oldest) should be terminated
        assert session1.is_active == False
        assert session1.revoked_at is not None
        
        # Verify: session2 and session3 remain active
        assert session2.is_active == True
        assert session3.is_active == True
        
        # Verify database commit was called
        mock_db.commit.assert_called_once()
        
        # Verify audit log was called for the terminated session
        assert mock_audit_logger.log_event.call_count == 1
        call_args = mock_audit_logger.log_event.call_args
        assert call_args.kwargs['user_id'] == user_id
        assert call_args.kwargs['org_id'] == org_id
        assert call_args.kwargs['event_type'] == "session_revoked"
        assert call_args.kwargs['metadata']['reason'] == "concurrent_session_limit_exceeded"
        assert call_args.kwargs['metadata']['limit'] == 2
        assert call_args.kwargs['metadata']['tier'] == "free"
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_pro_tier(self, session_manager, mock_db, mock_audit_logger):
        """
        Test: Pro tier allows 5 concurrent sessions
        Requirement 12.2: WHERE an Organization has Pro tier, THE Session_Manager SHALL allow 5 concurrent sessions per User
        """
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with pro tier
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "pro"
        
        # Create 7 active sessions (should terminate 2 oldest)
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(7, 0, -1)  # 70, 60, 50, 40, 30, 20, 10 minutes ago
        ]
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: First 2 sessions (oldest) should be terminated
        assert sessions[0].is_active == False  # 70 min ago
        assert sessions[1].is_active == False  # 60 min ago
        
        # Verify: Last 5 sessions remain active
        for session in sessions[2:]:
            assert session.is_active == True
        
        # Verify database commit was called
        mock_db.commit.assert_called_once()
        
        # Verify audit log was called twice (for 2 terminated sessions)
        assert mock_audit_logger.log_event.call_count == 2
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_enterprise_tier(self, session_manager, mock_db, mock_audit_logger):
        """
        Test: Enterprise tier allows 10 concurrent sessions
        Requirement 12.3: WHERE an Organization has Enterprise tier, THE Session_Manager SHALL allow 10 concurrent sessions per User
        """
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with enterprise tier
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "enterprise"
        
        # Create 12 active sessions (should terminate 2 oldest)
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=i * 5)
            for i in range(12, 0, -1)
        ]
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: First 2 sessions (oldest) should be terminated
        assert sessions[0].is_active == False
        assert sessions[1].is_active == False
        
        # Verify: Last 10 sessions remain active
        for session in sessions[2:]:
            assert session.is_active == True
        
        # Verify database commit was called
        mock_db.commit.assert_called_once()
        
        # Verify audit log was called twice
        assert mock_audit_logger.log_event.call_count == 2
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_terminates_oldest_by_activity(self, session_manager, mock_db, mock_audit_logger):
        """
        Test: Oldest inactive sessions are terminated first
        Requirement 12.4: WHEN a User exceeds concurrent session limit, THE Session_Manager SHALL terminate the oldest inactive session
        """
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with free tier (limit of 2)
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "free"
        
        # Create sessions with different last_activity times
        oldest_session = create_mock_session(user_id, org_id, last_activity_offset_minutes=120)
        middle_session = create_mock_session(user_id, org_id, last_activity_offset_minutes=60)
        newest_session = create_mock_session(user_id, org_id, last_activity_offset_minutes=5)
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions - return in random order to test sorting
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = [newest_session, oldest_session, middle_session]
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: oldest_session was terminated
        assert oldest_session.is_active == False
        assert oldest_session.revoked_at is not None
        
        # Verify: middle and newest sessions remain active
        assert middle_session.is_active == True
        assert newest_session.is_active == True
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_logs_to_audit(self, session_manager, mock_db, mock_audit_logger):
        """
        Test: Session termination is logged to audit
        Requirement 12.5: WHEN a session is auto-terminated due to limit, THE Audit_Logger SHALL record the termination event
        """
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "free"
        
        # Create 3 sessions
        session1 = create_mock_session(user_id, org_id, last_activity_offset_minutes=60)
        session2 = create_mock_session(user_id, org_id, last_activity_offset_minutes=30)
        session3 = create_mock_session(user_id, org_id, last_activity_offset_minutes=5)
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = [session1, session2, session3]
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify audit logger was called with correct parameters
        mock_audit_logger.log_event.assert_called_once()
        call_kwargs = mock_audit_logger.log_event.call_args.kwargs
        
        assert call_kwargs['org_id'] == org_id
        assert call_kwargs['user_id'] == user_id
        assert call_kwargs['event_type'] == "session_revoked"
        assert call_kwargs['event_category'] == "session"
        assert call_kwargs['ip_address'] == session1.ip_address
        assert call_kwargs['user_agent'] == session1.user_agent
        assert call_kwargs['result'] == "success"
        assert call_kwargs['severity'] == "info"
        
        # Verify metadata contains required fields
        metadata = call_kwargs['metadata']
        assert metadata['reason'] == "concurrent_session_limit_exceeded"
        assert metadata['tier'] == "free"
        assert metadata['limit'] == 2
        assert metadata['session_id'] == str(session1.id)
        assert metadata['device_type'] == session1.device_type
        assert metadata['browser'] == session1.browser
        assert metadata['os'] == session1.os
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_no_termination_within_limit(self, session_manager, mock_db, mock_audit_logger):
        """Test: No sessions terminated when within limit"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with pro tier (limit of 5)
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "pro"
        
        # Create only 3 active sessions (under the limit)
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(3, 0, -1)
        ]
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: All sessions remain active
        for session in sessions:
            assert session.is_active == True
            assert session.revoked_at is None
        
        # Verify: No audit events logged (no terminations)
        mock_audit_logger.log_event.assert_not_called()
        
        # Verify: commit was still called (even though no changes)
        mock_db.commit.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_exact_limit(self, session_manager, mock_db, mock_audit_logger):
        """Test: No termination when exactly at limit"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with free tier (limit of 2)
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "free"
        
        # Create exactly 2 active sessions (at the limit)
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=30),
            create_mock_session(user_id, org_id, last_activity_offset_minutes=5)
        ]
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: All sessions remain active
        for session in sessions:
            assert session.is_active == True
        
        # Verify: No audit events logged
        mock_audit_logger.log_event.assert_not_called()
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_org_not_found_defaults_to_free(self, session_manager, mock_db, mock_audit_logger):
        """Test: Defaults to free tier limit when organization not found"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock database query returning None (org not found)
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        # Create 4 active sessions (over free tier limit of 2)
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(4, 0, -1)
        ]
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: First 2 sessions (oldest) are terminated (4 sessions - 2 limit = 2 terminated)
        assert sessions[0].is_active == False
        assert sessions[1].is_active == False
        
        # Verify: Last 2 sessions remain active
        assert sessions[2].is_active == True
        assert sessions[3].is_active == True
        
        # Verify audit logger called twice
        assert mock_audit_logger.log_event.call_count == 2
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_case_insensitive_tier(self, session_manager, mock_db, mock_audit_logger):
        """Test: Tier matching is case-insensitive"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with uppercase tier
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "PRO"  # Uppercase
        
        # Create 7 active sessions (over pro tier limit of 5)
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(7, 0, -1)
        ]
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: 2 oldest sessions terminated (7 - 5 = 2)
        assert sessions[0].is_active == False
        assert sessions[1].is_active == False
        
        # Verify: metadata reflects pro tier
        call_kwargs = mock_audit_logger.log_event.call_args.kwargs
        assert call_kwargs['metadata']['tier'] == "pro"
        assert call_kwargs['metadata']['limit'] == 5
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_null_plan_tier_defaults_to_free(self, session_manager, mock_db, mock_audit_logger):
        """Test: Null plan_tier defaults to free tier"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization with None plan_tier
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = None
        
        # Create 3 active sessions (over free tier limit of 2)
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(3, 0, -1)
        ]
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: 1 oldest session terminated (3 - 2 = 1)
        assert sessions[0].is_active == False
        
        # Verify: metadata reflects free tier
        call_kwargs = mock_audit_logger.log_event.call_args.kwargs
        assert call_kwargs['metadata']['tier'] == "free"
        assert call_kwargs['metadata']['limit'] == 2
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_audit_failure_doesnt_block(self, session_manager, mock_db, mock_audit_logger):
        """Test: Audit logging failure doesn't prevent session termination"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "free"
        
        # Create 3 sessions
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(3, 0, -1)
        ]
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Make audit logger throw exception
        mock_audit_logger.log_event.side_effect = Exception("Audit logging failed")
        
        # Mock get_active_sessions
        with patch.object(session_manager, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit - should not raise exception
            await session_manager.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: Session was still terminated despite audit failure
        assert sessions[0].is_active == False
        assert sessions[0].revoked_at is not None
        
        # Verify: Database commit was still called
        mock_db.commit.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_enforce_concurrent_limit_no_audit_logger(self, mock_db, mock_redis):
        """Test: Enforcement works without audit logger"""
        # Create session manager without audit logger
        session_manager_no_audit = SessionManager(mock_db, mock_redis, audit_logger=None)
        
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock organization
        mock_org = Mock(spec=Organization)
        mock_org.id = org_id
        mock_org.plan_tier = "free"
        
        # Create 3 sessions
        sessions = [
            create_mock_session(user_id, org_id, last_activity_offset_minutes=i * 10)
            for i in range(3, 0, -1)
        ]
        
        # Mock database queries
        mock_db.query.return_value.filter.return_value.first.return_value = mock_org
        
        # Mock get_active_sessions
        with patch.object(session_manager_no_audit, 'get_active_sessions', new_callable=AsyncMock) as mock_get_sessions:
            mock_get_sessions.return_value = sessions
            
            # Execute enforce_concurrent_limit - should not raise exception
            await session_manager_no_audit.enforce_concurrent_limit(user_id, org_id)
        
        # Verify: Session was terminated
        assert sessions[0].is_active == False
        
        # Verify: Database commit was called
        mock_db.commit.assert_called_once()


if __name__ == "__main__":
    # Run tests with pytest
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
