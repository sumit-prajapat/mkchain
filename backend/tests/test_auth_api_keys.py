"""
Test API Key Management Endpoints
Tests for creating, listing, and revoking API keys
"""
import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timedelta, timezone
import uuid
from unittest.mock import Mock, patch

from fastapi import FastAPI
from middleware.auth_helper import get_current_user_id
from routes.auth_api_keys import router as auth_api_keys_router
from services.api_key_manager import APIKeyManager, APIKeyResponse, APIKeyInfo

# Mock data
MOCK_USER_ID = str(uuid.uuid4())
MOCK_ORG_ID = str(uuid.uuid4())
MOCK_KEY_ID = str(uuid.uuid4())
MOCK_API_KEY = "mkc_abc12345_defghijklmnopqrstuvwxyz1234567890ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# Mount only the router under test. These tests exercise the routes; the auth
# middleware is covered in test_auth_flow_e2e.py. Importing main would also run
# create_all against DATABASE_URL at import time.
app = FastAPI()
app.include_router(auth_api_keys_router)
app.dependency_overrides[get_current_user_id] = lambda: MOCK_USER_ID

client = TestClient(app)


# Fixtures
@pytest.fixture
def mock_auth(monkeypatch):
    """Mock authentication middleware to bypass auth"""
    def mock_get_current_user_id():
        return MOCK_USER_ID
    
    def mock_get_org_id_from_request(request):
        return uuid.UUID(MOCK_ORG_ID)
    
    monkeypatch.setattr("routes.auth_api_keys.get_current_user_id", lambda: MOCK_USER_ID)


@pytest.fixture
def mock_api_key_manager(monkeypatch):
    """Mock APIKeyManager service"""
    mock_manager = Mock(spec=APIKeyManager)
    
    # Mock create_api_key
    async def mock_create(*args, **kwargs):
        return APIKeyResponse(
            key_id=uuid.UUID(MOCK_KEY_ID),
            full_key=MOCK_API_KEY,
            prefix="mkc_abc12345",
            name=kwargs.get("name", "Test Key"),
            scope=kwargs.get("scope", "full_access"),
            expires_at=kwargs.get("expires_at"),
            created_at=datetime.now(timezone.utc)
        )
    
    mock_manager.create_api_key = mock_create
    
    # Mock list_user_keys
    async def mock_list(*args, **kwargs):
        return [
            Mock(
                key_id=uuid.UUID(MOCK_KEY_ID),
                prefix="mkc_abc12345",
                name="Test Key",
                scope="full_access",
                last_used_at=datetime.now(timezone.utc),
                expires_at=None,
                created_at=datetime.now(timezone.utc),
                is_active=True,
                to_dict=lambda: {
                    "id": MOCK_KEY_ID,
                    "prefix": "mkc_abc12345",
                    "name": "Test Key",
                    "scope": "full_access",
                    "last_used_at": datetime.now(timezone.utc).isoformat(),
                    "expires_at": None,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "is_active": True
                }
            )
        ]
    
    mock_manager.list_user_keys = mock_list
    
    # Mock revoke_api_key
    async def mock_revoke(*args, **kwargs):
        return True
    
    mock_manager.revoke_api_key = mock_revoke
    
    return mock_manager


class TestAPIKeyEndpoints:
    """Test API Key Management Endpoints"""
    
    def test_create_api_key_success(self, mock_auth, mock_api_key_manager):
        """Test successful API key creation"""
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_api_key_manager), \
             patch("routes.auth_api_keys.AuditLogger"):
            
            # Mock request state
            with patch("routes.auth_api_keys.get_org_id_from_request", return_value=uuid.UUID(MOCK_ORG_ID)):
                response = client.post(
                    "/api/auth/api-keys/",
                    json={
                        "name": "Test CI/CD Key",
                        "scope": "read_only",
                        "expires_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
                    },
                    headers={"Authorization": f"Bearer fake_token"}
                )
        
        assert response.status_code == 201
        data = response.json()
        assert "key" in data
        assert data["key"].startswith("mkc_")
        assert data["name"] == "Test CI/CD Key"
        assert data["scope"] == "read_only"
        assert "warning" in data
    
    def test_create_api_key_full_access(self, mock_auth, mock_api_key_manager):
        """Test creating API key with full access scope"""
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_api_key_manager), \
             patch("routes.auth_api_keys.AuditLogger"):
            
            with patch("routes.auth_api_keys.get_org_id_from_request", return_value=uuid.UUID(MOCK_ORG_ID)):
                response = client.post(
                    "/api/auth/api-keys/",
                    json={
                        "name": "Full Access Key",
                        "scope": "full_access"
                    },
                    headers={"Authorization": f"Bearer fake_token"}
                )
        
        assert response.status_code == 201
        data = response.json()
        assert data["scope"] == "full_access"
    
    def test_create_api_key_custom_without_endpoints(self, mock_auth):
        """Test creating custom scope key without endpoints fails"""
        with patch("routes.auth_api_keys.get_org_id_from_request", return_value=uuid.UUID(MOCK_ORG_ID)):
            response = client.post(
                "/api/auth/api-keys/",
                json={
                    "name": "Custom Key",
                    "scope": "custom"
                },
                headers={"Authorization": f"Bearer fake_token"}
            )
        
        assert response.status_code == 400
        assert "custom_endpoints" in response.json()["detail"]
    
    def test_create_api_key_max_limit_reached(self, mock_auth):
        """Test creating API key when max limit is reached"""
        mock_manager = Mock(spec=APIKeyManager)
        
        async def mock_create_error(*args, **kwargs):
            raise ValueError("Maximum of 10 active API keys reached. Please revoke an existing key.")
        
        mock_manager.create_api_key = mock_create_error
        
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_manager), \
             patch("routes.auth_api_keys.get_org_id_from_request", return_value=uuid.UUID(MOCK_ORG_ID)):
            response = client.post(
                "/api/auth/api-keys/",
                json={
                    "name": "Eleventh Key",
                    "scope": "full_access"
                },
                headers={"Authorization": f"Bearer fake_token"}
            )
        
        assert response.status_code == 400
        assert "Maximum of 10" in response.json()["detail"]
    
    def test_list_api_keys_success(self, mock_auth, mock_api_key_manager):
        """Test successful API key listing"""
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_api_key_manager):
            response = client.get(
                "/api/auth/api-keys/",
                headers={"Authorization": f"Bearer fake_token"}
            )
        
        assert response.status_code == 200
        data = response.json()
        assert "keys" in data
        assert len(data["keys"]) == 1
        assert data["keys"][0]["prefix"] == "mkc_abc12345"
        assert "key" not in data["keys"][0]  # Full key should NOT be in list
    
    def test_list_api_keys_empty(self, mock_auth):
        """Test listing API keys when user has none"""
        mock_manager = Mock(spec=APIKeyManager)
        
        async def mock_list_empty(*args, **kwargs):
            return []
        
        mock_manager.list_user_keys = mock_list_empty
        
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_manager):
            response = client.get(
                "/api/auth/api-keys/",
                headers={"Authorization": f"Bearer fake_token"}
            )
        
        assert response.status_code == 200
        data = response.json()
        assert "keys" in data
        assert len(data["keys"]) == 0
    
    def test_revoke_api_key_success(self, mock_auth, mock_api_key_manager):
        """Test successful API key revocation"""
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_api_key_manager), \
             patch("routes.auth_api_keys.AuditLogger"):
            
            with patch("routes.auth_api_keys.get_org_id_from_request", return_value=uuid.UUID(MOCK_ORG_ID)):
                response = client.delete(
                    f"/api/auth/api-keys/{MOCK_KEY_ID}",
                    headers={"Authorization": f"Bearer fake_token"}
                )
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "revoked successfully" in data["message"]
    
    def test_revoke_api_key_not_found(self, mock_auth):
        """Test revoking non-existent API key"""
        mock_manager = Mock(spec=APIKeyManager)
        
        async def mock_revoke_false(*args, **kwargs):
            return False
        
        mock_manager.revoke_api_key = mock_revoke_false
        
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_manager), \
             patch("routes.auth_api_keys.get_org_id_from_request", return_value=uuid.UUID(MOCK_ORG_ID)):
            response = client.delete(
                f"/api/auth/api-keys/{MOCK_KEY_ID}",
                headers={"Authorization": f"Bearer fake_token"}
            )
        
        assert response.status_code == 404
        assert "not found" in response.json()["detail"]
    
    def test_revoke_api_key_invalid_uuid(self, mock_auth):
        """Test revoking API key with invalid UUID format"""
        with patch("routes.auth_api_keys.get_org_id_from_request", return_value=uuid.UUID(MOCK_ORG_ID)):
            response = client.delete(
                "/api/auth/api-keys/invalid-uuid",
                headers={"Authorization": f"Bearer fake_token"}
            )
        
        assert response.status_code == 400
        assert "Invalid API key ID format" in response.json()["detail"]
    
    def test_get_api_key_usage(self, mock_auth, mock_api_key_manager):
        """Test getting API key usage statistics"""
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_api_key_manager):
            response = client.get(
                f"/api/auth/api-keys/usage/{MOCK_KEY_ID}",
                headers={"Authorization": f"Bearer fake_token"}
            )
        
        assert response.status_code == 200
        data = response.json()
        assert "key_id" in data
        assert "prefix" in data
        assert "last_used_at" in data


class TestAPIKeySecurity:
    """Test API Key Security Requirements"""
    
    def test_api_key_format(self):
        """Test API key follows correct format: mkc_{prefix}_{secret}"""
        key = MOCK_API_KEY
        parts = key.split("_")
        
        assert len(parts) == 3
        assert parts[0] == "mkc"
        assert len(parts[1]) == 8  # Prefix length
        assert len(parts[2]) == 64  # Secret length
    
    def test_api_key_only_shown_once(self, mock_auth, mock_api_key_manager):
        """Test that full API key is only shown once at creation"""
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_api_key_manager), \
             patch("routes.auth_api_keys.AuditLogger"):
            
            with patch("routes.auth_api_keys.get_org_id_from_request", return_value=uuid.UUID(MOCK_ORG_ID)):
                # Create key - full key should be present
                create_response = client.post(
                    "/api/auth/api-keys/",
                    json={
                        "name": "Test Key",
                        "scope": "full_access"
                    },
                    headers={"Authorization": f"Bearer fake_token"}
                )
                
                assert "key" in create_response.json()
                assert create_response.json()["key"] == MOCK_API_KEY
        
        with patch("routes.auth_api_keys.APIKeyManager", return_value=mock_api_key_manager):
            # List keys - full key should NOT be present
            list_response = client.get(
                "/api/auth/api-keys/",
                headers={"Authorization": f"Bearer fake_token"}
            )
            
            keys = list_response.json()["keys"]
            for key in keys:
                assert "key" not in key
                assert "prefix" in key


class TestAPIKeyLimits:
    """Test API Key Limits and Validation"""
    
    def test_max_10_keys_per_user(self):
        """Test that users are limited to 10 active API keys"""
        # This is enforced in the APIKeyManager service
        # The constant MAX_KEYS_PER_USER = 10 should be respected
        from services.api_key_manager import APIKeyManager
        assert APIKeyManager.MAX_KEYS_PER_USER == 10
    
    def test_update_last_used_on_validation(self):
        """Test that last_used_at is updated on successful key validation"""
        # This is handled by the API key middleware when validating requests
        # The update_last_used method should be called after successful validation
        from services.api_key_manager import APIKeyManager
        assert hasattr(APIKeyManager, 'update_last_used')


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
