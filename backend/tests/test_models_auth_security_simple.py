"""
Simple validation tests for authentication security ORM models
Tests that models can be imported and basic structure is correct
"""
import pytest
from uuid import uuid4
from datetime import datetime


def test_import_models():
    """Test that all auth security models can be imported"""
    from models_auth_security import (
        UserTOTPSecret,
        UserBackupCode,
        PasswordHistory,
        OrganizationSecurityPolicy,
        IPWhitelist
    )
    
    assert UserTOTPSecret is not None
    assert UserBackupCode is not None
    assert PasswordHistory is not None
    assert OrganizationSecurityPolicy is not None
    assert IPWhitelist is not None


def test_user_totp_secret_structure():
    """Test UserTOTPSecret model structure"""
    from models_auth_security import UserTOTPSecret
    
    # Check table name
    assert UserTOTPSecret.__tablename__ == "user_totp_secrets"
    
    # Check columns exist
    assert hasattr(UserTOTPSecret, 'id')
    assert hasattr(UserTOTPSecret, 'user_id')
    assert hasattr(UserTOTPSecret, 'org_id')
    assert hasattr(UserTOTPSecret, 'encrypted_secret')
    assert hasattr(UserTOTPSecret, 'is_enabled')
    assert hasattr(UserTOTPSecret, 'verified_at')
    assert hasattr(UserTOTPSecret, 'created_at')


def test_user_backup_code_structure():
    """Test UserBackupCode model structure"""
    from models_auth_security import UserBackupCode
    
    # Check table name
    assert UserBackupCode.__tablename__ == "user_backup_codes"
    
    # Check columns exist
    assert hasattr(UserBackupCode, 'id')
    assert hasattr(UserBackupCode, 'user_id')
    assert hasattr(UserBackupCode, 'code_hash')
    assert hasattr(UserBackupCode, 'is_used')
    assert hasattr(UserBackupCode, 'used_at')
    assert hasattr(UserBackupCode, 'created_at')


def test_password_history_structure():
    """Test PasswordHistory model structure"""
    from models_auth_security import PasswordHistory
    
    # Check table name
    assert PasswordHistory.__tablename__ == "password_history"
    
    # Check columns exist
    assert hasattr(PasswordHistory, 'id')
    assert hasattr(PasswordHistory, 'user_id')
    assert hasattr(PasswordHistory, 'password_hash')
    assert hasattr(PasswordHistory, 'created_at')


def test_organization_security_policy_structure():
    """Test OrganizationSecurityPolicy model structure"""
    from models_auth_security import OrganizationSecurityPolicy
    
    # Check table name
    assert OrganizationSecurityPolicy.__tablename__ == "organization_security_policies"
    
    # Check columns exist
    assert hasattr(OrganizationSecurityPolicy, 'id')
    assert hasattr(OrganizationSecurityPolicy, 'org_id')
    assert hasattr(OrganizationSecurityPolicy, 'require_2fa')
    assert hasattr(OrganizationSecurityPolicy, 'enforce_2fa_grace_days')
    assert hasattr(OrganizationSecurityPolicy, 'require_password_rotation')
    assert hasattr(OrganizationSecurityPolicy, 'password_rotation_days')
    assert hasattr(OrganizationSecurityPolicy, 'session_expiry_days')
    assert hasattr(OrganizationSecurityPolicy, 'updated_at')
    assert hasattr(OrganizationSecurityPolicy, 'updated_by')


def test_index_definitions():
    """Test that indexes are properly defined"""
    from models_auth_security import UserBackupCode, PasswordHistory
    
    # Check UserBackupCode has the idx_backup_codes_user_unused index
    backup_code_indexes = {idx.name for idx in UserBackupCode.__table__.indexes}
    assert 'idx_backup_codes_user_unused' in backup_code_indexes
    
    # Check PasswordHistory has the idx_password_history_user_created index
    password_history_indexes = {idx.name for idx in PasswordHistory.__table__.indexes}
    assert 'idx_password_history_user_created' in password_history_indexes


def test_model_repr_methods():
    """Test that __repr__ methods are defined"""
    from models_auth_security import (
        UserTOTPSecret,
        UserBackupCode,
        PasswordHistory,
        OrganizationSecurityPolicy,
        IPWhitelist
    )
    
    # All models should have __repr__ methods
    assert hasattr(UserTOTPSecret, '__repr__')
    assert hasattr(UserBackupCode, '__repr__')
    assert hasattr(PasswordHistory, '__repr__')
    assert hasattr(OrganizationSecurityPolicy, '__repr__')
    assert hasattr(IPWhitelist, '__repr__')


def test_default_values():
    """Test that default values are properly set in column definitions"""
    from models_auth_security import OrganizationSecurityPolicy
    
    # Check default values for security policy
    require_2fa_col = OrganizationSecurityPolicy.__table__.columns['require_2fa']
    assert require_2fa_col.default is not None
    
    enforce_2fa_grace_days_col = OrganizationSecurityPolicy.__table__.columns['enforce_2fa_grace_days']
    assert enforce_2fa_grace_days_col.default is not None
    
    require_password_rotation_col = OrganizationSecurityPolicy.__table__.columns['require_password_rotation']
    assert require_password_rotation_col.default is not None


def test_ip_whitelist_structure():
    """Test IPWhitelist model structure"""
    from models_auth_security import IPWhitelist
    
    # Check table name
    assert IPWhitelist.__tablename__ == "ip_whitelists"
    
    # Check columns exist
    assert hasattr(IPWhitelist, 'id')
    assert hasattr(IPWhitelist, 'org_id')
    assert hasattr(IPWhitelist, 'ip_range')
    assert hasattr(IPWhitelist, 'description')
    assert hasattr(IPWhitelist, 'created_by')
    assert hasattr(IPWhitelist, 'created_at')
    
    # Check that the index is defined
    ip_whitelist_indexes = {idx.name for idx in IPWhitelist.__table__.indexes}
    assert 'idx_ip_whitelist_org' in ip_whitelist_indexes


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
