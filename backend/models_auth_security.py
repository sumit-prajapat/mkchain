"""
Authentication & Security Models
Models for TOTP 2FA, password policies, and security features
"""
from sqlalchemy import Column, String, DateTime, Boolean, Integer, ForeignKey, Index, CheckConstraint, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from datetime import datetime
import uuid

from models import Base


class UserTOTPSecret(Base):
    """Stores encrypted TOTP secrets for two-factor authentication"""
    __tablename__ = "user_totp_secrets"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True)
    encrypted_secret = Column(String(255), nullable=False)  # Encrypted with Fernet
    is_enabled = Column(Boolean, default=False, nullable=False)
    verified_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    
    def __repr__(self):
        return f"<UserTOTPSecret user_id={self.user_id} enabled={self.is_enabled}>"


class UserBackupCode(Base):
    """Stores hashed backup codes for 2FA recovery"""
    __tablename__ = "user_backup_codes"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    code_hash = Column(String(255), nullable=False)  # bcrypt hash
    is_used = Column(Boolean, default=False, nullable=False)
    used_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    
    __table_args__ = (
        Index('idx_backup_codes_user_unused', 'user_id', 'is_used'),
    )
    
    def __repr__(self):
        return f"<UserBackupCode user_id={self.user_id} used={self.is_used}>"


class PasswordHistory(Base):
    """Password history for reuse prevention"""
    __tablename__ = "password_history"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)  # bcrypt hash
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False, index=True)
    
    __table_args__ = (
        Index('idx_password_history_user_created', 'user_id', 'created_at'),
    )
    
    def __repr__(self):
        return f"<PasswordHistory user_id={self.user_id} created_at={self.created_at}>"


class OrganizationSecurityPolicy(Base):
    """Organization-level security policies for 2FA and password requirements"""
    __tablename__ = "organization_security_policies"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, unique=True, index=True)
    
    # 2FA policy
    require_2fa = Column(Boolean, default=False, nullable=False)
    enforce_2fa_grace_days = Column(Integer, default=7, nullable=False)
    require_2fa_enabled_at = Column(DateTime(timezone=True))  # Track when mandatory 2FA was enabled for grace period
    
    # Password policy
    require_password_rotation = Column(Boolean, default=False, nullable=False)
    password_rotation_days = Column(Integer, default=90, nullable=False)
    
    # Session policy
    session_expiry_days = Column(Integer, default=7, nullable=False)
    
    # Metadata
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    updated_by = Column(UUID(as_uuid=True))
    
    def __repr__(self):
        return f"<OrganizationSecurityPolicy org_id={self.org_id} require_2fa={self.require_2fa}>"


class TOTPRecoveryCode(Base):
    """Stores time-limited recovery codes for 2FA email recovery"""
    __tablename__ = "totp_recovery_codes"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    code_hash = Column(String(255), nullable=False)  # bcrypt hash of recovery code
    is_used = Column(Boolean, default=False, nullable=False)
    used_at = Column(DateTime(timezone=True))
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    failed_attempts = Column(Integer, default=0, server_default="0", nullable=False)  # wrong guesses against this code
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index('idx_recovery_codes_user_unused', 'user_id', 'is_used'),
        Index('idx_recovery_codes_expires', 'expires_at'),
    )
    
    def __repr__(self):
        return f"<TOTPRecoveryCode user_id={self.user_id} used={self.is_used} expires_at={self.expires_at}>"


class APIKey(Base):
    """API keys for programmatic access with scoping and lifecycle management"""
    __tablename__ = "api_keys"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True)
    
    # Key identification and display
    name = Column(String(100), nullable=False)  # User-friendly name
    key_prefix = Column(String(20), nullable=False, index=True)  # e.g., mkc_abc12345 for display
    key_hash = Column(String(255), nullable=False, unique=True)  # bcrypt hash of full key
    
    # Permissions and scope
    scope = Column(String(50), nullable=False, default='full_access')  # read_only, full_access, custom
    custom_endpoints = Column(JSONB)  # List of allowed endpoints for custom scope
    
    # Status and lifecycle
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), index=True)  # Optional expiration
    last_used_at = Column(DateTime(timezone=True))
    
    # Audit trail
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    revoked_at = Column(DateTime(timezone=True))
    revoked_by = Column(UUID(as_uuid=True))
    
    __table_args__ = (
        Index('idx_api_keys_user_active', 'user_id', 'is_active'),
        Index('idx_api_keys_key_prefix', 'key_prefix'),
        CheckConstraint("scope IN ('read_only', 'full_access', 'custom')", name="check_api_key_scope"),
    )
    
    def __repr__(self):
        return f"<APIKey name={self.name} prefix={self.key_prefix} scope={self.scope}>"


class Session(Base):
    """User session tracking with device fingerprinting and activity monitoring"""
    __tablename__ = "sessions"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True)
    
    # Device information (parsed from user agent)
    ip_address = Column(String(45), nullable=False, index=True)  # IPv4 or IPv6
    user_agent = Column(Text)
    device_type = Column(String(50))  # mobile, desktop, tablet, unknown
    browser = Column(String(100))  # Chrome 120, Firefox 121, etc.
    os = Column(String(100))  # Windows 11, macOS 14, Android 13, etc.
    
    # Location (approximation from IP geolocation - optional)
    country = Column(String(100))
    city = Column(String(100))
    
    # Session state
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    last_activity_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True))
    
    __table_args__ = (
        Index('idx_sessions_user_active', 'user_id', 'is_active'),
        Index('idx_sessions_user_active_last_activity', 'user_id', 'is_active', 'last_activity_at'),
    )
    
    def __repr__(self):
        return f"<Session id={self.id} user_id={self.user_id} device_type={self.device_type} active={self.is_active}>"


class AuditEvent(Base):
    """Security audit events for compliance and investigation"""
    __tablename__ = "audit_events"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), index=True)  # Nullable for system events
    
    # Event classification
    event_type = Column(String(100), nullable=False, index=True)  # login_attempt, password_change, etc.
    event_category = Column(String(50), nullable=False, index=True)  # authentication, authorization, configuration
    
    # Context
    ip_address = Column(String(45), nullable=False, index=True)
    user_agent = Column(Text)
    event_metadata = Column(JSONB)  # Additional event-specific data
    
    # Result
    result = Column(String(20), nullable=False, index=True)  # success, failure, blocked
    severity = Column(String(20), nullable=False, index=True)  # info, warning, critical
    
    # Timestamp
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    
    __table_args__ = (
        Index('idx_audit_org_created', 'org_id', 'created_at'),
        Index('idx_audit_user_created', 'user_id', 'created_at'),
        Index('idx_audit_type_created', 'event_type', 'created_at'),
        CheckConstraint("result IN ('success', 'failure', 'blocked')", name="check_audit_result"),
        CheckConstraint("severity IN ('info', 'warning', 'critical')", name="check_audit_severity"),
    )
    
    def __repr__(self):
        return f"<AuditEvent type={self.event_type} result={self.result} created_at={self.created_at}>"


class IPWhitelist(Base):
    """IP whitelist rules for enterprise organizations"""
    __tablename__ = "ip_whitelists"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True)
    
    # IP range configuration
    ip_range = Column(String(100), nullable=False)  # CIDR notation (e.g., 192.168.1.0/24, 2001:db8::/32)
    description = Column(String(255))  # User-friendly description of the IP rule
    
    # Audit trail
    created_by = Column(UUID(as_uuid=True), nullable=False)  # User who created the rule
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    
    __table_args__ = (
        Index('idx_ip_whitelist_org', 'org_id'),
    )
    
    def __repr__(self):
        return f"<IPWhitelist org_id={self.org_id} ip_range={self.ip_range}>"
