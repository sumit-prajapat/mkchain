"""
Unit tests for SecurityPolicyService

Tests the service logic for checking and enforcing organization security policies
including 2FA requirements with grace period support.
"""
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock
import uuid

from services.security_policy_service import SecurityPolicyService
from models_auth_security import OrganizationSecurityPolicy, UserTOTPSecret


class TestSecurityPolicyService:
    """Test cases for SecurityPolicyService"""
    
    @pytest.fixture
    def mock_db(self):
        """Create a mock database session"""
        return Mock()
    
    @pytest.fixture
    def service(self, mock_db):
        """Create SecurityPolicyService instance"""
        return SecurityPolicyService(mock_db)
    
    @pytest.fixture
    def org_id(self):
        """Create a test organization ID"""
        return uuid.uuid4()
    
    @pytest.fixture
    def user_id(self):
        """Create a test user ID"""
        return uuid.uuid4()
    
    @pytest.mark.asyncio
    async def test_get_organization_policy_returns_policy_when_exists(
        self, service, mock_db, org_id
    ):
        """Test that get_organization_policy returns policy when it exists"""
        # Create mock policy
        mock_policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=True,
            enforce_2fa_grace_days=7
        )
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_policy
        mock_db.query.return_value = mock_query
        
        # Call method
        result = await service.get_organization_policy(org_id)
        
        # Assert
        assert result == mock_policy
        mock_db.query.assert_called_once_with(OrganizationSecurityPolicy)
    
    @pytest.mark.asyncio
    async def test_get_organization_policy_returns_none_when_not_exists(
        self, service, mock_db, org_id
    ):
        """Test that get_organization_policy returns None when policy doesn't exist"""
        # Mock database query to return None
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = None
        mock_db.query.return_value = mock_query
        
        # Call method
        result = await service.get_organization_policy(org_id)
        
        # Assert
        assert result is None
    
    @pytest.mark.asyncio
    async def test_is_2fa_required_returns_true_when_policy_requires(
        self, service, mock_db, org_id
    ):
        """Test that is_2fa_required returns True when policy requires 2FA"""
        # Create mock policy with 2FA required
        mock_policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=True,
            enforce_2fa_grace_days=7
        )
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_policy
        mock_db.query.return_value = mock_query
        
        # Call method
        result = await service.is_2fa_required(org_id)
        
        # Assert
        assert result is True
    
    @pytest.mark.asyncio
    async def test_is_2fa_required_returns_false_when_policy_not_required(
        self, service, mock_db, org_id
    ):
        """Test that is_2fa_required returns False when policy doesn't require 2FA"""
        # Create mock policy without 2FA required
        mock_policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=False,
            enforce_2fa_grace_days=7
        )
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_policy
        mock_db.query.return_value = mock_query
        
        # Call method
        result = await service.is_2fa_required(org_id)
        
        # Assert
        assert result is False
    
    @pytest.mark.asyncio
    async def test_is_2fa_required_returns_false_when_no_policy(
        self, service, mock_db, org_id
    ):
        """Test that is_2fa_required returns False when no policy exists"""
        # Mock database query to return None
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = None
        mock_db.query.return_value = mock_query
        
        # Call method
        result = await service.is_2fa_required(org_id)
        
        # Assert
        assert result is False
    
    @pytest.mark.asyncio
    async def test_check_2fa_enforcement_no_enforcement_when_no_policy(
        self, service, mock_db, user_id, org_id
    ):
        """Test that check_2fa_enforcement returns False when no policy exists"""
        # Mock database query to return None for policy
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = None
        mock_db.query.return_value = mock_query
        
        # Call method
        should_enforce, reason = await service.check_2fa_enforcement(user_id, org_id)
        
        # Assert
        assert should_enforce is False
        assert reason is None
    
    @pytest.mark.asyncio
    async def test_check_2fa_enforcement_no_enforcement_when_policy_not_required(
        self, service, mock_db, user_id, org_id
    ):
        """Test that check_2fa_enforcement returns False when policy doesn't require 2FA"""
        # Create mock policy without 2FA required
        mock_policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=False,
            enforce_2fa_grace_days=7
        )
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_policy
        mock_db.query.return_value = mock_query
        
        # Call method
        should_enforce, reason = await service.check_2fa_enforcement(user_id, org_id)
        
        # Assert
        assert should_enforce is False
        assert reason is None
    
    @pytest.mark.asyncio
    async def test_check_2fa_enforcement_no_enforcement_when_user_has_2fa(
        self, service, mock_db, user_id, org_id
    ):
        """Test that check_2fa_enforcement returns False when user already has 2FA enabled"""
        # Create mock policy with 2FA required
        mock_policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=True,
            enforce_2fa_grace_days=7,
            require_2fa_enabled_at=datetime.now(timezone.utc) - timedelta(days=10)
        )
        
        # Create mock TOTP record with 2FA enabled
        mock_totp = UserTOTPSecret(
            id=uuid.uuid4(),
            user_id=user_id,
            org_id=org_id,
            encrypted_secret="encrypted",
            is_enabled=True,
            verified_at=datetime.now(timezone.utc)
        )
        
        # Mock database queries
        def query_side_effect(model):
            mock_query = Mock()
            if model == OrganizationSecurityPolicy:
                mock_query.filter.return_value.first.return_value = mock_policy
            elif model == UserTOTPSecret:
                mock_query.filter.return_value.first.return_value = mock_totp
            return mock_query
        
        mock_db.query.side_effect = query_side_effect
        
        # Call method
        should_enforce, reason = await service.check_2fa_enforcement(user_id, org_id)
        
        # Assert
        assert should_enforce is False
        assert reason is None
    
    @pytest.mark.asyncio
    async def test_check_2fa_enforcement_no_enforcement_during_grace_period(
        self, service, mock_db, user_id, org_id
    ):
        """Test that check_2fa_enforcement returns False during grace period"""
        # Create mock policy with 2FA required, enabled 2 days ago (5 days remaining in grace period)
        mock_policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=True,
            enforce_2fa_grace_days=7,
            require_2fa_enabled_at=datetime.now(timezone.utc) - timedelta(days=2)
        )
        
        # Mock database queries - no TOTP record (user doesn't have 2FA)
        def query_side_effect(model):
            mock_query = Mock()
            if model == OrganizationSecurityPolicy:
                mock_query.filter.return_value.first.return_value = mock_policy
            elif model == UserTOTPSecret:
                mock_query.filter.return_value.first.return_value = None
            return mock_query
        
        mock_db.query.side_effect = query_side_effect
        
        # Call method
        should_enforce, reason = await service.check_2fa_enforcement(user_id, org_id)
        
        # Assert
        assert should_enforce is False
        assert reason is not None
        assert "5 days" in reason or "4 days" in reason  # Account for rounding
    
    @pytest.mark.asyncio
    async def test_check_2fa_enforcement_enforces_after_grace_period(
        self, service, mock_db, user_id, org_id
    ):
        """Test that check_2fa_enforcement returns True after grace period expires"""
        # Create mock policy with 2FA required, enabled 10 days ago (grace period expired)
        mock_policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=True,
            enforce_2fa_grace_days=7,
            require_2fa_enabled_at=datetime.now(timezone.utc) - timedelta(days=10)
        )
        
        # Mock database queries - no TOTP record (user doesn't have 2FA)
        def query_side_effect(model):
            mock_query = Mock()
            if model == OrganizationSecurityPolicy:
                mock_query.filter.return_value.first.return_value = mock_policy
            elif model == UserTOTPSecret:
                mock_query.filter.return_value.first.return_value = None
            return mock_query
        
        mock_db.query.side_effect = query_side_effect
        
        # Call method
        should_enforce, reason = await service.check_2fa_enforcement(user_id, org_id)
        
        # Assert
        assert should_enforce is True
        assert reason is not None
        assert "requires two-factor authentication" in reason.lower()
    
    @pytest.mark.asyncio
    async def test_check_2fa_enforcement_enforces_when_no_enabled_at_timestamp(
        self, service, mock_db, user_id, org_id
    ):
        """Test that check_2fa_enforcement enforces immediately when no timestamp is set"""
        # Create mock policy with 2FA required but no enabled_at timestamp
        mock_policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=True,
            enforce_2fa_grace_days=7,
            require_2fa_enabled_at=None  # No timestamp
        )
        
        # Mock database queries - no TOTP record (user doesn't have 2FA)
        def query_side_effect(model):
            mock_query = Mock()
            if model == OrganizationSecurityPolicy:
                mock_query.filter.return_value.first.return_value = mock_policy
            elif model == UserTOTPSecret:
                mock_query.filter.return_value.first.return_value = None
            return mock_query
        
        mock_db.query.side_effect = query_side_effect
        
        # Call method
        should_enforce, reason = await service.check_2fa_enforcement(user_id, org_id)
        
        # Assert
        assert should_enforce is True
        assert reason is not None
    
    @pytest.mark.asyncio
    async def test_user_has_2fa_enabled_returns_true_when_enabled(
        self, service, mock_db, user_id, org_id
    ):
        """Test that user_has_2fa_enabled returns True when user has 2FA enabled"""
        # Create mock TOTP record with 2FA enabled
        mock_totp = UserTOTPSecret(
            id=uuid.uuid4(),
            user_id=user_id,
            org_id=org_id,
            encrypted_secret="encrypted",
            is_enabled=True,
            verified_at=datetime.now(timezone.utc)
        )
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_totp
        mock_db.query.return_value = mock_query
        
        # Call method
        result = await service.user_has_2fa_enabled(user_id)
        
        # Assert
        assert result is True
    
    @pytest.mark.asyncio
    async def test_user_has_2fa_enabled_returns_false_when_not_enabled(
        self, service, mock_db, user_id, org_id
    ):
        """Test that user_has_2fa_enabled returns False when user doesn't have 2FA enabled"""
        # Create mock TOTP record with 2FA NOT enabled
        mock_totp = UserTOTPSecret(
            id=uuid.uuid4(),
            user_id=user_id,
            org_id=org_id,
            encrypted_secret="encrypted",
            is_enabled=False,
            verified_at=None
        )
        
        # Mock database query
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = mock_totp
        mock_db.query.return_value = mock_query
        
        # Call method
        result = await service.user_has_2fa_enabled(user_id)
        
        # Assert
        assert result is False
    
    @pytest.mark.asyncio
    async def test_user_has_2fa_enabled_returns_false_when_no_record(
        self, service, mock_db, user_id
    ):
        """Test that user_has_2fa_enabled returns False when no TOTP record exists"""
        # Mock database query to return None
        mock_query = Mock()
        mock_query.filter.return_value.first.return_value = None
        mock_db.query.return_value = mock_query
        
        # Call method
        result = await service.user_has_2fa_enabled(user_id)
        
        # Assert
        assert result is False
