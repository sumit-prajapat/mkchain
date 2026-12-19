"""
Authentication & Security Schemas
Pydantic schemas for 2FA, API keys, sessions, and security features
"""
from pydantic import BaseModel, Field, validator
from typing import Optional, List
from datetime import datetime
import uuid


# ============================================================================
# Two-Factor Authentication (2FA) Schemas
# ============================================================================

class TOTPSetupResponse(BaseModel):
    """Response when setting up 2FA - includes secret and QR code"""
    secret: str = Field(..., description="Base32 TOTP secret (shown only once)")
    qr_code_url: str = Field(..., description="Data URL for QR code image")
    backup_codes: List[str] = Field(..., description="List of 10 backup codes (shown only once)")
    
    class Config:
        json_schema_extra = {
            "example": {
                "secret": "JBSWY3DPEHPK3PXP",
                "qr_code_url": "data:image/png;base64,iVBORw0KGgoAAAANS...",
                "backup_codes": ["abc12345", "def67890", "ghi34567", "jkl90123", "mno45678"]
            }
        }


class TOTPEnableRequest(BaseModel):
    """Request to enable 2FA after setup"""
    code: str = Field(..., min_length=6, max_length=6, description="6-digit TOTP code")
    
    @validator('code')
    def validate_code_format(cls, v):
        if not v.isdigit():
            raise ValueError('Code must contain only digits')
        return v
    
    class Config:
        json_schema_extra = {
            "example": {
                "code": "123456"
            }
        }


class TOTPVerifyRequest(BaseModel):
    """Request to verify TOTP code during login"""
    code: str = Field(..., min_length=6, max_length=8, description="6-digit TOTP code or 8-character backup code")
    
    class Config:
        json_schema_extra = {
            "example": {
                "code": "123456"
            }
        }


class TOTPDisableRequest(BaseModel):
    """Request to disable 2FA"""
    password: str = Field(..., min_length=1, description="Current password for confirmation")
    
    class Config:
        json_schema_extra = {
            "example": {
                "password": "current_password"
            }
        }


class TOTPStatusResponse(BaseModel):
    """Response indicating 2FA status"""
    is_enabled: bool = Field(..., description="Whether 2FA is currently enabled")
    verified_at: Optional[datetime] = Field(None, description="When 2FA was last verified")
    
    class Config:
        json_schema_extra = {
            "example": {
                "is_enabled": True,
                "verified_at": "2024-01-15T10:30:00Z"
            }
        }


class AuthSuccessResponse(BaseModel):
    """Response for successful authentication operations"""
    success: bool = Field(True, description="Operation success status")
    message: str = Field(..., description="Success message")
    session_id: Optional[str] = Field(None, description="Session ID if applicable")
    
    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "message": "Two-factor authentication enabled successfully"
            }
        }


class BackupCodesResponse(BaseModel):
    """Response when regenerating backup codes"""
    backup_codes: List[str] = Field(..., description="List of 10 new backup codes")
    
    class Config:
        json_schema_extra = {
            "example": {
                "backup_codes": ["abc12345", "def67890", "ghi34567", "jkl90123", "mno45678"]
            }
        }


# ============================================================================
# Password Policy Schemas
# ============================================================================

class PasswordValidateRequest(BaseModel):
    """Request to validate password strength and breach status"""
    password: str = Field(..., min_length=1, max_length=100)
    
    class Config:
        json_schema_extra = {
            "example": {
                "password": "NewP@ssw0rd123"
            }
        }


class PasswordRequirementsMet(BaseModel):
    """Password complexity requirements status"""
    min_length: bool
    max_length: bool
    uppercase: bool
    lowercase: bool
    number: bool
    special_char: bool


class PasswordValidateResponse(BaseModel):
    """Response for password validation"""
    valid: bool = Field(..., description="Whether password meets all requirements")
    strength: str = Field(..., description="Password strength: weak, fair, strong, very strong")
    strength_score: int = Field(..., ge=0, le=100, description="Password strength score 0-100")
    is_breached: bool = Field(..., description="Whether password appears in breach databases")
    breach_count: int = Field(..., description="Number of times found in breaches")
    requirements_met: PasswordRequirementsMet
    feedback: List[str] = Field(default=[], description="List of improvement suggestions")
    
    class Config:
        json_schema_extra = {
            "example": {
                "valid": True,
                "strength": "strong",
                "strength_score": 75,
                "is_breached": False,
                "breach_count": 0,
                "requirements_met": {
                    "min_length": True,
                    "max_length": True,
                    "uppercase": True,
                    "lowercase": True,
                    "number": True,
                    "special_char": True
                },
                "feedback": []
            }
        }


class PasswordBreachResponse(BaseModel):
    """Response for password breach check"""
    is_breached: bool = Field(..., description="Whether password found in breaches")
    breach_count: int = Field(..., description="Number of times found in breaches")
    warning: Optional[str] = Field(None, description="Warning message if breached")
    
    class Config:
        json_schema_extra = {
            "example": {
                "is_breached": True,
                "breach_count": 86453,
                "warning": "This password has appeared in 86,453 data breaches. We strongly recommend choosing a different password."
            }
        }


# ============================================================================
# API Key Schemas
# ============================================================================

class APIKeyCreateRequest(BaseModel):
    """Request to create a new API key"""
    name: str = Field(..., min_length=1, max_length=100, description="Descriptive name for the API key")
    scope: str = Field("full_access", description="Access scope: read_only, full_access, or custom")
    custom_endpoints: Optional[List[str]] = Field(None, description="List of allowed endpoints for custom scope")
    expires_at: Optional[datetime] = Field(None, description="Optional expiry date")
    
    @validator('scope')
    def validate_scope(cls, v):
        valid_scopes = ['read_only', 'full_access', 'custom']
        if v not in valid_scopes:
            raise ValueError(f'Scope must be one of: {", ".join(valid_scopes)}')
        return v
    
    class Config:
        json_schema_extra = {
            "example": {
                "name": "CI/CD Pipeline",
                "scope": "read_only",
                "expires_at": "2025-12-31T23:59:59Z"
            }
        }


class APIKeyResponse(BaseModel):
    """Response when creating an API key"""
    id: str = Field(..., description="API key ID")
    key: Optional[str] = Field(None, description="Full API key (only shown once at creation)")
    prefix: str = Field(..., description="API key prefix for identification")
    name: str
    scope: str
    expires_at: Optional[datetime]
    created_at: datetime
    last_used_at: Optional[datetime]
    warning: Optional[str] = Field(None, description="Warning about key security")
    
    class Config:
        from_attributes = True
        json_schema_extra = {
            "example": {
                "id": "uuid",
                "key": "mkc_abc12345_def67890ghij12345klmn67890pqrs34567tuvw...",
                "prefix": "mkc_abc12345",
                "name": "CI/CD Pipeline",
                "scope": "read_only",
                "expires_at": "2025-12-31T23:59:59Z",
                "created_at": "2024-01-01T00:00:00Z",
                "warning": "This key will only be shown once. Save it securely."
            }
        }


class APIKeyInfo(BaseModel):
    """API key information for listing (without full key)"""
    id: str
    prefix: str
    name: str
    scope: str
    last_used_at: Optional[datetime]
    expires_at: Optional[datetime]
    created_at: datetime
    
    class Config:
        from_attributes = True


class APIKeyListResponse(BaseModel):
    """Response for listing API keys"""
    keys: List[APIKeyInfo]


# ============================================================================
# Session Management Schemas
# ============================================================================

class SessionInfo(BaseModel):
    """Session information"""
    id: str
    device_type: Optional[str] = Field(None, description="Device type: mobile, desktop, tablet")
    browser: Optional[str] = Field(None, description="Browser name and version")
    os: Optional[str] = Field(None, description="Operating system")
    ip_address: str
    location: Optional[str] = Field(None, description="Approximate location: City, Country")
    created_at: datetime
    last_activity_at: datetime
    expires_at: datetime
    is_current: bool = Field(False, description="Whether this is the current session")
    
    class Config:
        from_attributes = True
        json_schema_extra = {
            "example": {
                "id": "uuid",
                "device_type": "desktop",
                "browser": "Chrome 120",
                "os": "Windows 11",
                "ip_address": "192.168.1.1",
                "location": "San Francisco, US",
                "created_at": "2024-01-01T00:00:00Z",
                "last_activity_at": "2024-01-15T14:30:00Z",
                "expires_at": "2024-01-08T00:00:00Z",
                "is_current": True
            }
        }


class SessionListResponse(BaseModel):
    """Response for listing sessions"""
    sessions: List[SessionInfo]


class SessionRevokeResponse(BaseModel):
    """Response for session revocation"""
    success: bool = True
    revoked_count: Optional[int] = Field(None, description="Number of sessions revoked")
    message: str
    
    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "revoked_count": 3,
                "message": "All sessions revoked except current"
            }
        }


# ============================================================================
# Audit Log Schemas
# ============================================================================

class AuditEventResponse(BaseModel):
    """Audit event information"""
    id: str
    event_type: str
    event_category: str
    user_id: Optional[str]
    ip_address: str
    user_agent: Optional[str]
    metadata: Optional[dict]
    result: str  # success, failure, blocked
    severity: str  # info, warning, critical
    created_at: datetime
    
    class Config:
        from_attributes = True


class AuditLogListResponse(BaseModel):
    """Response for audit log listing"""
    logs: List[AuditEventResponse]
    pagination: dict
    
    class Config:
        json_schema_extra = {
            "example": {
                "logs": [{
                    "id": "uuid",
                    "event_type": "login_success",
                    "event_category": "authentication",
                    "user_id": "uuid",
                    "ip_address": "192.168.1.1",
                    "result": "success",
                    "severity": "info",
                    "metadata": {"mfa_used": True},
                    "created_at": "2024-01-15T10:30:00Z"
                }],
                "pagination": {
                    "page": 1,
                    "page_size": 50,
                    "total_pages": 10,
                    "total_count": 487
                }
            }
        }


class AuditLogExportRequest(BaseModel):
    """Request to export audit logs"""
    event_type: Optional[str] = Field(None, description="Filter by event type")
    user_id: Optional[str] = Field(None, description="Filter by user ID")
    start_date: Optional[datetime] = Field(None, description="Start of date range")
    end_date: Optional[datetime] = Field(None, description="End of date range")
    result: Optional[str] = Field(None, description="Filter by result: success, failure, blocked")
    severity: Optional[str] = Field(None, description="Filter by severity: info, warning, critical")
    
    @validator('result')
    def validate_result(cls, v):
        if v and v not in ['success', 'failure', 'blocked']:
            raise ValueError('Result must be one of: success, failure, blocked')
        return v
    
    @validator('severity')
    def validate_severity(cls, v):
        if v and v not in ['info', 'warning', 'critical']:
            raise ValueError('Severity must be one of: info, warning, critical')
        return v
    
    class Config:
        json_schema_extra = {
            "example": {
                "event_type": "login_attempt",
                "start_date": "2024-01-01T00:00:00Z",
                "end_date": "2024-01-31T23:59:59Z"
            }
        }


# ============================================================================
# Organization Security Policy Schemas
# ============================================================================

class SecurityPolicyResponse(BaseModel):
    """Organization security policy"""
    require_2fa: bool
    enforce_2fa_grace_days: int
    require_password_rotation: bool
    password_rotation_days: int
    session_expiry_days: int
    updated_at: datetime
    updated_by: Optional[str]
    
    class Config:
        from_attributes = True


class SecurityPolicyUpdateRequest(BaseModel):
    """Request to update security policy"""
    require_2fa: Optional[bool] = None
    enforce_2fa_grace_days: Optional[int] = Field(None, ge=0, le=30)
    require_password_rotation: Optional[bool] = None
    password_rotation_days: Optional[int] = Field(None, ge=30, le=365)
    session_expiry_days: Optional[int] = Field(None, ge=1, le=30)


# ============================================================================
# IP Whitelist Schemas
# ============================================================================

class IPWhitelistAddRequest(BaseModel):
    """Request to add IP whitelist rule"""
    ip_range: str = Field(..., description="IP address or CIDR range")
    description: Optional[str] = Field(None, max_length=255)
    
    class Config:
        json_schema_extra = {
            "example": {
                "ip_range": "192.168.1.0/24",
                "description": "Office Network"
            }
        }


class IPWhitelistRuleResponse(BaseModel):
    """IP whitelist rule information"""
    id: str
    ip_range: str
    description: Optional[str]
    created_by: str
    created_at: datetime
    
    class Config:
        from_attributes = True


class IPWhitelistListResponse(BaseModel):
    """Response for IP whitelist listing"""
    rules: List[IPWhitelistRuleResponse]


# ============================================================================
# 2FA Recovery via Email Schemas
# ============================================================================

class TOTPRecoveryRequestRequest(BaseModel):
    """Request to initiate 2FA recovery via email"""
    email: str = Field(..., description="User's registered email address")
    
    class Config:
        json_schema_extra = {
            "example": {
                "email": "user@example.com"
            }
        }


class TOTPRecoveryRequestResponse(BaseModel):
    """Response for recovery request"""
    success: bool
    message: str
    expires_in_minutes: int
    
    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "message": "Recovery code sent to your email",
                "expires_in_minutes": 10
            }
        }


class TOTPRecoveryVerifyRequest(BaseModel):
    """Request to verify recovery code and reset 2FA"""
    email: str = Field(..., description="User's registered email address")
    recovery_code: str = Field(..., description="6-digit recovery code from email")
    new_password: str = Field(..., description="New password to set")
    
    class Config:
        json_schema_extra = {
            "example": {
                "email": "user@example.com",
                "recovery_code": "123456",
                "new_password": "NewSecureP@ss123"
            }
        }


# ============================================================================
# Error Response Schema
# ============================================================================

class ErrorResponse(BaseModel):
    """Standard error response"""
    error: str = Field(..., description="Error code")
    message: str = Field(..., description="Human-readable error message")
    details: Optional[dict] = Field(None, description="Additional error details")
    request_id: Optional[str] = Field(None, description="Request ID for tracking")
    
    class Config:
        json_schema_extra = {
            "example": {
                "error": "invalid_2fa_code",
                "message": "The code you entered is incorrect",
                "details": {"attempts_remaining": 4}
            }
        }


# ============================================================================
# Audit Event Logging Schemas
# ============================================================================

class LoginAttemptLogRequest(BaseModel):
    """Request to log a login attempt (success or failure)"""
    org_id: uuid.UUID = Field(..., description="Organization UUID")
    user_id: Optional[uuid.UUID] = Field(None, description="User UUID (if login was successful)")
    email: Optional[str] = Field(None, description="Email address used for login attempt")
    success: bool = Field(..., description="Whether login was successful")
    reason: Optional[str] = Field(None, description="Reason for failure (if applicable)")
    
    class Config:
        json_schema_extra = {
            "example": {
                "org_id": "123e4567-e89b-12d3-a456-426614174000",
                "user_id": "987fcdeb-51a2-43f7-8d3e-123456789abc",
                "email": "user@example.com",
                "success": True,
                "reason": None
            }
        }


class LogoutLogRequest(BaseModel):
    """Request to log a logout event"""
    session_id: Optional[str] = Field(None, description="Session ID that was logged out (if available)")
    
    class Config:
        json_schema_extra = {
            "example": {
                "session_id": "abc12345-6789-def0-1234-56789abcdef0"
            }
        }


class PasswordChangeLogRequest(BaseModel):
    """Request to log a password change event"""
    password_strength: Optional[str] = Field(None, description="Strength of new password (weak/fair/strong/very strong)")
    forced_by_policy: bool = Field(False, description="Whether change was forced by password rotation policy")
    
    class Config:
        json_schema_extra = {
            "example": {
                "password_strength": "strong",
                "forced_by_policy": False
            }
        }
