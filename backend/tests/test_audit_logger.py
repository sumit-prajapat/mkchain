"""
Unit tests for AuditLogger service
Tests audit event logging, organization isolation, and non-blocking behavior
"""
import pytest
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session as SQLAlchemySession
from unittest.mock import Mock, patch

from models_auth_security import AuditEvent
from models import Base
from services.audit_logger import AuditLogger


@pytest.fixture
def db_session():
    """Create an in-memory SQLite database for testing"""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def audit_logger(db_session):
    """Create AuditLogger instance with test database session"""
    return AuditLogger(db=db_session)


@pytest.fixture
def sample_org_id():
    """Sample organization UUID"""
    return uuid4()


@pytest.fixture
def sample_user_id():
    """Sample user UUID"""
    return uuid4()


class TestAuditLoggerBasicLogging:
    """Test basic audit logging functionality"""
    
    @pytest.mark.asyncio
    async def test_log_event_creates_audit_record(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that log_event creates an audit record with all fields"""
        # Arrange
        event_type = AuditLogger.EVENT_LOGIN_SUCCESS
        event_category = AuditLogger.CATEGORY_AUTHENTICATION
        ip_address = "192.168.1.1"
        user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        metadata = {"device": "laptop", "location": "US"}
        
        # Act
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=event_type,
            event_category=event_category,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata=metadata,
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        # Assert
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        
        event = events[0]
        assert event.org_id == sample_org_id
        assert event.user_id == sample_user_id
        assert event.event_type == event_type
        assert event.event_category == event_category
        assert event.ip_address == ip_address
        assert event.user_agent == user_agent
        assert event.event_metadata == metadata
        assert event.result == AuditLogger.RESULT_SUCCESS
        assert event.severity == AuditLogger.SEVERITY_INFO
        assert event.created_at is not None
    
    @pytest.mark.asyncio
    async def test_log_event_with_defaults(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that log_event uses default values for optional parameters"""
        # Act
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_ATTEMPT,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="10.0.0.1"
        )
        
        # Assert
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        
        event = events[0]
        assert event.user_agent is None
        assert event.event_metadata == {}
        assert event.result == AuditLogger.RESULT_SUCCESS
        assert event.severity == AuditLogger.SEVERITY_INFO
    
    @pytest.mark.asyncio
    async def test_log_event_with_null_user_id(self, audit_logger, db_session, sample_org_id):
        """Test that log_event accepts null user_id for system events"""
        # Act
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=None,
            event_type="system_maintenance",
            event_category="configuration",
            ip_address="127.0.0.1"
        )
        
        # Assert
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        assert events[0].user_id is None
    
    def test_log_event_sync_creates_audit_record(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test synchronous logging method"""
        # Act
        audit_logger.log_event_sync(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_PASSWORD_CHANGED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.100"
        )
        
        # Assert
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        assert events[0].event_type == AuditLogger.EVENT_PASSWORD_CHANGED


class TestAuditLoggerEventTypes:
    """Test different event types are logged correctly"""
    
    @pytest.mark.asyncio
    async def test_log_authentication_events(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging various authentication events"""
        auth_events = [
            AuditLogger.EVENT_LOGIN_ATTEMPT,
            AuditLogger.EVENT_LOGIN_SUCCESS,
            AuditLogger.EVENT_LOGIN_FAILURE,
            AuditLogger.EVENT_LOGOUT,
        ]
        
        for event_type in auth_events:
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=event_type,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1"
            )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == len(auth_events)
        logged_types = [e.event_type for e in events]
        assert set(logged_types) == set(auth_events)
    
    @pytest.mark.asyncio
    async def test_log_2fa_events(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging 2FA-related events"""
        tfa_events = [
            AuditLogger.EVENT_2FA_ENABLED,
            AuditLogger.EVENT_2FA_DISABLED,
            AuditLogger.EVENT_2FA_VERIFY_SUCCESS,
            AuditLogger.EVENT_2FA_VERIFY_FAILURE,
        ]
        
        for event_type in tfa_events:
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=event_type,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1"
            )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == len(tfa_events)
    
    @pytest.mark.asyncio
    async def test_log_api_key_events(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging API key events"""
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_API_KEY_CREATED,
            event_category=AuditLogger.CATEGORY_API_KEY,
            ip_address="192.168.1.1",
            metadata={"key_name": "Production API Key", "scope": "read_only"}
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_API_KEY_REVOKED,
            event_category=AuditLogger.CATEGORY_API_KEY,
            ip_address="192.168.1.1",
            metadata={"key_name": "Production API Key"}
        )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 2
        assert events[0].event_category == AuditLogger.CATEGORY_API_KEY
        assert events[1].event_category == AuditLogger.CATEGORY_API_KEY
    
    @pytest.mark.asyncio
    async def test_log_session_events(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging session management events"""
        session_events = [
            AuditLogger.EVENT_SESSION_CREATED,
            AuditLogger.EVENT_SESSION_REVOKED,
            AuditLogger.EVENT_SESSION_EXPIRED,
        ]
        
        for event_type in session_events:
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=event_type,
                event_category=AuditLogger.CATEGORY_SESSION,
                ip_address="192.168.1.1"
            )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == len(session_events)


class TestAuditLoggerSeverityAndResult:
    """Test different severity levels and result types"""
    
    @pytest.mark.asyncio
    async def test_log_event_with_different_severities(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging events with different severity levels"""
        severities = [
            AuditLogger.SEVERITY_INFO,
            AuditLogger.SEVERITY_WARNING,
            AuditLogger.SEVERITY_CRITICAL,
        ]
        
        for severity in severities:
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_ATTEMPT,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1",
                severity=severity
            )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 3
        logged_severities = [e.severity for e in events]
        assert set(logged_severities) == set(severities)
    
    @pytest.mark.asyncio
    async def test_log_event_with_different_results(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging events with different result types"""
        results = [
            AuditLogger.RESULT_SUCCESS,
            AuditLogger.RESULT_FAILURE,
            AuditLogger.RESULT_BLOCKED,
        ]
        
        for result in results:
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_ATTEMPT,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1",
                result=result
            )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 3
        logged_results = [e.result for e in events]
        assert set(logged_results) == set(results)
    
    @pytest.mark.asyncio
    async def test_log_critical_security_event(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging critical security events like IP blocks"""
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_IP_BLOCKED,
            event_category=AuditLogger.CATEGORY_AUTHORIZATION,
            ip_address="192.168.99.99",
            result=AuditLogger.RESULT_BLOCKED,
            severity=AuditLogger.SEVERITY_CRITICAL,
            metadata={"reason": "IP not in whitelist"}
        )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        assert events[0].severity == AuditLogger.SEVERITY_CRITICAL
        assert events[0].result == AuditLogger.RESULT_BLOCKED


class TestAuditLoggerOrganizationIsolation:
    """Test organization-level isolation of audit logs"""
    
    @pytest.mark.asyncio
    async def test_multiple_organizations_isolation(self, audit_logger, db_session):
        """Test that audit events are isolated by organization"""
        org1_id = uuid4()
        org2_id = uuid4()
        user1_id = uuid4()
        user2_id = uuid4()
        
        # Log events for org1
        await audit_logger.log_event(
            org_id=org1_id,
            user_id=user1_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        # Log events for org2
        await audit_logger.log_event(
            org_id=org2_id,
            user_id=user2_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.2.1"
        )
        
        # Verify isolation
        org1_events = db_session.query(AuditEvent).filter(AuditEvent.org_id == org1_id).all()
        org2_events = db_session.query(AuditEvent).filter(AuditEvent.org_id == org2_id).all()
        
        assert len(org1_events) == 1
        assert len(org2_events) == 1
        assert org1_events[0].org_id == org1_id
        assert org2_events[0].org_id == org2_id


class TestAuditLoggerNonBlockingBehavior:
    """Test that audit logging failures don't block main request flow"""
    
    @pytest.mark.asyncio
    async def test_log_event_handles_database_errors_gracefully(self, audit_logger, sample_org_id, sample_user_id):
        """Test that database errors are caught and don't raise exceptions"""
        # Mock the database session to raise an exception
        audit_logger.db.add = Mock(side_effect=Exception("Database connection failed"))
        
        # This should not raise an exception
        try:
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1"
            )
            # If we reach here, the exception was caught successfully
            assert True
        except Exception:
            pytest.fail("log_event should not raise exceptions")
    
    @pytest.mark.asyncio
    async def test_log_event_calls_rollback_on_error(self, audit_logger, sample_org_id, sample_user_id):
        """Test that rollback is called when an error occurs"""
        # Mock the database session
        audit_logger.db.add = Mock(side_effect=Exception("Test error"))
        audit_logger.db.rollback = Mock()
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        # Verify rollback was called
        audit_logger.db.rollback.assert_called_once()
    
    def test_log_event_sync_handles_errors_gracefully(self, audit_logger, sample_org_id, sample_user_id):
        """Test that synchronous logging also handles errors gracefully"""
        audit_logger.db.add = Mock(side_effect=Exception("Database error"))
        
        try:
            audit_logger.log_event_sync(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1"
            )
            assert True
        except Exception:
            pytest.fail("log_event_sync should not raise exceptions")


class TestAuditLoggerMetadata:
    """Test metadata storage and retrieval"""
    
    @pytest.mark.asyncio
    async def test_log_event_with_complex_metadata(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that complex metadata is stored correctly in JSONB"""
        metadata = {
            "action": "password_changed",
            "old_password_strength": "strong",
            "new_password_strength": "very_strong",
            "breach_check_passed": True,
            "password_reuse_check": False,
            "nested": {
                "complexity_score": 85,
                "requirements_met": ["uppercase", "lowercase", "number", "special"]
            }
        }
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_PASSWORD_CHANGED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            metadata=metadata
        )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        assert events[0].event_metadata == metadata
        assert events[0].event_metadata["nested"]["complexity_score"] == 85
    
    @pytest.mark.asyncio
    async def test_log_event_with_empty_metadata(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that empty metadata defaults to empty dict"""
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGOUT,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            metadata=None
        )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        assert events[0].event_metadata == {}


class TestAuditLoggerIPAddresses:
    """Test IP address handling (IPv4 and IPv6)"""
    
    @pytest.mark.asyncio
    async def test_log_event_with_ipv4_address(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging with IPv4 address"""
        ipv4 = "192.168.1.1"
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=ipv4
        )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        assert events[0].ip_address == ipv4
    
    @pytest.mark.asyncio
    async def test_log_event_with_ipv6_address(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test logging with IPv6 address"""
        ipv6 = "2001:0db8:85a3:0000:0000:8a2e:0370:7334"
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=ipv6
        )
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        assert events[0].ip_address == ipv6


class TestAuditLoggerTimestamps:
    """Test timestamp handling"""
    
    @pytest.mark.asyncio
    async def test_log_event_sets_created_at(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that created_at timestamp is set"""
        before = datetime.now(timezone.utc)
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        after = datetime.now(timezone.utc)
        
        events = db_session.query(AuditEvent).all()
        assert len(events) == 1
        assert before <= events[0].created_at <= after
    
    @pytest.mark.asyncio
    async def test_log_multiple_events_ordered_by_time(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that multiple events are ordered by creation time"""
        # Log multiple events
        for i in range(3):
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_ATTEMPT,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1",
                metadata={"attempt": i + 1}
            )
        
        events = db_session.query(AuditEvent).order_by(AuditEvent.created_at).all()
        assert len(events) == 3
        
        # Verify order
        for i in range(len(events) - 1):
            assert events[i].created_at <= events[i + 1].created_at


if __name__ == "__main__":
    pytest.main([__file__, "-v"])



class TestAuditLoggerQueryFiltering:
    """Test audit log querying with various filters"""
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_no_filters(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test querying all logs without filters"""
        from services.audit_logger import AuditLogFilters
        
        # Create test events
        for i in range(5):
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1"
            )
        
        # Query without filters
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=AuditLogFilters(),
            page=1,
            page_size=50
        )
        
        assert result.total_count == 5
        assert len(result.logs) == 5
        assert result.page == 1
        assert result.page_size == 50
        assert result.total_pages == 1
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_filter_by_event_type(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test filtering by event type"""
        from services.audit_logger import AuditLogFilters
        
        # Create different event types
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_PASSWORD_CHANGED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        # Query for login_success only
        filters = AuditLogFilters(event_type=AuditLogger.EVENT_LOGIN_SUCCESS)
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=filters,
            page=1,
            page_size=50
        )
        
        assert result.total_count == 2
        assert all(log.event_type == AuditLogger.EVENT_LOGIN_SUCCESS for log in result.logs)
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_filter_by_user(self, audit_logger, db_session, sample_org_id):
        """Test filtering by user_id"""
        from services.audit_logger import AuditLogFilters
        
        user1_id = uuid4()
        user2_id = uuid4()
        
        # Create events for different users
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=user1_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=user2_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=user1_id,
            event_type=AuditLogger.EVENT_LOGOUT,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        # Query for user1 only
        filters = AuditLogFilters(user_id=user1_id)
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=filters,
            page=1,
            page_size=50
        )
        
        assert result.total_count == 2
        assert all(log.user_id == user1_id for log in result.logs)
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_filter_by_date_range(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test filtering by date range"""
        from services.audit_logger import AuditLogFilters
        
        # Create events at different times (simulated with manual created_at)
        now = datetime.now(timezone.utc)
        old_date = now - timedelta(days=10)
        recent_date = now - timedelta(days=2)
        
        # Manually create events with specific timestamps
        old_event = AuditEvent(
            id=uuid4(),
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO,
            created_at=old_date
        )
        
        recent_event = AuditEvent(
            id=uuid4(),
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO,
            created_at=recent_date
        )
        
        db_session.add(old_event)
        db_session.add(recent_event)
        db_session.commit()
        
        # Query for events in last 5 days
        start_date = now - timedelta(days=5)
        filters = AuditLogFilters(start_date=start_date)
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=filters,
            page=1,
            page_size=50
        )
        
        assert result.total_count == 1
        assert result.logs[0].created_at >= start_date
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_filter_by_ip_address(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test filtering by IP address"""
        from services.audit_logger import AuditLogFilters
        
        # Create events from different IPs
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="10.0.0.1"
        )
        
        # Query for specific IP
        filters = AuditLogFilters(ip_address="192.168.1.1")
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=filters,
            page=1,
            page_size=50
        )
        
        assert result.total_count == 1
        assert all(log.ip_address == "192.168.1.1" for log in result.logs)
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_filter_by_result(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test filtering by result status"""
        from services.audit_logger import AuditLogFilters
        
        # Create events with different results
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_ATTEMPT,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_ATTEMPT,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_FAILURE
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_IP_BLOCKED,
            event_category=AuditLogger.CATEGORY_AUTHORIZATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_BLOCKED
        )
        
        # Query for failures only
        filters = AuditLogFilters(result=AuditLogger.RESULT_FAILURE)
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=filters,
            page=1,
            page_size=50
        )
        
        assert result.total_count == 1
        assert all(log.result == AuditLogger.RESULT_FAILURE for log in result.logs)
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_filter_by_severity(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test filtering by severity level"""
        from services.audit_logger import AuditLogFilters
        
        # Create events with different severities
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            severity=AuditLogger.SEVERITY_INFO
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_IP_BLOCKED,
            event_category=AuditLogger.CATEGORY_AUTHORIZATION,
            ip_address="192.168.1.1",
            severity=AuditLogger.SEVERITY_CRITICAL
        )
        
        # Query for critical events only
        filters = AuditLogFilters(severity=AuditLogger.SEVERITY_CRITICAL)
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=filters,
            page=1,
            page_size=50
        )
        
        assert result.total_count == 1
        assert all(log.severity == AuditLogger.SEVERITY_CRITICAL for log in result.logs)
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_multiple_filters(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test combining multiple filters"""
        from services.audit_logger import AuditLogFilters
        
        # Create various events
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_FAILURE,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_FAILURE,
            severity=AuditLogger.SEVERITY_WARNING
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS
        )
        
        # Query with multiple filters
        filters = AuditLogFilters(
            event_type=AuditLogger.EVENT_LOGIN_FAILURE,
            result=AuditLogger.RESULT_FAILURE,
            severity=AuditLogger.SEVERITY_WARNING
        )
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=filters,
            page=1,
            page_size=50
        )
        
        assert result.total_count == 1
        log = result.logs[0]
        assert log.event_type == AuditLogger.EVENT_LOGIN_FAILURE
        assert log.result == AuditLogger.RESULT_FAILURE
        assert log.severity == AuditLogger.SEVERITY_WARNING
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_organization_isolation(self, audit_logger, db_session):
        """Test that queries enforce organization isolation"""
        from services.audit_logger import AuditLogFilters
        
        org1_id = uuid4()
        org2_id = uuid4()
        user_id = uuid4()
        
        # Create events for different organizations
        await audit_logger.log_event(
            org_id=org1_id,
            user_id=user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        await audit_logger.log_event(
            org_id=org2_id,
            user_id=user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        # Query org1 should only see org1 logs
        result = await audit_logger.query_audit_logs(
            org_id=org1_id,
            filters=AuditLogFilters(),
            page=1,
            page_size=50
        )
        
        assert result.total_count == 1
        assert all(log.org_id == org1_id for log in result.logs)


class TestAuditLoggerPagination:
    """Test pagination functionality"""
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_pagination(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test pagination of query results"""
        from services.audit_logger import AuditLogFilters
        
        # Create 25 events
        for i in range(25):
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1"
            )
        
        # Get first page (10 items)
        result_page1 = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=AuditLogFilters(),
            page=1,
            page_size=10
        )
        
        assert result_page1.total_count == 25
        assert len(result_page1.logs) == 10
        assert result_page1.page == 1
        assert result_page1.total_pages == 3
        
        # Get second page
        result_page2 = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=AuditLogFilters(),
            page=2,
            page_size=10
        )
        
        assert result_page2.total_count == 25
        assert len(result_page2.logs) == 10
        assert result_page2.page == 2
        
        # Get third page (only 5 items)
        result_page3 = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=AuditLogFilters(),
            page=3,
            page_size=10
        )
        
        assert result_page3.total_count == 25
        assert len(result_page3.logs) == 5
        assert result_page3.page == 3
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_max_page_size(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that page size is capped at 100"""
        from services.audit_logger import AuditLogFilters
        
        # Create 150 events
        for i in range(150):
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1"
            )
        
        # Request 200 items but should be capped at 100
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=AuditLogFilters(),
            page=1,
            page_size=200
        )
        
        assert result.total_count == 150
        assert len(result.logs) == 100
        assert result.page_size == 100
        assert result.total_pages == 2
    
    @pytest.mark.asyncio
    async def test_query_audit_logs_ordered_by_time(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that results are ordered by created_at descending (newest first)"""
        from services.audit_logger import AuditLogFilters
        
        # Create events
        for i in range(5):
            await audit_logger.log_event(
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1"
            )
        
        result = await audit_logger.query_audit_logs(
            org_id=sample_org_id,
            filters=AuditLogFilters(),
            page=1,
            page_size=50
        )
        
        # Verify descending order (newest first)
        for i in range(len(result.logs) - 1):
            assert result.logs[i].created_at >= result.logs[i + 1].created_at


class TestAuditLoggerCSVExport:
    """Test CSV export functionality"""
    
    @pytest.mark.asyncio
    async def test_export_audit_logs_csv_format(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that CSV export includes all required fields"""
        from services.audit_logger import AuditLogFilters
        
        # Create test event
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            metadata={"device": "laptop"},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        # Export to CSV
        csv_bytes = await audit_logger.export_audit_logs(
            org_id=sample_org_id,
            filters=AuditLogFilters(),
            format="csv"
        )
        
        # Parse CSV
        csv_content = csv_bytes.decode('utf-8')
        lines = csv_content.strip().split('\n')
        
        # Check header
        header = lines[0]
        assert 'id' in header
        assert 'timestamp' in header
        assert 'event_type' in header
        assert 'event_category' in header
        assert 'user_id' in header
        assert 'ip_address' in header
        assert 'user_agent' in header
        assert 'result' in header
        assert 'severity' in header
        assert 'metadata' in header
        
        # Check data row
        assert len(lines) == 2  # Header + 1 data row
        data_row = lines[1]
        assert str(sample_user_id) in data_row
        assert '192.168.1.1' in data_row
        assert 'login_success' in data_row
    
    @pytest.mark.asyncio
    async def test_export_audit_logs_with_filters(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that CSV export respects filters"""
        from services.audit_logger import AuditLogFilters
        
        # Create different events
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_PASSWORD_CHANGED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        # Export only login_success events
        filters = AuditLogFilters(event_type=AuditLogger.EVENT_LOGIN_SUCCESS)
        csv_bytes = await audit_logger.export_audit_logs(
            org_id=sample_org_id,
            filters=filters,
            format="csv"
        )
        
        csv_content = csv_bytes.decode('utf-8')
        lines = csv_content.strip().split('\n')
        
        # Should have header + 1 data row (only login_success)
        assert len(lines) == 2
        assert 'login_success' in lines[1]
        assert 'password_changed' not in csv_content
    
    @pytest.mark.asyncio
    async def test_export_audit_logs_organization_isolation(self, audit_logger, db_session):
        """Test that CSV export enforces organization isolation"""
        from services.audit_logger import AuditLogFilters
        
        org1_id = uuid4()
        org2_id = uuid4()
        user_id = uuid4()
        
        # Create events for different organizations
        await audit_logger.log_event(
            org_id=org1_id,
            user_id=user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1"
        )
        
        await audit_logger.log_event(
            org_id=org2_id,
            user_id=user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.2.1"
        )
        
        # Export org1 logs
        csv_bytes = await audit_logger.export_audit_logs(
            org_id=org1_id,
            filters=AuditLogFilters(),
            format="csv"
        )
        
        csv_content = csv_bytes.decode('utf-8')
        lines = csv_content.strip().split('\n')
        
        # Should only have org1 log
        assert len(lines) == 2  # Header + 1 row
        assert '192.168.1.1' in csv_content
        assert '192.168.2.1' not in csv_content
    
    @pytest.mark.asyncio
    async def test_export_audit_logs_with_null_fields(self, audit_logger, db_session, sample_org_id):
        """Test CSV export handles null fields correctly"""
        from services.audit_logger import AuditLogFilters
        
        # Create event with null user_id and user_agent
        await audit_logger.log_event(
            org_id=sample_org_id,
            user_id=None,
            event_type="system_event",
            event_category=AuditLogger.CATEGORY_CONFIGURATION,
            ip_address="127.0.0.1",
            user_agent=None
        )
        
        # Export to CSV
        csv_bytes = await audit_logger.export_audit_logs(
            org_id=sample_org_id,
            filters=AuditLogFilters(),
            format="csv"
        )
        
        csv_content = csv_bytes.decode('utf-8')
        lines = csv_content.strip().split('\n')
        
        # Should handle nulls gracefully
        assert len(lines) == 2
        # CSV should have empty strings for null fields, not crash
        assert 'system_event' in lines[1]


class TestAuditLoggerRetentionCleanup:
    """Test retention cleanup functionality"""
    
    @pytest.mark.asyncio
    async def test_cleanup_old_logs_removes_expired_logs(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that cleanup removes logs older than retention period"""
        # Create old event (100 days ago)
        old_date = datetime.now(timezone.utc) - timedelta(days=100)
        old_event = AuditEvent(
            id=uuid4(),
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO,
            created_at=old_date
        )
        
        # Create recent event (10 days ago)
        recent_date = datetime.now(timezone.utc) - timedelta(days=10)
        recent_event = AuditEvent(
            id=uuid4(),
            org_id=sample_org_id,
            user_id=sample_user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO,
            created_at=recent_date
        )
        
        db_session.add(old_event)
        db_session.add(recent_event)
        db_session.commit()
        
        # Run cleanup (default 90 days for free/pro)
        deleted_count = await audit_logger.cleanup_old_logs(org_id=sample_org_id)
        
        # Old event should be deleted, recent should remain
        assert deleted_count == 1
        
        remaining_events = db_session.query(AuditEvent).filter(
            AuditEvent.org_id == sample_org_id
        ).all()
        assert len(remaining_events) == 1
        assert remaining_events[0].id == recent_event.id
    
    @pytest.mark.asyncio
    async def test_cleanup_old_logs_keeps_recent_logs(self, audit_logger, db_session, sample_org_id, sample_user_id):
        """Test that cleanup preserves logs within retention period"""
        # Create events within retention period
        for days_ago in [10, 30, 60, 85]:
            date = datetime.now(timezone.utc) - timedelta(days=days_ago)
            event = AuditEvent(
                id=uuid4(),
                org_id=sample_org_id,
                user_id=sample_user_id,
                event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1",
                result=AuditLogger.RESULT_SUCCESS,
                severity=AuditLogger.SEVERITY_INFO,
                created_at=date
            )
            db_session.add(event)
        
        db_session.commit()
        
        # Run cleanup
        deleted_count = await audit_logger.cleanup_old_logs(org_id=sample_org_id)
        
        # No events should be deleted (all within 90 days)
        assert deleted_count == 0
        
        remaining_events = db_session.query(AuditEvent).filter(
            AuditEvent.org_id == sample_org_id
        ).all()
        assert len(remaining_events) == 4
    
    @pytest.mark.asyncio
    async def test_cleanup_old_logs_organization_isolation(self, audit_logger, db_session):
        """Test that cleanup only removes logs from specified organization"""
        org1_id = uuid4()
        org2_id = uuid4()
        user_id = uuid4()
        
        # Create old events for both organizations
        old_date = datetime.now(timezone.utc) - timedelta(days=100)
        
        org1_event = AuditEvent(
            id=uuid4(),
            org_id=org1_id,
            user_id=user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO,
            created_at=old_date
        )
        
        org2_event = AuditEvent(
            id=uuid4(),
            org_id=org2_id,
            user_id=user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.2.1",
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO,
            created_at=old_date
        )
        
        db_session.add(org1_event)
        db_session.add(org2_event)
        db_session.commit()
        
        # Cleanup only org1
        deleted_count = await audit_logger.cleanup_old_logs(org_id=org1_id)
        
        assert deleted_count == 1
        
        # org2 event should still exist
        org2_events = db_session.query(AuditEvent).filter(
            AuditEvent.org_id == org2_id
        ).all()
        assert len(org2_events) == 1
        
        # org1 event should be gone
        org1_events = db_session.query(AuditEvent).filter(
            AuditEvent.org_id == org1_id
        ).all()
        assert len(org1_events) == 0
    
    @pytest.mark.asyncio
    async def test_cleanup_old_logs_all_organizations(self, audit_logger, db_session):
        """Test that cleanup without org_id cleans all organizations"""
        org1_id = uuid4()
        org2_id = uuid4()
        user_id = uuid4()
        
        # Create old events for both organizations
        old_date = datetime.now(timezone.utc) - timedelta(days=100)
        
        for org_id in [org1_id, org2_id]:
            event = AuditEvent(
                id=uuid4(),
                org_id=org_id,
                user_id=user_id,
                event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address="192.168.1.1",
                result=AuditLogger.RESULT_SUCCESS,
                severity=AuditLogger.SEVERITY_INFO,
                created_at=old_date
            )
            db_session.add(event)
        
        db_session.commit()
        
        # Cleanup all organizations
        deleted_count = await audit_logger.cleanup_old_logs()
        
        # Both old events should be deleted
        assert deleted_count == 2
        
        remaining_events = db_session.query(AuditEvent).all()
        assert len(remaining_events) == 0
    
    @pytest.mark.asyncio
    async def test_cleanup_respects_retention_period_by_tier(self, audit_logger, db_session):
        """Test that cleanup uses different retention periods based on subscription tier"""
        # This test would require mocking the subscription query
        # For now, we test the default behavior
        from unittest.mock import AsyncMock, patch
        
        org_id = uuid4()
        user_id = uuid4()
        
        # Create event 200 days old (would be kept for enterprise, deleted for free/pro)
        old_date = datetime.now(timezone.utc) - timedelta(days=200)
        old_event = AuditEvent(
            id=uuid4(),
            org_id=org_id,
            user_id=user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO,
            created_at=old_date
        )
        
        db_session.add(old_event)
        db_session.commit()
        
        # Mock _get_retention_days to return 90 days (free/pro tier)
        with patch.object(audit_logger, '_get_retention_days', new_callable=AsyncMock) as mock_retention:
            mock_retention.return_value = 90
            
            deleted_count = await audit_logger.cleanup_old_logs(org_id=org_id)
            
            # Event should be deleted (200 days > 90 days)
            assert deleted_count == 1
        
        # Add another old event
        old_event2 = AuditEvent(
            id=uuid4(),
            org_id=org_id,
            user_id=user_id,
            event_type=AuditLogger.EVENT_LOGIN_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address="192.168.1.1",
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO,
            created_at=old_date
        )
        db_session.add(old_event2)
        db_session.commit()
        
        # Mock _get_retention_days to return 365 days (enterprise tier)
        with patch.object(audit_logger, '_get_retention_days', new_callable=AsyncMock) as mock_retention:
            mock_retention.return_value = 365
            
            deleted_count = await audit_logger.cleanup_old_logs(org_id=org_id)
            
            # Event should NOT be deleted (200 days < 365 days)
            assert deleted_count == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
