"""
Unit Tests for API Key Manager Service
Tests API key generation, validation, scoping, and lifecycle management
"""
import pytest
import uuid
import bcrypt
from unittest.mock import Mock, MagicMock, patch
from datetime import datetime, timezone, timedelta

from services.api_key_manager import (
    APIKeyManager, 
    APIKeyContext, 
    APIKeyResponse, 
    APIKeyInfo
)
from models_auth_security import APIKey


@pytest.fixture
def mock_db():
    """Create mock database session"""
    db = Mock()
    db.query.return_value = Mock()
    db.commit = Mock()
    db.rollback = Mock()
    db.add = Mock()
    db.refresh = Mock()
    return db


@pytest.fixture
def api_key_manager(mock_db):
    """Create API key manager instance with mocked DB"""
    return APIKeyManager(mock_db)


class TestAPIKeyGeneration:
    """Test API key generation and format"""
    
    @pytest.mark.asyncio
    async def test_create_api_key_generates_correct_format(self, api_key_manager, mock_db):
        """Test that create_api_key generates key in mkc_{prefix}_{secret} format"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock active keys count check
        mock_db.query.return_value.filter.return_value.count.return_value = 0
        
        result = await api_key_manager.create_api_key(
            user_id=user_id,
            org_id=org_id,
            name="Test Key"
        )
        
        assert isinstance(result, APIKeyResponse)
        assert result.full_key.startswith("mkc_")
        
        # Verify format: mkc_{8chars}_{64chars}
        parts = result.full_key.split("_")
        assert len(parts) == 3
        assert parts[0] == "mkc"
        assert len(parts[1]) == 8  # prefix
        assert len(parts[2]) == 64  # secret
    
    @pytest.mark.asyncio
    async def test_create_api_key_stores_hashed_key(self, api_key_manager, mock_db):
        """Test that API keys are stored as bcrypt hashes"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.count.return_value = 0
        
        result = await api_key_manager.create_api_key(
            user_id=user_id,
            org_id=org_id,
            name="Test Key"
        )
        
        # Verify that db.add was called with an APIKey object
        assert mock_db.add.called
        added_key = mock_db.add.call_args[0][0]
        
        # Verify key_hash is different from full_key
        assert added_key.key_hash != result.full_key
        
        # Verify key_hash starts with bcrypt prefix
        assert added_key.key_hash.startswith("$2b$")
    
    @pytest.mark.asyncio
    async def test_create_api_key_enforces_max_keys_limit(self, api_key_manager, mock_db):
        """Test that maximum 10 active keys per user is enforced"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock 10 existing active keys
        mock_db.query.return_value.filter.return_value.count.return_value = 10
        
        with pytest.raises(ValueError, match="Maximum of 10 active API keys reached"):
            await api_key_manager.create_api_key(
                user_id=user_id,
                org_id=org_id,
                name="Test Key"
            )
    
    @pytest.mark.asyncio
    async def test_create_api_key_validates_scope(self, api_key_manager, mock_db):
        """Test that invalid scope values are rejected"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.count.return_value = 0
        
        with pytest.raises(ValueError, match="Invalid scope"):
            await api_key_manager.create_api_key(
                user_id=user_id,
                org_id=org_id,
                name="Test Key",
                scope="invalid_scope"
            )
    
    @pytest.mark.asyncio
    async def test_create_api_key_requires_custom_endpoints_for_custom_scope(self, api_key_manager, mock_db):
        """Test that custom scope requires custom_endpoints"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.count.return_value = 0
        
        with pytest.raises(ValueError, match="custom_endpoints is required"):
            await api_key_manager.create_api_key(
                user_id=user_id,
                org_id=org_id,
                name="Test Key",
                scope="custom"
            )
    
    @pytest.mark.asyncio
    async def test_create_api_key_with_expiration(self, api_key_manager, mock_db):
        """Test creating API key with expiration date"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        expires_at = datetime.now(timezone.utc) + timedelta(days=30)
        
        mock_db.query.return_value.filter.return_value.count.return_value = 0
        
        result = await api_key_manager.create_api_key(
            user_id=user_id,
            org_id=org_id,
            name="Test Key",
            expires_at=expires_at
        )
        
        assert result.expires_at is not None
        assert result.expires_at == expires_at


class TestAPIKeyValidation:
    """Test API key validation"""
    
    @pytest.mark.asyncio
    async def test_validate_api_key_returns_context_for_valid_key(self, api_key_manager, mock_db):
        """Test that validate_api_key returns APIKeyContext for valid keys"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Create a real key to test against
        test_key = "mkc_abc12345_" + "x" * 64
        key_hash = bcrypt.hashpw(test_key.encode(), bcrypt.gensalt()).decode()
        
        mock_api_key = APIKey(
            id=uuid.uuid4(),
            user_id=user_id,
            org_id=org_id,
            name="Test Key",
            key_prefix="mkc_abc12345",
            key_hash=key_hash,
            scope="full_access",
            is_active=True,
            expires_at=None,
            created_at=datetime.now(timezone.utc)
        )
        
        # Mock database query
        mock_db.query.return_value.filter.return_value.all.return_value = [mock_api_key]
        
        result = await api_key_manager.validate_api_key(test_key)
        
        assert result is not None
        assert isinstance(result, APIKeyContext)
        assert result.user_id == user_id
        assert result.org_id == org_id
        assert result.scope == "full_access"
    
    @pytest.mark.asyncio
    async def test_validate_api_key_rejects_invalid_format(self, api_key_manager, mock_db):
        """Test that validate_api_key rejects keys with invalid format"""
        result = await api_key_manager.validate_api_key("invalid_key")
        assert result is None
        
        result = await api_key_manager.validate_api_key("mkc_onlyprefix")
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_api_key_rejects_expired_keys(self, api_key_manager, mock_db):
        """Test that expired keys are rejected"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        test_key = "mkc_abc12345_" + "x" * 64
        key_hash = bcrypt.hashpw(test_key.encode(), bcrypt.gensalt()).decode()
        
        # Create expired key
        mock_api_key = APIKey(
            id=uuid.uuid4(),
            user_id=user_id,
            org_id=org_id,
            name="Test Key",
            key_prefix="mkc_abc12345",
            key_hash=key_hash,
            scope="full_access",
            is_active=True,
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),  # Expired
            created_at=datetime.now(timezone.utc)
        )
        
        mock_db.query.return_value.filter.return_value.all.return_value = [mock_api_key]
        
        result = await api_key_manager.validate_api_key(test_key)
        assert result is None
    
    @pytest.mark.asyncio
    async def test_validate_api_key_rejects_wrong_secret(self, api_key_manager, mock_db):
        """Test that keys with wrong secret are rejected"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Store hash of one key
        correct_key = "mkc_abc12345_" + "x" * 64
        wrong_key = "mkc_abc12345_" + "y" * 64
        key_hash = bcrypt.hashpw(correct_key.encode(), bcrypt.gensalt()).decode()
        
        mock_api_key = APIKey(
            id=uuid.uuid4(),
            user_id=user_id,
            org_id=org_id,
            name="Test Key",
            key_prefix="mkc_abc12345",
            key_hash=key_hash,
            scope="full_access",
            is_active=True,
            expires_at=None,
            created_at=datetime.now(timezone.utc)
        )
        
        mock_db.query.return_value.filter.return_value.all.return_value = [mock_api_key]
        
        # Try to validate with wrong secret
        result = await api_key_manager.validate_api_key(wrong_key)
        assert result is None


class TestAPIKeyScopePermissions:
    """Test API key scope permission checks"""
    
    @pytest.mark.asyncio
    async def test_full_access_scope_allows_all_methods(self, api_key_manager):
        """Test that full_access scope allows all HTTP methods"""
        context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="full_access"
        )
        
        assert await api_key_manager.check_scope_permission(context, "/api/analysis", "GET")
        assert await api_key_manager.check_scope_permission(context, "/api/analysis", "POST")
        assert await api_key_manager.check_scope_permission(context, "/api/analysis", "PUT")
        assert await api_key_manager.check_scope_permission(context, "/api/analysis", "DELETE")
    
    @pytest.mark.asyncio
    async def test_read_only_scope_blocks_write_methods(self, api_key_manager):
        """Test that read_only scope blocks POST/PUT/DELETE"""
        context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="read_only"
        )
        
        assert await api_key_manager.check_scope_permission(context, "/api/analysis", "GET")
        assert not await api_key_manager.check_scope_permission(context, "/api/analysis", "POST")
        assert not await api_key_manager.check_scope_permission(context, "/api/analysis", "PUT")
        assert not await api_key_manager.check_scope_permission(context, "/api/analysis", "DELETE")
    
    @pytest.mark.asyncio
    async def test_custom_scope_allows_specified_endpoints(self, api_key_manager):
        """Test that custom scope only allows specified endpoints"""
        context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="custom",
            custom_endpoints=["/api/analysis", "/api/reports"]
        )
        
        assert await api_key_manager.check_scope_permission(context, "/api/analysis", "GET")
        assert await api_key_manager.check_scope_permission(context, "/api/reports/list", "GET")
        assert not await api_key_manager.check_scope_permission(context, "/api/admin", "GET")
    
    @pytest.mark.asyncio
    async def test_scope_permission_logs_rejection_with_audit_logger(self, api_key_manager, mock_db):
        """Test that rejected operations are logged to audit logger"""
        context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="read_only"
        )
        
        # Create mock audit logger
        mock_audit_logger = Mock()
        mock_audit_logger.log_event = Mock(return_value=None)
        
        # Test rejected POST request
        result = await api_key_manager.check_scope_permission(
            context, 
            "/api/analysis", 
            "POST",
            ip_address="192.168.1.1",
            audit_logger=mock_audit_logger
        )
        
        assert result is False
        # Verify audit logger was called
        assert mock_audit_logger.log_event.called
        call_args = mock_audit_logger.log_event.call_args
        assert call_args[1]['event_type'] == "api_key_scope_rejected"
        assert call_args[1]['event_category'] == "authorization"
        assert call_args[1]['result'] == "blocked"
        assert call_args[1]['severity'] == "warning"
        assert "POST" in call_args[1]['metadata']['method']
    
    @pytest.mark.asyncio
    async def test_scope_permission_logs_custom_scope_rejection(self, api_key_manager):
        """Test that custom scope rejections are logged with endpoint details"""
        context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="custom",
            custom_endpoints=["/api/allowed"]
        )
        
        # Create mock audit logger
        mock_audit_logger = Mock()
        mock_audit_logger.log_event = Mock(return_value=None)
        
        # Test rejected request to non-allowed endpoint
        result = await api_key_manager.check_scope_permission(
            context, 
            "/api/forbidden", 
            "GET",
            ip_address="10.0.0.1",
            audit_logger=mock_audit_logger
        )
        
        assert result is False
        assert mock_audit_logger.log_event.called
        call_args = mock_audit_logger.log_event.call_args
        assert "/api/forbidden" in call_args[1]['metadata']['endpoint']
        assert "/api/allowed" in call_args[1]['metadata']['reason']
    
    @pytest.mark.asyncio
    async def test_scope_permission_does_not_log_when_permitted(self, api_key_manager):
        """Test that permitted operations are not logged to audit logger"""
        context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="full_access"
        )
        
        # Create mock audit logger
        mock_audit_logger = Mock()
        mock_audit_logger.log_event = Mock(return_value=None)
        
        # Test permitted request
        result = await api_key_manager.check_scope_permission(
            context, 
            "/api/analysis", 
            "POST",
            ip_address="192.168.1.1",
            audit_logger=mock_audit_logger
        )
        
        assert result is True
        # Verify audit logger was NOT called for permitted operations
        assert not mock_audit_logger.log_event.called


class TestAPIKeyManagement:
    """Test API key lifecycle management"""
    
    @pytest.mark.asyncio
    async def test_revoke_api_key(self, api_key_manager, mock_db):
        """Test revoking an API key"""
        user_id = uuid.uuid4()
        key_id = uuid.uuid4()
        
        mock_api_key = APIKey(
            id=key_id,
            user_id=user_id,
            org_id=uuid.uuid4(),
            name="Test Key",
            key_prefix="mkc_abc12345",
            key_hash="hash",
            scope="full_access",
            is_active=True,
            created_at=datetime.now(timezone.utc)
        )
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_api_key
        
        result = await api_key_manager.revoke_api_key(key_id, user_id)
        
        assert result is True
        assert mock_api_key.is_active is False
        assert mock_api_key.revoked_at is not None
        assert mock_db.commit.called
    
    @pytest.mark.asyncio
    async def test_revoke_api_key_unauthorized(self, api_key_manager, mock_db):
        """Test that users can only revoke their own keys"""
        user_id = uuid.uuid4()
        other_user_id = uuid.uuid4()
        key_id = uuid.uuid4()
        
        # Mock no key found for user
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        result = await api_key_manager.revoke_api_key(key_id, other_user_id)
        
        assert result is False
        assert not mock_db.commit.called
    
    @pytest.mark.asyncio
    async def test_list_user_keys(self, api_key_manager, mock_db):
        """Test listing user's API keys"""
        user_id = uuid.uuid4()
        
        mock_keys = [
            APIKey(
                id=uuid.uuid4(),
                user_id=user_id,
                org_id=uuid.uuid4(),
                name="Key 1",
                key_prefix="mkc_abc12345",
                key_hash="hash1",
                scope="full_access",
                is_active=True,
                created_at=datetime.now(timezone.utc)
            ),
            APIKey(
                id=uuid.uuid4(),
                user_id=user_id,
                org_id=uuid.uuid4(),
                name="Key 2",
                key_prefix="mkc_def67890",
                key_hash="hash2",
                scope="read_only",
                is_active=True,
                created_at=datetime.now(timezone.utc)
            )
        ]
        
        mock_db.query.return_value.filter.return_value.order_by.return_value.all.return_value = mock_keys
        
        result = await api_key_manager.list_user_keys(user_id)
        
        assert len(result) == 2
        assert all(isinstance(key, APIKeyInfo) for key in result)
        assert result[0].name == "Key 1"
        assert result[1].name == "Key 2"
    
    @pytest.mark.asyncio
    async def test_update_last_used(self, api_key_manager, mock_db):
        """Test updating last_used_at timestamp"""
        key_id = uuid.uuid4()
        
        mock_api_key = APIKey(
            id=key_id,
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            name="Test Key",
            key_prefix="mkc_abc12345",
            key_hash="hash",
            scope="full_access",
            is_active=True,
            last_used_at=None,
            created_at=datetime.now(timezone.utc)
        )
        
        mock_db.query.return_value.filter.return_value.first.return_value = mock_api_key
        
        await api_key_manager.update_last_used(key_id)
        
        assert mock_api_key.last_used_at is not None
        assert mock_db.commit.called
    
    @pytest.mark.asyncio
    async def test_cleanup_expired_keys(self, api_key_manager, mock_db):
        """Test automatic cleanup of expired keys"""
        expired_key1 = APIKey(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            name="Expired Key 1",
            key_prefix="mkc_abc12345",
            key_hash="hash1",
            scope="full_access",
            is_active=True,
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
            created_at=datetime.now(timezone.utc)
        )
        
        expired_key2 = APIKey(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            name="Expired Key 2",
            key_prefix="mkc_def67890",
            key_hash="hash2",
            scope="full_access",
            is_active=True,
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
            created_at=datetime.now(timezone.utc)
        )
        
        mock_db.query.return_value.filter.return_value.all.return_value = [expired_key1, expired_key2]
        
        count = await api_key_manager.cleanup_expired_keys()
        
        assert count == 2
        assert expired_key1.is_active is False
        assert expired_key2.is_active is False
        assert mock_db.commit.called

