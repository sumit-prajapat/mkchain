"""
Unit Tests for 2FA API Routes
Tests the FastAPI endpoints for TOTP-based two-factor authentication
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import Mock, patch, AsyncMock
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI
from routes.auth_2fa import router as auth_2fa_router
from database import get_db
from models import Base
from models_auth_security import UserTOTPSecret, UserBackupCode, AuditEvent
from middleware.auth_helper import get_current_user_id


# Test database setup
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_2fa.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    """Override database dependency for testing"""
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()


# Mock user authentication
TEST_USER_ID = str(uuid.uuid4())
TEST_ORG_ID = uuid.uuid4()

def override_get_current_user_id():
    """Override user authentication for testing"""
    return TEST_USER_ID


# Mount only the router under test. These tests exercise the routes; the auth
# middleware is covered in test_auth_flow_e2e.py. Importing main would also run
# create_all against DATABASE_URL at import time.
app = FastAPI()
app.include_router(auth_2fa_router)

# Apply overrides
app.dependency_overrides[get_db] = override_get_db
app.dependency_overrides[get_current_user_id] = override_get_current_user_id

client = TestClient(app)


@pytest.fixture(scope="function")
def db_session():
    """Create fresh database for each test"""
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    yield db
    db.close()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def mock_request_state():
    """Mock request state with organization_id"""
    with patch("routes.auth_2fa.get_org_id_from_request") as mock:
        mock.return_value = TEST_ORG_ID
        yield mock


class TestTOTPSetup:
    """Tests for POST /api/auth/2fa/setup endpoint"""
    
    @patch("routes.auth_2fa.TOTPService")
    def test_setup_2fa_success(self, mock_totp_service, mock_request_state):
        """Test successful 2FA setup"""
        # Mock TOTP service response
        mock_service_instance = Mock()
        mock_service_instance.setup_totp = AsyncMock(return_value={
            "secret": "JBSWY3DPEHPK3PXP",
            "qr_code_url": "data:image/png;base64,iVBORw0KGgo...",
            "backup_codes": ["abc12345", "def67890", "ghi34567"]
        })
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/setup")
        
        # Assert response
        assert response.status_code == 200
        data = response.json()
        assert "secret" in data
        assert "qr_code_url" in data
        assert "backup_codes" in data
        assert len(data["backup_codes"]) == 3
    
    @patch("routes.auth_2fa.TOTPService")
    def test_setup_2fa_already_enabled(self, mock_totp_service, mock_request_state):
        """Test setup fails when 2FA already enabled"""
        # Mock TOTP service to raise ValueError
        mock_service_instance = Mock()
        mock_service_instance.setup_totp = AsyncMock(
            side_effect=ValueError("2FA is already enabled for this user")
        )
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/setup")
        
        # Assert error response
        assert response.status_code == 400
        assert "already enabled" in response.json()["detail"]


class TestTOTPEnable:
    """Tests for POST /api/auth/2fa/enable endpoint"""
    
    @patch("routes.auth_2fa.TOTPService")
    def test_enable_2fa_success(self, mock_totp_service, mock_request_state):
        """Test successful 2FA enablement with valid code"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.enable_totp = AsyncMock(return_value=True)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/enable", json={"code": "123456"})
        
        # Assert response
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "enabled successfully" in data["message"]
    
    @patch("routes.auth_2fa.TOTPService")
    def test_enable_2fa_invalid_code(self, mock_totp_service, mock_request_state):
        """Test enablement fails with invalid code"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.enable_totp = AsyncMock(return_value=False)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/enable", json={"code": "999999"})
        
        # Assert error response
        assert response.status_code == 400
        assert "incorrect" in response.json()["detail"]
    
    def test_enable_2fa_invalid_code_format(self, mock_request_state):
        """Test validation rejects non-digit codes"""
        # Make request with non-digit code
        response = client.post("/api/auth/2fa/enable", json={"code": "abcdef"})
        
        # Assert validation error
        assert response.status_code == 422  # Validation error


class TestTOTPVerify:
    """Tests for POST /api/auth/2fa/verify endpoint"""
    
    @patch("routes.auth_2fa.TOTPService")
    def test_verify_totp_code_success(self, mock_totp_service, mock_request_state):
        """Test successful TOTP code verification"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.verify_totp_code = AsyncMock(return_value=True)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/verify", json={"code": "123456"})
        
        # Assert response
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
    
    @patch("routes.auth_2fa.TOTPService")
    def test_verify_backup_code_success(self, mock_totp_service, mock_request_state):
        """Test successful backup code verification"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.verify_backup_code = AsyncMock(return_value=True)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request with 8-character backup code
        response = client.post("/api/auth/2fa/verify", json={"code": "abc12345"})
        
        # Assert response
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
    
    @patch("routes.auth_2fa.TOTPService")
    def test_verify_code_failure(self, mock_totp_service, mock_request_state):
        """Test verification fails with invalid code"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.verify_totp_code = AsyncMock(return_value=False)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/verify", json={"code": "999999"})
        
        # Assert error response
        assert response.status_code == 400
        assert "incorrect" in response.json()["detail"]


class TestTOTPDisable:
    """Tests for POST /api/auth/2fa/disable endpoint"""
    
    @patch("routes.auth_2fa.TOTPService")
    def test_disable_2fa_success(self, mock_totp_service, mock_request_state):
        """Test successful 2FA disablement"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.check_2fa_status = AsyncMock(return_value=True)
        mock_service_instance.verify_totp_code = AsyncMock(return_value=True)
        mock_service_instance.disable_totp = AsyncMock(return_value=True)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/disable", json={"code": "123456"})
        
        # Assert response
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "disabled successfully" in data["message"]
    
    @patch("routes.auth_2fa.TOTPService")
    def test_disable_2fa_not_enabled(self, mock_totp_service, mock_request_state):
        """Test disable fails when 2FA is not enabled"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.check_2fa_status = AsyncMock(return_value=False)
        mock_service_instance.disable_totp = AsyncMock(return_value=False)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/disable", json={"code": "123456"})
        
        # Assert error response
        assert response.status_code == 400
        assert "not enabled" in response.json()["detail"]


class TestTOTPStatus:
    """Tests for GET /api/auth/2fa/status endpoint"""
    
    @patch("routes.auth_2fa.TOTPService")
    def test_get_status_enabled(self, mock_totp_service):
        """Test status returns enabled state"""
        # Mock TOTP service
        mock_record = Mock()
        mock_record.is_enabled = True
        mock_record.verified_at = datetime.now(timezone.utc)
        
        mock_service_instance = Mock()
        mock_service_instance.get_totp_record = AsyncMock(return_value=mock_record)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.get("/api/auth/2fa/status")
        
        # Assert response
        assert response.status_code == 200
        data = response.json()
        assert data["is_enabled"] is True
        assert "verified_at" in data
    
    @patch("routes.auth_2fa.TOTPService")
    def test_get_status_disabled(self, mock_totp_service):
        """Test status returns disabled state"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.get_totp_record = AsyncMock(return_value=None)
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.get("/api/auth/2fa/status")
        
        # Assert response
        assert response.status_code == 200
        data = response.json()
        assert data["is_enabled"] is False
        assert data["verified_at"] is None


class TestBackupCodesRegenerate:
    """Tests for POST /api/auth/2fa/backup-codes/regenerate endpoint"""
    
    @patch("routes.auth_2fa.TOTPService")
    def test_regenerate_backup_codes_success(self, mock_totp_service, mock_request_state):
        """Test successful backup code regeneration"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.regenerate_backup_codes = AsyncMock(
            return_value=["new1", "new2", "new3", "new4", "new5", "new6", "new7", "new8", "new9", "new10"]
        )
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/backup-codes/regenerate")
        
        # Assert response
        assert response.status_code == 200
        data = response.json()
        assert "backup_codes" in data
        assert len(data["backup_codes"]) == 10
    
    @patch("routes.auth_2fa.TOTPService")
    def test_regenerate_backup_codes_2fa_not_enabled(self, mock_totp_service, mock_request_state):
        """Test regeneration fails when 2FA not enabled"""
        # Mock TOTP service
        mock_service_instance = Mock()
        mock_service_instance.regenerate_backup_codes = AsyncMock(
            side_effect=ValueError("2FA must be enabled to regenerate backup codes")
        )
        mock_totp_service.return_value = mock_service_instance
        
        # Make request
        response = client.post("/api/auth/2fa/backup-codes/regenerate")
        
        # Assert error response
        assert response.status_code == 400
        assert "must be enabled" in response.json()["detail"]


# Run tests with: pytest tests/test_auth_2fa_routes.py -v
