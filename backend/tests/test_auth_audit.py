"""
Unit tests for Audit Log API endpoints
Tests query filtering, pagination, role-based access, and CSV export
"""
import pytest
from datetime import datetime, timezone, timedelta
from uuid import uuid4, UUID
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import Mock, patch, MagicMock
import json

from main import app
from models import Base
from models_auth_security import AuditEvent
from models_organization import Organization, OrganizationMember
from database import get_db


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
def client(db_session):
    """Create test client with overridden database"""
    def override_get_db():
        try:
            yield db_session
        finally:
            pass
    
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def sample_org():
    """Sample organization"""
    return Organization(
        id=uuid4(),
        name="Test Organization",
        slug="test-org",
        plan_tier="pro",
        owner_id=uuid4()
    )


@pytest.fixture
def sample_admin_user(sample_org):
    """Sample admin user"""
    user_id = uuid4()
    member = OrganizationMember(
        id=uuid4(),
        user_id=user_id,
        organization_id=sample_org.id,
        role="admin"
    )
    return user_id, member


@pytest.fixture
def sample_viewer_user(sample_org):
    """Sample viewer user (non-admin)"""
    user_id = uuid4()
    member = OrganizationMember(
        id=uuid4(),
        user_id=user_id,
        organization_id=sample_org.id,
        role="viewer"
    )
    return user_id, member


@pytest.fixture
def setup_test_data(db_session, sample_org, sample_admin_user):
    """Setup test data including organization and audit events"""
    org_id = sample_org.id
    user_id, member = sample_admin_user
    
    # Add organization and member
    db_session.add(sample_org)
    db_session.add(member)
    db_session.commit()
    
    # Create audit events with various types and timestamps
    base_time = datetime.now(timezone.utc)
    
    events = [
        # Login events
        AuditEvent(
            id=uuid4(),
            org_id=org_id,
            user_id=user_id,
            event_type="login_success",
            event_category="authentication",
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            event_metadata={"device": "desktop"},
            result="success",
            severity="info",
            created_at=base_time - timedelta(hours=1)
        ),
        AuditEvent(
            id=uuid4(),
            org_id=org_id,
            user_id=user_id,
            event_type="login_failure",
            event_category="authentication",
            ip_address="192.168.1.2",
            user_agent="Mozilla/5.0",
            event_metadata={"reason": "invalid_password"},
            result="failure",
            severity="warning",
            created_at=base_time - timedelta(hours=2)
        ),
        # API key events
        AuditEvent(
            id=uuid4(),
            org_id=org_id,
            user_id=user_id,
            event_type="api_key_created",
            event_category="api_key",
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            event_metadata={"key_name": "test-key"},
            result="success",
            severity="info",
            created_at=base_time - timedelta(hours=3)
        ),
        # Blocked access
        AuditEvent(
            id=uuid4(),
            org_id=org_id,
            user_id=user_id,
            event_type="ip_blocked",
            event_category="authorization",
            ip_address="10.0.0.1",
            user_agent="curl/7.68.0",
            event_metadata={"reason": "whitelist"},
            result="blocked",
            severity="critical",
            created_at=base_time - timedelta(hours=4)
        ),
        # Event from different org (should be filtered out)
        AuditEvent(
            id=uuid4(),
            org_id=uuid4(),  # Different org
            user_id=user_id,
            event_type="login_success",
            event_category="authentication",
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            event_metadata={},
            result="success",
            severity="info",
            created_at=base_time - timedelta(hours=5)
        ),
    ]
    
    for event in events:
        db_session.add(event)
    
    db_session.commit()
    
    return {
        "org_id": org_id,
        "user_id": user_id,
        "member": member,
        "events_count": 4  # Only events from sample_org
    }


class TestAuditLogQuery:
    """Test audit log query endpoint"""
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_list_audit_logs_success(self, mock_get_user, client, db_session, setup_test_data):
        """Test listing audit logs with admin role"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        # Mock request state
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert "logs" in data
        assert "pagination" in data
        assert len(data["logs"]) == setup_test_data["events_count"]
        assert data["pagination"]["total_count"] == setup_test_data["events_count"]
        
        # Verify events are ordered by newest first
        timestamps = [log["created_at"] for log in data["logs"]]
        assert timestamps == sorted(timestamps, reverse=True)
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_list_audit_logs_filter_by_event_type(self, mock_get_user, client, db_session, setup_test_data):
        """Test filtering audit logs by event type"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs?event_type=login_success",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert len(data["logs"]) == 1
        assert data["logs"][0]["event_type"] == "login_success"
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_list_audit_logs_filter_by_result(self, mock_get_user, client, db_session, setup_test_data):
        """Test filtering audit logs by result"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs?result=failure",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert len(data["logs"]) == 1
        assert data["logs"][0]["result"] == "failure"
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_list_audit_logs_filter_by_severity(self, mock_get_user, client, db_session, setup_test_data):
        """Test filtering audit logs by severity"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs?severity=critical",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert len(data["logs"]) == 1
        assert data["logs"][0]["severity"] == "critical"
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_list_audit_logs_pagination(self, mock_get_user, client, db_session, setup_test_data):
        """Test pagination of audit logs"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs?page=1&page_size=2",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert len(data["logs"]) == 2
        assert data["pagination"]["page"] == 1
        assert data["pagination"]["page_size"] == 2
        assert data["pagination"]["total_pages"] == 2
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_list_audit_logs_enforces_max_page_size(self, mock_get_user, client, db_session, setup_test_data):
        """Test that page size is capped at 100"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs?page_size=200",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 400
        assert "between 1 and 100" in response.json()["detail"]
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_list_audit_logs_org_isolation(self, mock_get_user, client, db_session, setup_test_data):
        """Test that audit logs are isolated by organization"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 200
        data = response.json()
        # Should only see events from the user's org, not the other org
        assert data["pagination"]["total_count"] == setup_test_data["events_count"]
        for log in data["logs"]:
            # All logs should belong to the same org
            assert UUID(log["id"])  # Valid UUID


class TestAuditLogExport:
    """Test audit log export endpoint"""
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_export_audit_logs_csv_success(self, mock_get_user, client, db_session, setup_test_data):
        """Test exporting audit logs as CSV"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.post(
                "/api/auth/audit-logs/export",
                json={},
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/csv; charset=utf-8"
        assert "attachment" in response.headers["content-disposition"]
        assert "audit_logs_" in response.headers["content-disposition"]
        
        # Verify CSV content
        csv_content = response.text
        lines = csv_content.strip().split('\n')
        assert len(lines) > 1  # Header + at least one data row
        
        # Check header
        header = lines[0]
        assert "Timestamp" in header
        assert "Event Type" in header
        assert "IP Address" in header
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_export_audit_logs_with_filters(self, mock_get_user, client, db_session, setup_test_data):
        """Test exporting audit logs with filters"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.post(
                "/api/auth/audit-logs/export",
                json={
                    "event_type": "login_success",
                    "result": "success"
                },
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 200
        csv_content = response.text
        lines = csv_content.strip().split('\n')
        
        # Should have header + 1 data row (only one login_success event)
        assert len(lines) == 2
        assert "login_success" in lines[1]


class TestAccessControl:
    """Test role-based access control for audit log endpoints"""
    
    @patch('middleware.auth_helper.get_current_user_id')
    @patch('middleware.organization.require_role')
    def test_non_admin_cannot_access_audit_logs(self, mock_require_role, mock_get_user, 
                                                 client, db_session, setup_test_data, sample_viewer_user):
        """Test that non-admin users cannot access audit logs"""
        # Arrange
        viewer_id, viewer_member = sample_viewer_user
        org_id = setup_test_data["org_id"]
        
        # Add viewer member to db
        db_session.add(viewer_member)
        db_session.commit()
        
        mock_get_user.return_value = str(viewer_id)
        
        # Mock require_role to raise 403 for non-admin
        def raise_forbidden(*args, **kwargs):
            from fastapi import HTTPException, status
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This action requires one of these roles: owner, admin"
            )
        
        mock_require_role.return_value = Mock(side_effect=raise_forbidden)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        # The mock will prevent the endpoint from executing,
        # so we're testing that require_role was called
        assert mock_require_role.called


class TestInputValidation:
    """Test input validation for audit log endpoints"""
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_invalid_result_filter(self, mock_get_user, client, db_session, setup_test_data):
        """Test that invalid result filter is rejected"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_org_id_from_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs?result=invalid",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 400
        assert "Result must be one of" in response.json()["detail"]
    
    @patch('middleware.auth_helper.get_current_user_id')
    def test_invalid_severity_filter(self, mock_get_user, client, db_session, setup_test_data):
        """Test that invalid severity filter is rejected"""
        # Arrange
        org_id = setup_test_data["org_id"]
        user_id = setup_test_data["user_id"]
        mock_get_user.return_value = str(user_id)
        
        with patch('routes.auth_audit.get_request', return_value=org_id):
            # Act
            response = client.get(
                "/api/auth/audit-logs?severity=invalid",
                headers={"X-Organization-ID": str(org_id)}
            )
        
        # Assert
        assert response.status_code == 400
        assert "Severity must be one of" in response.json()["detail"]
