"""
Integration Tests for API Key Authentication and Scope Enforcement
Tests that API key scoping is properly enforced with HTTP 403 responses
"""
import pytest
import uuid
from unittest.mock import Mock, AsyncMock, patch
from fastapi import Request, HTTPException, status
from datetime import datetime, timezone

from middleware.api_key_auth import validate_api_key_and_scope, get_client_ip
from services.api_key_manager import APIKeyContext


@pytest.fixture
def mock_request():
    """Create mock FastAPI request"""
    request = Mock(spec=Request)
    request.url = Mock()
    request.url.path = "/api/analysis/data"
    request.method = "POST"
    request.headers = {"X-Forwarded-For": "192.168.1.1"}
    request.client = Mock()
    request.client.host = "192.168.1.1"
    return request


@pytest.fixture
def mock_db():
    """Create mock database session"""
    return Mock()


class TestAPIKeyScopeEnforcement:
    """Test that API key scope enforcement returns HTTP 403 for insufficient permissions"""
    
    @pytest.mark.asyncio
    async def test_read_only_scope_rejects_post_with_403(self, mock_request, mock_db):
        """Test that read_only scope returns HTTP 403 for POST requests"""
        # Setup: Create a read_only key context
        key_context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="read_only"
        )
        
        # Mock API key manager
        with patch('middleware.api_key_auth.APIKeyManager') as MockAPIKeyManager:
            mock_manager = MockAPIKeyManager.return_value
            mock_manager.validate_api_key = AsyncMock(return_value=key_context)
            mock_manager.check_scope_permission = AsyncMock(return_value=False)
            mock_manager.update_last_used = AsyncMock()
            
            # Mock audit logger
            with patch('middleware.api_key_auth.AuditLogger') as MockAuditLogger:
                mock_audit = MockAuditLogger.return_value
                mock_audit.log_event = AsyncMock()
                
                # Execute: Try to validate with POST request
                with pytest.raises(HTTPException) as exc_info:
                    await validate_api_key_and_scope(mock_request, "mkc_test_key", mock_db)
                
                # Verify: HTTP 403 Forbidden
                assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
                assert "read_only" in exc_info.value.detail
                assert "POST" in exc_info.value.detail
    
    @pytest.mark.asyncio
    async def test_custom_scope_rejects_unauthorized_endpoint_with_403(self, mock_request, mock_db):
        """Test that custom scope returns HTTP 403 for non-allowed endpoints"""
        # Setup: Create a custom scope key with limited endpoints
        key_context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="custom",
            custom_endpoints=["/api/allowed", "/api/reports"]
        )
        
        # Set request to forbidden endpoint
        mock_request.url.path = "/api/forbidden/endpoint"
        mock_request.method = "GET"
        
        # Mock API key manager
        with patch('middleware.api_key_auth.APIKeyManager') as MockAPIKeyManager:
            mock_manager = MockAPIKeyManager.return_value
            mock_manager.validate_api_key = AsyncMock(return_value=key_context)
            mock_manager.check_scope_permission = AsyncMock(return_value=False)
            mock_manager.update_last_used = AsyncMock()
            
            # Mock audit logger
            with patch('middleware.api_key_auth.AuditLogger') as MockAuditLogger:
                mock_audit = MockAuditLogger.return_value
                mock_audit.log_event = AsyncMock()
                
                # Execute: Try to validate with forbidden endpoint
                with pytest.raises(HTTPException) as exc_info:
                    await validate_api_key_and_scope(mock_request, "mkc_test_key", mock_db)
                
                # Verify: HTTP 403 Forbidden
                assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
                assert "custom" in exc_info.value.detail
                assert "/api/forbidden/endpoint" in exc_info.value.detail
    
    @pytest.mark.asyncio
    async def test_full_access_scope_allows_all_methods(self, mock_request, mock_db):
        """Test that full_access scope allows all requests"""
        # Setup: Create a full_access key context
        key_context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="full_access"
        )
        
        # Mock API key manager
        with patch('middleware.api_key_auth.APIKeyManager') as MockAPIKeyManager:
            mock_manager = MockAPIKeyManager.return_value
            mock_manager.validate_api_key = AsyncMock(return_value=key_context)
            mock_manager.check_scope_permission = AsyncMock(return_value=True)
            mock_manager.update_last_used = AsyncMock()
            
            # Mock audit logger
            with patch('middleware.api_key_auth.AuditLogger') as MockAuditLogger:
                mock_audit = MockAuditLogger.return_value
                mock_audit.log_event = AsyncMock()
                
                # Execute: Validate with POST request
                result = await validate_api_key_and_scope(mock_request, "mkc_test_key", mock_db)
                
                # Verify: Returns key context (no exception)
                assert result == key_context
                assert result.scope == "full_access"
    
    @pytest.mark.asyncio
    async def test_invalid_api_key_returns_401(self, mock_request, mock_db):
        """Test that invalid API key returns HTTP 401 Unauthorized"""
        # Mock API key manager to return None (invalid key)
        with patch('middleware.api_key_auth.APIKeyManager') as MockAPIKeyManager:
            mock_manager = MockAPIKeyManager.return_value
            mock_manager.validate_api_key = AsyncMock(return_value=None)
            
            # Mock audit logger
            with patch('middleware.api_key_auth.AuditLogger') as MockAuditLogger:
                mock_audit = MockAuditLogger.return_value
                
                # Execute: Try to validate with invalid key
                with pytest.raises(HTTPException) as exc_info:
                    await validate_api_key_and_scope(mock_request, "invalid_key", mock_db)
                
                # Verify: HTTP 401 Unauthorized
                assert exc_info.value.status_code == status.HTTP_401_UNAUTHORIZED
                assert "Invalid or expired" in exc_info.value.detail
    
    @pytest.mark.asyncio
    async def test_scope_rejection_calls_audit_logger(self, mock_request, mock_db):
        """Test that rejected operations are logged via check_scope_permission"""
        # Setup: Create a read_only key context
        key_context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="read_only"
        )
        
        # Mock API key manager
        with patch('middleware.api_key_auth.APIKeyManager') as MockAPIKeyManager:
            mock_manager = MockAPIKeyManager.return_value
            mock_manager.validate_api_key = AsyncMock(return_value=key_context)
            mock_manager.check_scope_permission = AsyncMock(return_value=False)
            mock_manager.update_last_used = AsyncMock()
            
            # Mock audit logger
            with patch('middleware.api_key_auth.AuditLogger') as MockAuditLogger:
                mock_audit = MockAuditLogger.return_value
                mock_audit.log_event = AsyncMock()
                
                # Execute: Try to validate (will fail scope check)
                with pytest.raises(HTTPException):
                    await validate_api_key_and_scope(mock_request, "mkc_test_key", mock_db)
                
                # Verify: check_scope_permission was called with audit_logger
                assert mock_manager.check_scope_permission.called
                call_kwargs = mock_manager.check_scope_permission.call_args[1]
                assert 'audit_logger' in call_kwargs
                assert call_kwargs['audit_logger'] == mock_audit
    
    @pytest.mark.asyncio
    async def test_last_used_timestamp_updated_on_success(self, mock_request, mock_db):
        """Test that last_used_at is updated for successful validations"""
        # Setup: Create a full_access key context
        key_id = uuid.uuid4()
        key_context = APIKeyContext(
            key_id=key_id,
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="full_access"
        )
        
        # Mock API key manager
        with patch('middleware.api_key_auth.APIKeyManager') as MockAPIKeyManager:
            mock_manager = MockAPIKeyManager.return_value
            mock_manager.validate_api_key = AsyncMock(return_value=key_context)
            mock_manager.check_scope_permission = AsyncMock(return_value=True)
            mock_manager.update_last_used = AsyncMock()
            
            # Mock audit logger
            with patch('middleware.api_key_auth.AuditLogger') as MockAuditLogger:
                mock_audit = MockAuditLogger.return_value
                
                # Execute: Validate successfully
                await validate_api_key_and_scope(mock_request, "mkc_test_key", mock_db)
                
                # Verify: update_last_used was called
                mock_manager.update_last_used.assert_called_once_with(key_id)


class TestClientIPExtraction:
    """Test IP address extraction from various header configurations"""
    
    def test_get_client_ip_from_x_forwarded_for(self):
        """Test IP extraction from X-Forwarded-For header"""
        request = Mock(spec=Request)
        request.headers = {"X-Forwarded-For": "192.168.1.1, 10.0.0.1"}
        request.client = Mock()
        request.client.host = "127.0.0.1"
        
        ip = get_client_ip(request)
        assert ip == "192.168.1.1"
    
    def test_get_client_ip_from_x_real_ip(self):
        """Test IP extraction from X-Real-IP header"""
        request = Mock(spec=Request)
        request.headers = {"X-Real-IP": "203.0.113.1"}
        request.client = Mock()
        request.client.host = "127.0.0.1"
        
        ip = get_client_ip(request)
        assert ip == "203.0.113.1"
    
    def test_get_client_ip_from_client_host(self):
        """Test IP extraction from request.client.host"""
        request = Mock(spec=Request)
        request.headers = {}
        request.client = Mock()
        request.client.host = "198.51.100.1"
        
        ip = get_client_ip(request)
        assert ip == "198.51.100.1"
    
    def test_get_client_ip_returns_unknown_when_unavailable(self):
        """Test fallback to 'unknown' when no IP available"""
        request = Mock(spec=Request)
        request.headers = {}
        request.client = None
        
        ip = get_client_ip(request)
        assert ip == "unknown"


class TestScopeEnforcementIntegration:
    """Integration tests demonstrating complete scope enforcement flow"""
    
    @pytest.mark.asyncio
    async def test_read_only_get_succeeds_post_fails(self, mock_db):
        """Test read_only scope: GET succeeds, POST fails with 403"""
        key_context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="read_only"
        )
        
        with patch('middleware.api_key_auth.APIKeyManager') as MockAPIKeyManager:
            mock_manager = MockAPIKeyManager.return_value
            mock_manager.validate_api_key = AsyncMock(return_value=key_context)
            mock_manager.update_last_used = AsyncMock()
            
            with patch('middleware.api_key_auth.AuditLogger') as MockAuditLogger:
                mock_audit = MockAuditLogger.return_value
                mock_audit.log_event = AsyncMock()
                
                # Test GET request - should succeed
                get_request = Mock(spec=Request)
                get_request.url = Mock()
                get_request.url.path = "/api/data"
                get_request.method = "GET"
                get_request.headers = {}
                get_request.client = Mock()
                get_request.client.host = "192.168.1.1"
                
                mock_manager.check_scope_permission = AsyncMock(return_value=True)
                result = await validate_api_key_and_scope(get_request, "mkc_test_key", mock_db)
                assert result == key_context
                
                # Test POST request - should fail with 403
                post_request = Mock(spec=Request)
                post_request.url = Mock()
                post_request.url.path = "/api/data"
                post_request.method = "POST"
                post_request.headers = {}
                post_request.client = Mock()
                post_request.client.host = "192.168.1.1"
                
                mock_manager.check_scope_permission = AsyncMock(return_value=False)
                with pytest.raises(HTTPException) as exc_info:
                    await validate_api_key_and_scope(post_request, "mkc_test_key", mock_db)
                
                assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
    
    @pytest.mark.asyncio
    async def test_custom_scope_endpoint_filtering(self, mock_db):
        """Test custom scope: allowed endpoints succeed, others fail with 403"""
        key_context = APIKeyContext(
            key_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            scope="custom",
            custom_endpoints=["/api/allowed", "/api/reports"]
        )
        
        with patch('middleware.api_key_auth.APIKeyManager') as MockAPIKeyManager:
            mock_manager = MockAPIKeyManager.return_value
            mock_manager.validate_api_key = AsyncMock(return_value=key_context)
            mock_manager.update_last_used = AsyncMock()
            
            with patch('middleware.api_key_auth.AuditLogger') as MockAuditLogger:
                mock_audit = MockAuditLogger.return_value
                mock_audit.log_event = AsyncMock()
                
                # Test allowed endpoint - should succeed
                allowed_request = Mock(spec=Request)
                allowed_request.url = Mock()
                allowed_request.url.path = "/api/allowed/data"
                allowed_request.method = "GET"
                allowed_request.headers = {}
                allowed_request.client = Mock()
                allowed_request.client.host = "192.168.1.1"
                
                mock_manager.check_scope_permission = AsyncMock(return_value=True)
                result = await validate_api_key_and_scope(allowed_request, "mkc_test_key", mock_db)
                assert result == key_context
                
                # Test forbidden endpoint - should fail with 403
                forbidden_request = Mock(spec=Request)
                forbidden_request.url = Mock()
                forbidden_request.url.path = "/api/forbidden"
                forbidden_request.method = "GET"
                forbidden_request.headers = {}
                forbidden_request.client = Mock()
                forbidden_request.client.host = "192.168.1.1"
                
                mock_manager.check_scope_permission = AsyncMock(return_value=False)
                with pytest.raises(HTTPException) as exc_info:
                    await validate_api_key_and_scope(forbidden_request, "mkc_test_key", mock_db)
                
                assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
