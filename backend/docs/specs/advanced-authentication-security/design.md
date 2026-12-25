# Technical Design: Advanced Authentication & Security

## Overview

### Purpose

This document outlines the technical design for implementing comprehensive authentication and security enhancements for the MKChain blockchain forensics platform. The feature extends the existing Supabase email/password authentication with multi-factor authentication (TOTP-based 2FA), API key management, advanced rate limiting, session management, IP whitelisting, password policies, and comprehensive audit trails.

### Goals

1. **Enhanced Security**: Add multi-factor authentication, password policies, and breach detection to strengthen user account security
2. **Programmatic Access**: Enable secure API key management with scoping and lifecycle controls
3. **Abuse Prevention**: Implement sophisticated rate limiting at organization, endpoint, and IP levels
4. **Visibility**: Provide session tracking and comprehensive audit logging for security monitoring
5. **Enterprise Features**: Support IP whitelisting and mandatory 2FA policies for enterprise organizations
6. **Backwards Compatibility**: Maintain seamless integration with existing Supabase authentication
7. **Performance**: Achieve sub-500ms authentication latency with distributed caching

### Key Features

- **TOTP-based 2FA** with backup codes and email recovery
- **API Key Management** with scoping (read-only, full access, custom endpoints)
- **Multi-tier Rate Limiting** (per organization tier, per endpoint, per IP)
- **Session Management** with device tracking and concurrent session limits
- **IP Whitelisting** for enterprise organizations
- **Password Policies** with complexity requirements, breach detection, and history tracking
- **Audit Logging** with 90-day to 1-year retention based on tier
- **Organization-level Security Policies** (mandatory 2FA, password rotation)

### Non-Goals

- Replace Supabase authentication (we extend it, not replace it)
- Implement biometric authentication
- Support third-party OAuth providers beyond what Supabase provides
- Real-time intrusion detection system
- Custom RBAC beyond existing organization roles

---

## Architecture

### High-Level System Architecture

```mermaid
graph TB
    subgraph "Client Layer"
        WebApp[React Frontend]
        APIClient[API Clients]
    end
    
    subgraph "API Gateway Layer"
        Gateway[FastAPI Gateway]
        AuthMW[Auth Middleware]
        RateLimitMW[Rate Limit Middleware]
        APIKeyMW[API Key Middleware]
    end
    
    subgraph "Service Layer"
        TOTPSvc[TOTP Service]
        APIKeySvc[API Key Manager]
        SessionSvc[Session Manager]
        RateLimitSvc[Rate Limiter]
        IPWhitelistSvc[IP Whitelist Manager]
        PasswordSvc[Password Policy Engine]
        AuditSvc[Audit Logger]
    end
    
    subgraph "Data Layer"
        PostgreSQL[(PostgreSQL/Supabase)]
        Redis[(Redis Cache)]
    end
    
    subgraph "External Services"
        SupabaseAuth[Supabase Auth]
        HIBP[HaveIBeenPwned API]
    end
    
    WebApp --> Gateway
    APIClient --> Gateway
    Gateway --> AuthMW
    AuthMW --> RateLimitMW
    RateLimitMW --> APIKeyMW
    
    AuthMW --> SupabaseAuth
    AuthMW --> TOTPSvc
    AuthMW --> SessionSvc
    
    APIKeyMW --> APIKeySvc
    RateLimitMW --> RateLimitSvc
    
    TOTPSvc --> PostgreSQL
    APIKeySvc --> PostgreSQL
    SessionSvc --> PostgreSQL
    SessionSvc --> Redis
    RateLimitSvc --> Redis
    IPWhitelistSvc --> PostgreSQL
    PasswordSvc --> PostgreSQL
    PasswordSvc --> HIBP
    AuditSvc --> PostgreSQL
    
    style WebApp fill:#e1f5ff
    style Gateway fill:#fff4e6
    style PostgreSQL fill:#f3e5f5
    style Redis fill:#ffebee
```

### Request Flow

#### Standard Authentication Flow

```mermaid
sequenceDiagram
    participant Client
    participant Gateway
    participant AuthMW
    participant TOTPSvc
    participant SessionSvc
    participant AuditSvc
    participant Supabase
    participant DB
    
    Client->>Gateway: POST /login {email, password}
    Gateway->>AuthMW: Validate credentials
    AuthMW->>Supabase: Verify email/password
    Supabase-->>AuthMW: JWT token
    
    alt 2FA Enabled
        AuthMW->>DB: Check 2FA status
        DB-->>AuthMW: 2FA enabled
        AuthMW-->>Client: 401 + require_2fa
        Client->>Gateway: POST /2fa/verify {code}
        Gateway->>TOTPSvc: Validate TOTP
        TOTPSvc->>DB: Get secret
        TOTPSvc-->>Gateway: Valid
    end
    
    Gateway->>SessionSvc: Create session
    SessionSvc->>DB: Store session
    SessionSvc->>AuditSvc: Log login
    AuditSvc->>DB: Store audit event
    
    Gateway-->>Client: 200 + JWT + session_id
```

#### API Key Authentication Flow

```mermaid
sequenceDiagram
    participant Client
    participant Gateway
    participant APIKeyMW
    participant APIKeySvc
    participant RateLimitMW
    participant RateLimitSvc
    participant AuditSvc
    
    Client->>Gateway: GET /api/analyses<br/>Authorization: Bearer mkc_xxx_yyy
    Gateway->>APIKeyMW: Extract API key
    APIKeyMW->>APIKeySvc: Validate key
    APIKeySvc->>DB: Get hashed key
    
    alt Key Invalid
        APIKeySvc-->>APIKeyMW: Invalid
        APIKeyMW->>AuditSvc: Log failed attempt
        APIKeyMW-->>Client: 401 Unauthorized
    end
    
    APIKeySvc->>APIKeySvc: Check expiry
    APIKeySvc->>APIKeySvc: Check scope
    
    alt Scope Mismatch
        APIKeySvc-->>APIKeyMW: Forbidden
        APIKeyMW->>AuditSvc: Log forbidden
        APIKeyMW-->>Client: 403 Forbidden
    end
    
    APIKeySvc-->>APIKeyMW: Valid + org_id
    APIKeyMW->>RateLimitMW: Continue with org_id
    RateLimitMW->>RateLimitSvc: Check limits
    RateLimitSvc->>Redis: Get counter
    
    alt Rate Limit Exceeded
        RateLimitSvc-->>RateLimitMW: Exceeded
        RateLimitMW-->>Client: 429 + Retry-After
    end
    
    RateLimitSvc->>Redis: Increment counter
    RateLimitMW->>Gateway: Continue to handler
    Gateway-->>Client: 200 + response
```

### Component Architecture

The system follows a service-oriented architecture with clear separation of concerns:

1. **Middleware Layer**: Request interceptors for auth validation, rate limiting, and API key verification
2. **Service Layer**: Business logic for security features (TOTP, sessions, rate limiting, etc.)
3. **Data Layer**: PostgreSQL for persistent storage, Redis for high-performance caching
4. **External Integration**: Supabase Auth for base authentication, HIBP for breach detection

---

## Components and Interfaces

### 1. TOTP Service

**Responsibility**: Generate, validate, and manage TOTP secrets for two-factor authentication

**Class Design**:

```python
class TOTPService:
    """Service for TOTP-based two-factor authentication"""
    
    def __init__(self, db: Session):
        self.db = db
        self.issuer_name = "MKChain"
    
    async def setup_totp(self, user_id: UUID, org_id: UUID) -> TOTPSetupResponse:
        """
        Generate TOTP secret and QR code for user
        
        Returns:
            TOTPSetupResponse with secret, qr_code_url, backup_codes
        """
        pass
    
    async def verify_totp_code(self, user_id: UUID, code: str) -> bool:
        """
        Validate TOTP code against stored secret
        
        Uses 30-second window with 1 time-step tolerance (±30s)
        Implements timing attack protection
        """
        pass
    
    async def verify_backup_code(self, user_id: UUID, code: str) -> bool:
        """
        Validate backup code and invalidate if valid
        
        Uses constant-time comparison
        """
        pass
    
    async def enable_totp(self, user_id: UUID, verification_code: str) -> bool:
        """Enable TOTP after successful verification"""
        pass
    
    async def disable_totp(self, user_id: UUID, password: str) -> bool:
        """Disable TOTP with password confirmation"""
        pass
    
    async def generate_backup_codes(self, user_id: UUID) -> List[str]:
        """Generate 10 backup codes (8 characters each)"""
        pass
    
    async def check_2fa_status(self, user_id: UUID) -> bool:
        """Check if user has 2FA enabled"""
        pass
```

**Data Models**:

```python
class UserTOTPSecret(Base):
    """Stores encrypted TOTP secrets"""
    __tablename__ = "user_totp_secrets"
    
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID, nullable=False, unique=True, index=True)
    org_id = Column(UUID, ForeignKey("organizations.id"), nullable=False)
    encrypted_secret = Column(String(255), nullable=False)  # Encrypted with Fernet
    is_enabled = Column(Boolean, default=False)
    verified_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
class UserBackupCode(Base):
    """Stores hashed backup codes"""
    __tablename__ = "user_backup_codes"
    
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID, nullable=False, index=True)
    code_hash = Column(String(255), nullable=False)  # bcrypt hash
    is_used = Column(Boolean, default=False)
    used_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    __table_args__ = (
        Index('idx_backup_codes_user_unused', 'user_id', 'is_used'),
    )
```

**Dependencies**:
- `pyotp`: TOTP generation and validation
- `qrcode`: QR code image generation
- `cryptography.fernet`: Secret encryption
- `bcrypt`: Backup code hashing

**Interface**:

```python
# Setup 2FA
POST /api/auth/2fa/setup
Response: {
    "secret": "JBSWY3DPEHPK3PXP",  # Shown once
    "qr_code_url": "data:image/png;base64,...",
    "backup_codes": ["abc12345", "def67890", ...]  # Shown once
}

# Verify and enable 2FA
POST /api/auth/2fa/enable
Body: {"code": "123456"}
Response: {"success": true}

# Verify TOTP during login
POST /api/auth/2fa/verify
Body: {"code": "123456"}
Response: {"success": true, "session_id": "..."}

# Disable 2FA
POST /api/auth/2fa/disable
Body: {"password": "current_password"}
Response: {"success": true}
```

---

### 2. API Key Manager

**Responsibility**: Generate, validate, scope, and manage API keys for programmatic access

**Class Design**:

```python
class APIKeyManager:
    """Service for API key lifecycle management"""
    
    def __init__(self, db: Session):
        self.db = db
        self.key_length = 64
        self.prefix_length = 8
    
    async def create_api_key(
        self, 
        user_id: UUID, 
        org_id: UUID,
        name: str,
        scope: str = "full_access",
        custom_endpoints: Optional[List[str]] = None,
        expires_at: Optional[datetime] = None
    ) -> APIKeyResponse:
        """
        Generate new API key with specified scope
        
        Format: mkc_{prefix}_{secret}
        Returns full key once, stores hashed version
        """
        pass
    
    async def validate_api_key(self, key: str) -> Optional[APIKeyContext]:
        """
        Validate API key and return context
        
        Returns:
            APIKeyContext with user_id, org_id, scope, or None if invalid
        """
        pass
    
    async def check_scope_permission(self, key_id: UUID, endpoint: str, method: str) -> bool:
        """Check if API key has permission for endpoint/method"""
        pass
    
    async def revoke_api_key(self, key_id: UUID, user_id: UUID) -> bool:
        """Revoke API key (soft delete)"""
        pass
    
    async def list_user_keys(self, user_id: UUID) -> List[APIKeyInfo]:
        """List all active keys for user with metadata"""
        pass
    
    async def update_last_used(self, key_id: UUID) -> None:
        """Update last_used_at timestamp"""
        pass
    
    async def cleanup_expired_keys(self) -> int:
        """Background job to revoke expired keys"""
        pass
```

**Data Models**:

```python
class APIKey(Base):
    """API keys for programmatic access"""
    __tablename__ = "api_keys"
    
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID, nullable=False, index=True)
    org_id = Column(UUID, ForeignKey("organizations.id"), nullable=False, index=True)
    
    name = Column(String(100), nullable=False)  # User-friendly name
    key_prefix = Column(String(20), nullable=False, index=True)  # mkc_abc12345
    key_hash = Column(String(255), nullable=False, unique=True)  # bcrypt hash of full key
    
    scope = Column(String(50), nullable=False)  # read_only, full_access, custom
    custom_endpoints = Column(JSONB)  # List of allowed endpoints for custom scope
    
    is_active = Column(Boolean, default=True, index=True)
    expires_at = Column(DateTime(timezone=True), index=True)
    last_used_at = Column(DateTime(timezone=True))
    
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    revoked_at = Column(DateTime(timezone=True))
    revoked_by = Column(UUID)
    
    __table_args__ = (
        Index('idx_api_keys_user_active', 'user_id', 'is_active'),
        CheckConstraint("scope IN ('read_only', 'full_access', 'custom')", name="check_api_key_scope"),
    )
```

**Scoping Rules**:

- `read_only`: GET requests only
- `full_access`: All HTTP methods
- `custom`: Specific endpoints defined in `custom_endpoints` JSON array

**Interface**:

```python
# Create API key
POST /api/auth/api-keys
Body: {
    "name": "CI/CD Pipeline",
    "scope": "read_only",
    "expires_at": "2025-12-31T23:59:59Z"  # Optional
}
Response: {
    "key": "mkc_abc12345_def67890...xyz",  # Full key shown once
    "prefix": "mkc_abc12345",
    "name": "CI/CD Pipeline",
    "scope": "read_only",
    "expires_at": "2025-12-31T23:59:59Z",
    "created_at": "2024-01-01T00:00:00Z"
}

# List API keys
GET /api/auth/api-keys
Response: {
    "keys": [
        {
            "id": "uuid",
            "prefix": "mkc_abc12345",
            "name": "CI/CD Pipeline",
            "scope": "read_only",
            "last_used_at": "2024-06-15T14:30:00Z",
            "expires_at": "2025-12-31T23:59:59Z",
            "created_at": "2024-01-01T00:00:00Z"
        }
    ]
}

# Revoke API key
DELETE /api/auth/api-keys/{key_id}
Response: {"success": true}
```

---

### 3. Rate Limiter

**Responsibility**: Enforce multi-tier rate limiting (organization tier, endpoint-specific, IP-based)

**Class Design**:

```python
class RateLimiter:
    """Distributed rate limiting with Redis backend"""
    
    def __init__(self, redis_client: Redis, db: Session):
        self.redis = redis_client
        self.db = db
    
    async def check_rate_limit(
        self, 
        identifier: str,  # org_id, ip_address, or user_id
        limit_type: str,  # "tier", "endpoint", "ip"
        endpoint: Optional[str] = None
    ) -> RateLimitResult:
        """
        Check if request is within rate limit
        
        Returns:
            RateLimitResult with allowed, remaining, reset_at
        """
        pass
    
    async def increment_counter(
        self, 
        identifier: str, 
        limit_type: str,
        window_seconds: int
    ) -> None:
        """Increment rate limit counter using sliding window"""
        pass
    
    async def get_tier_limits(self, org_id: UUID) -> TierLimits:
        """Get rate limits for organization's subscription tier"""
        pass
    
    async def get_endpoint_limits(self, endpoint: str) -> Optional[EndpointLimits]:
        """Get endpoint-specific rate limits if defined"""
        pass
    
    async def reset_counter(self, identifier: str, limit_type: str) -> None:
        """Reset rate limit counter (admin function)"""
        pass
```

**Rate Limit Tiers**:

```python
TIER_LIMITS = {
    "free": {
        "requests_per_minute": 10,
        "requests_per_hour": 100,
        "requests_per_day": 1000,
    },
    "pro": {
        "requests_per_minute": 60,
        "requests_per_hour": 1000,
        "requests_per_day": 10000,
    },
    "enterprise": {
        "requests_per_minute": 300,
        "requests_per_hour": 5000,
        "requests_per_day": -1,  # Unlimited
    }
}

ENDPOINT_LIMITS = {
    "/api/analysis/analyze": {
        "requests_per_minute": 5,
        "requests_per_hour": 50,
    },
    "/api/reports/generate": {
        "requests_per_minute": 2,
        "requests_per_hour": 10,
    }
}

IP_LIMITS = {
    "requests_per_minute": 20,
    "requests_per_hour": 200,
}
```

**Redis Key Schema**:

```
# Sliding window counters
ratelimit:org:{org_id}:minute:{timestamp} -> counter
ratelimit:org:{org_id}:hour:{timestamp} -> counter
ratelimit:endpoint:{endpoint}:{org_id}:minute:{timestamp} -> counter
ratelimit:ip:{ip_address}:minute:{timestamp} -> counter

# TTL: window duration + 60 seconds buffer
```

**Interface** (Middleware):

```python
# Rate limit headers in response
X-RateLimit-Limit: 60
X-RateLimit-Remaining: 45
X-RateLimit-Reset: 1672531200

# When exceeded
HTTP 429 Too Many Requests
Retry-After: 30
{
    "error": "rate_limit_exceeded",
    "message": "Rate limit exceeded: 60 requests per minute",
    "retry_after_seconds": 30,
    "limit": 60,
    "remaining": 0,
    "reset_at": "2024-01-01T00:01:00Z"
}
```

---

### 4. Session Manager

**Responsibility**: Track user sessions, device information, and enforce concurrent session limits

**Class Design**:

```python
class SessionManager:
    """Service for session lifecycle and device tracking"""
    
    def __init__(self, db: Session, redis_client: Redis):
        self.db = db
        self.redis = redis_client
        self.default_expiry_days = 7
    
    async def create_session(
        self, 
        user_id: UUID,
        org_id: UUID,
        ip_address: str,
        user_agent: str
    ) -> SessionInfo:
        """
        Create new session with device fingerprinting
        
        Enforces concurrent session limits based on tier
        """
        pass
    
    async def get_active_sessions(self, user_id: UUID) -> List[SessionInfo]:
        """List all active sessions for user"""
        pass
    
    async def validate_session(self, session_id: UUID) -> Optional[SessionContext]:
        """Validate session and return context (cached in Redis)"""
        pass
    
    async def update_last_activity(self, session_id: UUID) -> None:
        """Update last_activity_at timestamp"""
        pass
    
    async def revoke_session(self, session_id: UUID, user_id: UUID) -> bool:
        """Revoke specific session"""
        pass
    
    async def revoke_all_sessions(self, user_id: UUID, except_session_id: Optional[UUID] = None) -> int:
        """Revoke all user sessions except specified one"""
        pass
    
    async def cleanup_expired_sessions(self) -> int:
        """Background job to remove expired sessions"""
        pass
    
    async def enforce_concurrent_limit(self, user_id: UUID, org_id: UUID) -> None:
        """Terminate oldest sessions if limit exceeded"""
        pass
```

**Data Models**:

```python
class Session(Base):
    """User session tracking"""
    __tablename__ = "sessions"
    
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID, nullable=False, index=True)
    org_id = Column(UUID, ForeignKey("organizations.id"), nullable=False, index=True)
    
    # Device information
    ip_address = Column(String(45), nullable=False)  # IPv4 or IPv6
    user_agent = Column(Text)
    device_type = Column(String(50))  # mobile, desktop, tablet
    browser = Column(String(100))
    os = Column(String(100))
    
    # Location (approximation from IP)
    country = Column(String(100))
    city = Column(String(100))
    
    # Session state
    is_active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    last_activity_at = Column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True))
    
    __table_args__ = (
        Index('idx_sessions_user_active', 'user_id', 'is_active', 'last_activity_at'),
    )
```

**Concurrent Session Limits**:

```python
SESSION_LIMITS = {
    "free": 2,
    "pro": 5,
    "enterprise": 10
}
```

**Interface**:

```python
# List active sessions
GET /api/auth/sessions
Response: {
    "sessions": [
        {
            "id": "uuid",
            "device_type": "desktop",
            "browser": "Chrome 120",
            "os": "Windows 11",
            "ip_address": "192.168.1.1",
            "location": "San Francisco, US",
            "created_at": "2024-01-01T00:00:00Z",
            "last_activity_at": "2024-01-15T14:30:00Z",
            "is_current": true
        }
    ]
}

# Revoke session
DELETE /api/auth/sessions/{session_id}
Response: {"success": true}

# Revoke all sessions
POST /api/auth/sessions/revoke-all
Response: {"revoked_count": 3}
```

---

### 5. IP Whitelist Manager

**Responsibility**: Manage and enforce IP-based access controls for enterprise organizations

**Class Design**:

```python
class IPWhitelistManager:
    """Service for IP whitelist management"""
    
    def __init__(self, db: Session):
        self.db = db
    
    async def add_ip_rule(
        self, 
        org_id: UUID, 
        ip_range: str,  # IP address or CIDR
        description: str
    ) -> IPWhitelistRule:
        """Add IP whitelist rule"""
        pass
    
    async def remove_ip_rule(self, rule_id: UUID, org_id: UUID) -> bool:
        """Remove IP whitelist rule"""
        pass
    
    async def check_ip_allowed(self, org_id: UUID, ip_address: str) -> bool:
        """Check if IP is whitelisted for organization"""
        pass
    
    async def list_ip_rules(self, org_id: UUID) -> List[IPWhitelistRule]:
        """List all IP rules for organization"""
        pass
    
    async def is_whitelisting_enabled(self, org_id: UUID) -> bool:
        """Check if organization has IP whitelisting enabled"""
        pass
```

**Data Models**:

```python
class IPWhitelist(Base):
    """IP whitelist rules for enterprise organizations"""
    __tablename__ = "ip_whitelists"
    
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID, ForeignKey("organizations.id"), nullable=False, index=True)
    
    ip_range = Column(String(100), nullable=False)  # CIDR notation
    description = Column(String(255))
    
    created_by = Column(UUID, nullable=False)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    __table_args__ = (
        Index('idx_ip_whitelist_org', 'org_id'),
    )
```

**Interface**:

```python
# Add IP rule
POST /api/auth/ip-whitelist
Body: {
    "ip_range": "192.168.1.0/24",
    "description": "Office Network"
}
Response: {
    "id": "uuid",
    "ip_range": "192.168.1.0/24",
    "description": "Office Network",
    "created_at": "2024-01-01T00:00:00Z"
}

# List IP rules
GET /api/auth/ip-whitelist
Response: {
    "rules": [
        {
            "id": "uuid",
            "ip_range": "192.168.1.0/24",
            "description": "Office Network",
            "created_at": "2024-01-01T00:00:00Z"
        }
    ]
}

# Remove IP rule
DELETE /api/auth/ip-whitelist/{rule_id}
Response: {"success": true}
```

---

### 6. Password Policy Engine

**Responsibility**: Enforce password complexity, breach detection, and password history

**Class Design**:

```python
class PasswordPolicyEngine:
    """Service for password policy enforcement"""
    
    def __init__(self, db: Session):
        self.db = db
        self.hibp_api_url = "https://api.pwnedpasswords.com/range/"
    
    async def validate_password_complexity(self, password: str) -> PasswordValidationResult:
        """
        Validate password against complexity requirements
        
        Requirements:
        - Minimum 8 characters
        - At least one uppercase letter
        - At least one lowercase letter
        - At least one number
        - At least one special character
        - Maximum 100 characters
        """
        pass
    
    async def check_password_breach(self, password: str) -> BreachCheckResult:
        """
        Check password against HaveIBeenPwned database using k-anonymity
        
        Uses first 5 characters of SHA-1 hash for privacy
        """
        pass
    
    async def calculate_password_strength(self, password: str) -> PasswordStrength:
        """Calculate password strength score (weak, fair, strong, very strong)"""
        pass
    
    async def check_password_history(self, user_id: UUID, password: str) -> bool:
        """Check if password matches last 5 passwords"""
        pass
    
    async def add_to_password_history(self, user_id: UUID, password_hash: str) -> None:
        """Add password hash to history"""
        pass
    
    async def check_rotation_required(self, user_id: UUID, org_id: UUID) -> bool:
        """Check if password rotation is required based on org policy"""
        pass
```

**Data Models**:

```python
class PasswordHistory(Base):
    """Password history for reuse prevention"""
    __tablename__ = "password_history"
    
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)  # bcrypt hash
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    
    __table_args__ = (
        Index('idx_password_history_user_created', 'user_id', 'created_at'),
    )

class OrganizationSecurityPolicy(Base):
    """Organization-level security policies"""
    __tablename__ = "organization_security_policies"
    
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID, ForeignKey("organizations.id"), nullable=False, unique=True, index=True)
    
    # 2FA policy
    require_2fa = Column(Boolean, default=False)
    enforce_2fa_grace_days = Column(Integer, default=7)
    
    # Password policy
    require_password_rotation = Column(Boolean, default=False)
    password_rotation_days = Column(Integer, default=90)
    
    # Session policy
    session_expiry_days = Column(Integer, default=7)
    
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(UUID)
```

**Interface**:

```python
# Validate password (returns validation details)
POST /api/auth/password/validate
Body: {"password": "NewP@ssw0rd123"}
Response: {
    "valid": true,
    "strength": "strong",
    "strength_score": 75,
    "is_breached": false,
    "breach_count": 0,
    "requirements_met": {
        "min_length": true,
        "uppercase": true,
        "lowercase": true,
        "number": true,
        "special_char": true
    },
    "feedback": []
}

# Check password breach
POST /api/auth/password/check-breach
Body: {"password": "password123"}
Response: {
    "is_breached": true,
    "breach_count": 86453,
    "warning": "This password has appeared in data breaches"
}
```

---

### 7. Audit Logger

**Responsibility**: Record and store security-relevant events for compliance and investigation

**Class Design**:

```python
class AuditLogger:
    """Service for security audit logging"""
    
    def __init__(self, db: Session):
        self.db = db
    
    async def log_event(
        self,
        org_id: UUID,
        user_id: Optional[UUID],
        event_type: str,
        event_category: str,
        ip_address: str,
        user_agent: Optional[str],
        metadata: Optional[dict],
        result: str,  # success, failure, blocked
        severity: str = "info"  # info, warning, critical
    ) -> None:
        """Log audit event"""
        pass
    
    async def query_audit_logs(
        self,
        org_id: UUID,
        filters: AuditLogFilters,
        page: int = 1,
        page_size: int = 50
    ) -> PaginatedAuditLogs:
        """Query audit logs with filtering"""
        pass
    
    async def export_audit_logs(
        self,
        org_id: UUID,
        filters: AuditLogFilters,
        format: str = "csv"
    ) -> bytes:
        """Export audit logs as CSV"""
        pass
    
    async def cleanup_old_logs(self) -> int:
        """Background job to remove logs beyond retention period"""
        pass
```

**Data Models**:

```python
class AuditEvent(Base):
    """Security audit events"""
    __tablename__ = "audit_events"
    
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID, ForeignKey("organizations.id"), nullable=False, index=True)
    user_id = Column(UUID, index=True)  # Nullable for system events
    
    # Event classification
    event_type = Column(String(100), nullable=False, index=True)  # login_attempt, password_change, etc.
    event_category = Column(String(50), nullable=False, index=True)  # authentication, authorization, configuration
    
    # Context
    ip_address = Column(String(45), nullable=False, index=True)
    user_agent = Column(Text)
    metadata = Column(JSONB)  # Additional event-specific data
    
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
```

**Event Types**:

```python
AUDIT_EVENT_TYPES = {
    # Authentication events
    "login_attempt": "User login attempt",
    "login_success": "User logged in successfully",
    "login_failure": "User login failed",
    "logout": "User logged out",
    "2fa_enabled": "User enabled 2FA",
    "2fa_disabled": "User disabled 2FA",
    "2fa_verify_success": "2FA verification successful",
    "2fa_verify_failure": "2FA verification failed",
    
    # Password events
    "password_changed": "User changed password",
    "password_reset_requested": "User requested password reset",
    "password_reset_completed": "User completed password reset",
    
    # API key events
    "api_key_created": "API key created",
    "api_key_revoked": "API key revoked",
    "api_key_used": "API key used for authentication",
    
    # Session events
    "session_created": "Session created",
    "session_revoked": "Session revoked",
    "session_expired": "Session expired",
    
    # Authorization events
    "access_denied": "Access denied due to insufficient permissions",
    "ip_blocked": "Access blocked due to IP whitelist",
    "rate_limit_exceeded": "Rate limit exceeded",
    
    # Configuration events
    "security_policy_updated": "Organization security policy updated",
    "ip_whitelist_added": "IP whitelist rule added",
    "ip_whitelist_removed": "IP whitelist rule removed",
}
```

**Retention Periods**:

```python
AUDIT_LOG_RETENTION = {
    "free": 90,  # days
    "pro": 90,
    "enterprise": 365
}
```

**Interface**:

```python
# Query audit logs
GET /api/auth/audit-logs?event_type=login_attempt&start_date=2024-01-01&end_date=2024-01-31&page=1
Response: {
    "logs": [
        {
            "id": "uuid",
            "event_type": "login_success",
            "event_category": "authentication",
            "user_id": "uuid",
            "ip_address": "192.168.1.1",
            "result": "success",
            "severity": "info",
            "metadata": {"mfa_used": true},
            "created_at": "2024-01-15T10:30:00Z"
        }
    ],
    "pagination": {
        "page": 1,
        "page_size": 50,
        "total_pages": 10,
        "total_count": 487
    }
}

# Export audit logs
POST /api/auth/audit-logs/export
Body: {
    "event_type": "login_attempt",
    "start_date": "2024-01-01",
    "end_date": "2024-01-31",
    "format": "csv"
}
Response: CSV file download
```

---

## Data Models

### Entity Relationship Diagram

```mermaid
erDiagram
    organizations ||--o{ organization_members : has
    organizations ||--o{ user_totp_secrets : has
    organizations ||--o{ api_keys : has
    organizations ||--o{ sessions : has
    organizations ||--o{ ip_whitelists : has
    organizations ||--o{ audit_events : has
    organizations ||--|| organization_security_policies : has
    
    user_totp_secrets ||--o{ user_backup_codes : has
    
    organizations {
        uuid id PK
        string name
        string slug UK
        string plan_tier
        uuid owner_id
        datetime created_at
    }
    
    user_totp_secrets {
        uuid id PK
        uuid user_id UK
        uuid org_id FK
        string encrypted_secret
        boolean is_enabled
        datetime verified_at
        datetime created_at
    }
    
    user_backup_codes {
        uuid id PK
        uuid user_id FK
        string code_hash
        boolean is_used
        datetime used_at
        datetime created_at
    }
    
    api_keys {
        uuid id PK
        uuid user_id FK
        uuid org_id FK
        string name
        string key_prefix
        string key_hash UK
        string scope
        jsonb custom_endpoints
        boolean is_active
        datetime expires_at
        datetime last_used_at
        datetime created_at
        datetime revoked_at
    }
    
    sessions {
        uuid id PK
        uuid user_id FK
        uuid org_id FK
        string ip_address
        string user_agent
        string device_type
        string browser
        string os
        string country
        string city
        boolean is_active
        datetime created_at
        datetime last_activity_at
        datetime expires_at
        datetime revoked_at
    }
    
    ip_whitelists {
        uuid id PK
        uuid org_id FK
        string ip_range
        string description
        uuid created_by
        datetime created_at
    }
    
    password_history {
        uuid id PK
        uuid user_id FK
        string password_hash
        datetime created_at
    }
    
    organization_security_policies {
        uuid id PK
        uuid org_id FK UK
        boolean require_2fa
        integer enforce_2fa_grace_days
        boolean require_password_rotation
        integer password_rotation_days
        integer session_expiry_days
        datetime updated_at
        uuid updated_by
    }
    
    audit_events {
        uuid id PK
        uuid org_id FK
        uuid user_id FK
        string event_type
        string event_category
        string ip_address
        string user_agent
        jsonb metadata
        string result
        string severity
        datetime created_at
    }
```

---

## Security Considerations

### 1. Secret Storage

**TOTP Secrets**: Encrypted using Fernet (symmetric encryption) with key stored in environment variable
- Never store plaintext secrets
- Encryption key rotation procedure documented

**API Keys**: Hashed using bcrypt with cost factor 12
- Full key displayed only once at creation
- Prefix stored plaintext for identification
- Constant-time comparison for validation

**Backup Codes**: Hashed using bcrypt with cost factor 10
- One-time use enforced in database
- Invalidated immediately after successful use

**Passwords**: Delegated to Supabase Auth (bcrypt/Argon2)
- Password history uses bcrypt hashes
- Never store plaintext passwords

### 2. Timing Attack Prevention

**Credential Validation**:
```python
import hmac

def constant_time_compare(val1: str, val2: str) -> bool:
    """Constant-time string comparison to prevent timing attacks"""
    return hmac.compare_digest(val1.encode(), val2.encode())
```

Applied to:
- TOTP code validation
- Backup code validation
- API key validation
- Password comparison

### 3. Rate Limiting Strategy

**Multi-Layer Approach**:

1. **IP-based** (unauthenticated): 20 req/min per IP
2. **Organization tier** (authenticated): 10-300 req/min based on tier
3. **Endpoint-specific**: 2-5 req/min for expensive operations
4. **Authentication endpoints**: 5 failed attempts → 15 min lockout

**Implementation**: Redis with sliding window algorithm
```python
# Sliding window with sorted sets
key = f"ratelimit:org:{org_id}:minute"
now = time.time()
window_start = now - 60

# Remove old entries
redis.zremrangebyscore(key, 0, window_start)

# Count requests in window
count = redis.zcard(key)

if count >= limit:
    return False  # Rate limited

# Add current request
redis.zadd(key, {str(uuid.uuid4()): now})
redis.expire(key, 120)  # 2-minute TTL
```

### 4. Session Hijacking Prevention

**Measures**:

1. **Session Binding**: Validate IP address and user agent on each request
2. **Session Rotation**: New session ID on privilege elevation
3. **Concurrent Session Limits**: Enforce tier-based limits
4. **Activity Tracking**: Update `last_activity_at` on each request
5. **Auto-Expiration**: Configurable expiry (1-30 days)
6. **Secure Cookies**: `httpOnly`, `secure`, `sameSite=strict` flags

**Session Validation**:
```python
async def validate_session(session_id: UUID, ip: str, user_agent: str) -> bool:
    session = await get_session(session_id)
    
    if not session or not session.is_active:
        return False
    
    if session.expires_at < datetime.utcnow():
        await revoke_session(session_id)
        return False
    
    # Strict binding: IP and user agent must match
    if session.ip_address != ip or session.user_agent != user_agent:
        await log_suspicious_activity(session_id, ip, user_agent)
        return False
    
    return True
```

### 5. CSRF Protection

**Implementation**:
- Double-submit cookie pattern for state-changing operations
- CSRF tokens in forms and AJAX requests
- `SameSite=Strict` cookie attribute
- Verify `Origin` and `Referer` headers

**Excluded Endpoints**:
- API key authentication (stateless)
- Public endpoints (read-only)

### 6. Input Sanitization

**SQL Injection**: SQLAlchemy ORM with parameterized queries
**XSS Prevention**: Frontend escaping, Content-Security-Policy headers
**Command Injection**: No shell command execution from user input
**Path Traversal**: Whitelist approach for file operations

### 7. Password Breach Detection (k-Anonymity)

**Implementation**:
```python
import hashlib

async def check_password_breach(password: str) -> tuple[bool, int]:
    """Check password using HaveIBeenPwned k-anonymity model"""
    
    # Hash password with SHA-1
    sha1_hash = hashlib.sha1(password.encode()).hexdigest().upper()
    
    # Send only first 5 characters to API
    prefix = sha1_hash[:5]
    suffix = sha1_hash[5:]
    
    response = await http_client.get(f"https://api.pwnedpasswords.com/range/{prefix}")
    
    # Parse response for suffix matches
    for line in response.text.splitlines():
        hash_suffix, count = line.split(":")
        if hash_suffix == suffix:
            return True, int(count)  # Breached
    
    return False, 0  # Not breached
```

**Privacy**: Password never leaves the system; only first 5 characters of hash sent

### 8. Encryption Keys Management

**Environment Variables**:
```bash
# .env
TOTP_ENCRYPTION_KEY=<Fernet key>  # Generated with Fernet.generate_key()
SUPABASE_JWT_SECRET=<from Supabase>
DATABASE_ENCRYPTION_KEY=<for at-rest encryption>
```

**Key Rotation**:
- Document procedure for TOTP encryption key rotation
- Support dual keys during transition period
- Automated re-encryption script

---

## Error Handling

### Error Response Format

**Standard Error Response**:
```json
{
    "error": "error_code",
    "message": "Human-readable error message",
    "details": {
        "field": "specific_field",
        "reason": "detailed_reason"
    },
    "request_id": "uuid"
}
```

### Error Codes

**Authentication Errors** (401):
- `invalid_credentials`: Email/password incorrect
- `invalid_token`: JWT token invalid or expired
- `invalid_api_key`: API key not found or revoked
- `2fa_required`: 2FA verification needed
- `invalid_2fa_code`: TOTP code incorrect
- `session_expired`: Session no longer valid
- `session_revoked`: Session manually revoked

**Authorization Errors** (403):
- `insufficient_permissions`: User lacks required permission
- `ip_blocked`: IP address not whitelisted
- `api_key_scope_denied`: API key scope insufficient for operation
- `organization_suspended`: Organization account suspended

**Rate Limiting Errors** (429):
- `rate_limit_exceeded`: Tier rate limit reached
- `endpoint_rate_limit_exceeded`: Endpoint-specific limit reached
- `too_many_login_attempts`: Authentication lockout active

**Validation Errors** (400):
- `invalid_password_complexity`: Password doesn't meet requirements
- `password_reuse`: Password matches recent history
- `invalid_ip_range`: IP/CIDR format invalid
- `max_api_keys_exceeded`: User has 10 active keys
- `max_sessions_exceeded`: Concurrent session limit reached

**Server Errors** (500):
- `totp_generation_failed`: TOTP service error
- `rate_limiter_unavailable`: Redis unavailable
- `audit_log_failed`: Audit logging failed (non-blocking)

### Error Handling Strategy

**Graceful Degradation**:
1. **Audit Logger Failure**: Log error but don't block request
2. **Breach Check Failure**: Allow password creation with warning
3. **Rate Limiter Failure**: Fall back to IP-based limiting
4. **Session Cache Miss**: Query database as fallback

**Retry Logic**:
- Exponential backoff for external API calls (HIBP)
- Circuit breaker for repeated failures
- Timeout thresholds: 5s for HIBP, 1s for Redis

**User-Friendly Messages**:
```python
ERROR_MESSAGES = {
    "invalid_credentials": "The email or password you entered is incorrect.",
    "2fa_required": "Please enter your 6-digit authentication code.",
    "invalid_2fa_code": "The code you entered is incorrect. Please try again.",
    "rate_limit_exceeded": "You've made too many requests. Please wait {retry_after} seconds.",
    "password_reuse": "You cannot reuse one of your last 5 passwords.",
}
```

---

## Testing Strategy

### Unit Testing

**Test Coverage**: Minimum 80% line coverage for security-critical code

**Service Layer Tests**:

```python
# tests/test_totp_service.py
class TestTOTPService:
    def test_setup_totp_generates_secret(self):
        """Test TOTP setup generates valid secret"""
        pass
    
    def test_verify_totp_code_valid(self):
        """Test TOTP verification with valid code"""
        pass
    
    def test_verify_totp_code_invalid(self):
        """Test TOTP verification with invalid code"""
        pass
    
    def test_verify_totp_code_time_window(self):
        """Test TOTP accepts codes within ±30s window"""
        pass
    
    def test_backup_code_single_use(self):
        """Test backup codes can only be used once"""
        pass
    
    def test_backup_code_constant_time_comparison(self):
        """Test backup code validation uses constant-time comparison"""
        pass

# tests/test_api_key_manager.py
class TestAPIKeyManager:
    def test_create_api_key_format(self):
        """Test API key follows mkc_{prefix}_{secret} format"""
        pass
    
    def test_api_key_hashing(self):
        """Test API keys are hashed before storage"""
        pass
    
    def test_api_key_scope_read_only(self):
        """Test read-only scope blocks POST/PUT/DELETE"""
        pass
    
    def test_api_key_scope_custom_endpoints(self):
        """Test custom scope enforcement"""
        pass
    
    def test_api_key_expiration(self):
        """Test expired keys are rejected"""
        pass

# tests/test_rate_limiter.py
class TestRateLimiter:
    def test_tier_rate_limiting_free(self):
        """Test free tier rate limit (10 req/min)"""
        pass
    
    def test_tier_rate_limiting_pro(self):
        """Test pro tier rate limit (60 req/min)"""
        pass
    
    def test_endpoint_specific_limiting(self):
        """Test endpoint-specific rate limits"""
        pass
    
    def test_ip_based_limiting_unauthenticated(self):
        """Test IP-based limiting for unauthenticated requests"""
        pass
    
    def test_sliding_window_algorithm(self):
        """Test sliding window correctly expires old requests"""
        pass

# tests/test_session_manager.py
class TestSessionManager:
    def test_create_session_device_fingerprint(self):
        """Test session captures device information"""
        pass
    
    def test_concurrent_session_limit_enforcement(self):
        """Test oldest session terminated when limit exceeded"""
        pass
    
    def test_session_expiration(self):
        """Test expired sessions are invalidated"""
        pass
    
    def test_revoke_all_sessions_except_current(self):
        """Test revoke all preserves current session"""
        pass

# tests/test_password_policy_engine.py
class TestPasswordPolicyEngine:
    def test_password_complexity_validation(self):
        """Test password complexity requirements"""
        pass
    
    def test_password_strength_calculation(self):
        """Test password strength scoring"""
        pass
    
    def test_password_history_check(self):
        """Test password reuse prevention"""
        pass
    
    def test_breach_detection_k_anonymity(self):
        """Test HIBP integration uses k-anonymity"""
        pass
```

### Integration Testing

**Test Scenarios**:

1. **End-to-End Authentication Flow**:
   - User registers → enables 2FA → logs in with TOTP → creates API key → uses API key

2. **Rate Limiting Integration**:
   - Multiple requests across tier, endpoint, and IP limits
   - Redis interaction and counter management

3. **Session Management Flow**:
   - Login → session creation → activity updates → concurrent limit enforcement → logout

4. **Audit Trail Verification**:
   - Each security event generates appropriate audit log entry
   - Log retention and cleanup

**Database Integration**:
- Test with PostgreSQL (not SQLite mock)
- Test transaction isolation
- Test concurrent access scenarios

### Security Testing

**Test Categories**:

1. **Timing Attack Resistance**:
   ```python
   def test_constant_time_comparison():
       """Measure timing variance for correct vs incorrect codes"""
       import time
       
       timings_correct = []
       timings_incorrect = []
       
       for _ in range(1000):
           start = time.perf_counter()
           verify_code(correct_code)
           timings_correct.append(time.perf_counter() - start)
       
       for _ in range(1000):
           start = time.perf_counter()
           verify_code(incorrect_code)
           timings_incorrect.append(time.perf_counter() - start)
       
       # Timing should be statistically similar
       assert abs(mean(timings_correct) - mean(timings_incorrect)) < 0.0001
   ```

2. **CSRF Protection**:
   - Test state-changing operations require CSRF token
   - Test invalid CSRF tokens are rejected

3. **SQL Injection Resistance**:
   - Test malicious inputs in all user-provided fields
   - Verify SQLAlchemy parameterization

4. **Session Hijacking Prevention**:
   - Test session validation with mismatched IP/user agent
   - Test session fixation attacks

5. **Rate Limit Bypass Attempts**:
   - Test distributed requests from multiple IPs
   - Test rapid successive requests

### Property-Based Testing

**Property-based testing is NOT applicable for this feature.**

**Reasoning:**

This feature does not contain the type of logic that benefits from property-based testing. According to PBT best practices:

**This feature consists primarily of:**

1. **Infrastructure as Code** - Redis configuration, PostgreSQL schema, Supabase Auth integration
   - **Alternative**: Integration tests with real services, snapshot tests for schema
   
2. **External Service Integration** - Supabase Auth, HaveIBeenPwned API
   - **Alternative**: Mock-based unit tests with example requests/responses
   
3. **Configuration Validation** - Password complexity rules, IP CIDR validation
   - **Alternative**: Schema validation and example-based tests with edge cases
   
4. **Side-Effect-Heavy Operations** - Session creation, audit logging, rate limiting counters
   - **Alternative**: Mock-based unit tests to verify calls were made correctly
   
5. **Middleware and Guards** - Authentication checks, rate limit enforcement
   - **Alternative**: Integration tests with example scenarios

**PBT works best for:**
- Pure functions with clear input/output behavior
- Data transformations, parsers, serializers
- Business logic with universal properties

**This feature has:**
- Stateful operations (session management, rate limiting)
- External dependencies (Redis, Supabase, HIBP)
- Infrastructure concerns (database schemas, cache configuration)
- Authentication flows (sequential, stateful processes)

**Testing Strategy for This Feature:**
- **Unit tests**: Service-level logic with mocks (TOTP validation, API key hashing, etc.)
- **Integration tests**: End-to-end flows with real Redis and PostgreSQL
- **Security tests**: Timing attack resistance, CSRF protection, injection prevention
- **Performance tests**: Load testing rate limiter, authentication throughput

### Performance Testing

**Load Testing Scenarios**:

1. **Authentication Throughput**:
   - Target: 500 concurrent authentications/second
   - Measure: p95 latency < 500ms

2. **Rate Limiter Performance**:
   - Target: 10,000 rate limit checks/second
   - Measure: p95 latency < 50ms

3. **Session Validation**:
   - Target: Redis cache hit ratio > 95%
   - Measure: p95 latency < 100ms

**Tools**: Locust or k6 for load testing

---

## Implementation Plan

### Phase 1: Core Authentication (2-3 weeks)

**Sprint 1.1: TOTP Service & 2FA**
- Database models (user_totp_secrets, user_backup_codes)
- TOTP service implementation
- 2FA setup/enable/disable endpoints
- QR code generation
- Backup code generation and validation
- Unit tests

**Sprint 1.2: Password Policies**
- Database models (password_history, organization_security_policies)
- Password policy engine implementation
- HIBP integration with k-anonymity
- Password validation endpoints
- Unit tests

### Phase 2: API Keys & Rate Limiting (2-3 weeks)

**Sprint 2.1: API Key Management**
- Database model (api_keys)
- API key manager service
- Key generation, validation, scoping
- API key CRUD endpoints
- Middleware for API key authentication
- Unit tests

**Sprint 2.2: Rate Limiting**
- Redis setup and configuration
- Rate limiter service (tier, endpoint, IP)
- Rate limit middleware
- Rate limit headers
- Unit tests and load tests

### Phase 3: Sessions & Audit Logging (2 weeks)

**Sprint 3.1: Session Management**
- Database model (sessions)
- Session manager service
- Device fingerprinting
- Concurrent session limits
- Session CRUD endpoints
- Unit tests

**Sprint 3.2: Audit Logging**
- Database model (audit_events)
- Audit logger service
- Event logging throughout system
- Audit log query and export endpoints
- Log retention cleanup job
- Unit tests

### Phase 4: Enterprise Features (1-2 weeks)

**Sprint 4.1: IP Whitelisting**
- Database model (ip_whitelists)
- IP whitelist manager service
- CIDR validation
- IP check middleware
- CRUD endpoints
- Unit tests

**Sprint 4.2: Organization Policies**
- Mandatory 2FA enforcement
- Password rotation enforcement
- Grace period handling
- Admin policy endpoints
- Integration tests

### Phase 5: Frontend Integration (2 weeks)

**Sprint 5.1: 2FA UI Components**
- 2FA setup wizard
- TOTP input component
- Backup codes display
- Recovery flow UI

**Sprint 5.2: Management UIs**
- API keys management page
- Active sessions page
- Security settings page
- Audit logs viewer
- IP whitelist management (enterprise)

### Phase 6: Testing & Deployment (1 week)

- End-to-end integration tests
- Security penetration testing
- Performance/load testing
- Documentation
- Deployment and monitoring setup

**Total Estimated Timeline**: 8-11 weeks

---

## Deployment Considerations

### Environment Variables

```bash
# Authentication
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_JWT_SECRET=<secret>
TOTP_ENCRYPTION_KEY=<fernet-key>

# Redis (for rate limiting and session cache)
REDIS_URL=redis://localhost:6379
REDIS_PASSWORD=<password>

# External Services
HIBP_API_KEY=<optional-for-rate-limit-increase>

# Feature Flags
ENABLE_2FA=true
ENABLE_API_KEYS=true
ENABLE_RATE_LIMITING=true
ENABLE_IP_WHITELIST=true

# Security Settings
SESSION_EXPIRY_DAYS=7
MAX_LOGIN_ATTEMPTS=5
LOGIN_LOCKOUT_MINUTES=15
```

### Database Migrations

**Alembic Migration Order**:

1. `001_add_totp_tables.py`: user_totp_secrets, user_backup_codes
2. `002_add_api_keys_table.py`: api_keys
3. `003_add_sessions_table.py`: sessions
4. `004_add_ip_whitelist_table.py`: ip_whitelists
5. `005_add_password_history_table.py`: password_history
6. `006_add_security_policies_table.py`: organization_security_policies
7. `007_add_audit_events_table.py`: audit_events

**Rollback Strategy**: Each migration includes `downgrade()` function

### Infrastructure Requirements

**Services**:
- PostgreSQL 13+ (existing Supabase instance)
- Redis 6+ (new requirement)
  - Memory: 2GB minimum
  - Persistence: RDB snapshots + AOF
  - Clustering: Recommended for production

**Scaling**:
- FastAPI: Horizontal scaling with load balancer
- Redis: Master-replica setup for HA
- PostgreSQL: Already handled by Supabase

### Monitoring & Observability

**Metrics to Track**:
```python
# Authentication metrics
mkchain_auth_login_total{result="success|failure"}
mkchain_auth_2fa_enabled_total
mkchain_auth_2fa_verify_total{result="success|failure"}

# API key metrics
mkchain_apikey_created_total
mkchain_apikey_validation_total{result="valid|invalid|expired"}

# Rate limiting metrics
mkchain_ratelimit_exceeded_total{type="tier|endpoint|ip"}
mkchain_ratelimit_requests_total{org_tier="free|pro|enterprise"}

# Session metrics
mkchain_sessions_active{org_tier="free|pro|enterprise"}
mkchain_sessions_created_total
mkchain_sessions_revoked_total

# Performance metrics
mkchain_auth_latency_seconds{operation="login|2fa_verify|api_key_validate"}
```

**Alerts**:
- Failed login rate > 100/minute
- Rate limiter Redis unavailable
- Audit log write failures
- TOTP verification failures > 50/minute
- Session creation failures

**Logging**:
- Structured JSON logs
- Log levels: INFO (audit), WARNING (suspicious), ERROR (failures)
- Centralized logging (CloudWatch, Datadog, etc.)

### Security Hardening

**Production Checklist**:
- [ ] HTTPS enforced (TLS 1.2+)
- [ ] Security headers configured (CSP, HSTS, X-Frame-Options)
- [ ] CORS properly restricted
- [ ] Secrets in environment variables (not code)
- [ ] Database connection pooling configured
- [ ] Redis AUTH enabled
- [ ] Rate limiting active
- [ ] Audit logging enabled
- [ ] Session encryption enabled
- [ ] Backup and recovery tested

---

## API Contract Specifications

### Authentication Endpoints

#### POST /api/auth/2fa/setup

**Request**:
```json
{}
```

**Response** (200):
```json
{
    "secret": "JBSWY3DPEHPK3PXP",
    "qr_code_url": "data:image/png;base64,iVBORw0KGgoAAAANS...",
    "backup_codes": [
        "abc12345",
        "def67890",
        "ghi34567",
        "jkl90123",
        "mno45678",
        "pqr01234",
        "stu56789",
        "vwx12345",
        "yza67890",
        "bcd34567"
    ]
}
```

#### POST /api/auth/2fa/enable

**Request**:
```json
{
    "code": "123456"
}
```

**Response** (200):
```json
{
    "success": true,
    "message": "Two-factor authentication enabled successfully"
}
```

**Error** (400):
```json
{
    "error": "invalid_2fa_code",
    "message": "The code you entered is incorrect"
}
```

#### POST /api/auth/2fa/verify

**Request**:
```json
{
    "code": "123456"
}
```

**Response** (200):
```json
{
    "success": true,
    "session_id": "uuid",
    "token": "jwt-token"
}
```

#### POST /api/auth/2fa/disable

**Request**:
```json
{
    "password": "current_password"
}
```

**Response** (200):
```json
{
    "success": true,
    "message": "Two-factor authentication disabled"
}
```

---

### API Key Endpoints

#### GET /api/auth/api-keys

**Response** (200):
```json
{
    "keys": [
        {
            "id": "uuid",
            "name": "CI/CD Pipeline",
            "prefix": "mkc_abc12345",
            "scope": "read_only",
            "last_used_at": "2024-01-15T10:30:00Z",
            "expires_at": "2025-12-31T23:59:59Z",
            "created_at": "2024-01-01T00:00:00Z"
        }
    ]
}
```

#### POST /api/auth/api-keys

**Request**:
```json
{
    "name": "CI/CD Pipeline",
    "scope": "read_only",
    "custom_endpoints": [],
    "expires_at": "2025-12-31T23:59:59Z"
}
```

**Response** (201):
```json
{
    "id": "uuid",
    "key": "mkc_abc12345_def67890ghij12345klmn67890pqrs34567tuvw...",
    "prefix": "mkc_abc12345",
    "name": "CI/CD Pipeline",
    "scope": "read_only",
    "expires_at": "2025-12-31T23:59:59Z",
    "created_at": "2024-01-01T00:00:00Z",
    "warning": "This key will only be shown once. Save it securely."
}
```

**Error** (400):
```json
{
    "error": "max_api_keys_exceeded",
    "message": "You have reached the maximum of 10 active API keys"
}
```

#### DELETE /api/auth/api-keys/{key_id}

**Response** (200):
```json
{
    "success": true,
    "message": "API key revoked successfully"
}
```

---

### Session Endpoints

#### GET /api/auth/sessions

**Response** (200):
```json
{
    "sessions": [
        {
            "id": "uuid",
            "device_type": "desktop",
            "browser": "Chrome 120",
            "os": "Windows 11",
            "ip_address": "192.168.1.1",
            "country": "United States",
            "city": "San Francisco",
            "created_at": "2024-01-01T00:00:00Z",
            "last_activity_at": "2024-01-15T14:30:00Z",
            "expires_at": "2024-01-08T00:00:00Z",
            "is_current": true
        }
    ]
}
```

#### DELETE /api/auth/sessions/{session_id}

**Response** (200):
```json
{
    "success": true,
    "message": "Session revoked successfully"
}
```

#### POST /api/auth/sessions/revoke-all

**Response** (200):
```json
{
    "success": true,
    "revoked_count": 3,
    "message": "All sessions revoked except current"
}
```

---

### Password Endpoints

#### POST /api/auth/password/validate

**Request**:
```json
{
    "password": "NewP@ssw0rd123"
}
```

**Response** (200):
```json
{
    "valid": true,
    "strength": "strong",
    "strength_score": 75,
    "is_breached": false,
    "breach_count": 0,
    "requirements_met": {
        "min_length": true,
        "max_length": true,
        "uppercase": true,
        "lowercase": true,
        "number": true,
        "special_char": true
    },
    "feedback": []
}
```

**Response** (200 - weak password):
```json
{
    "valid": false,
    "strength": "weak",
    "strength_score": 30,
    "is_breached": true,
    "breach_count": 86453,
    "requirements_met": {
        "min_length": true,
        "max_length": true,
        "uppercase": false,
        "lowercase": true,
        "number": true,
        "special_char": false
    },
    "feedback": [
        "Password must contain at least one uppercase letter",
        "Password must contain at least one special character",
        "This password has been found in 86,453 data breaches"
    ]
}
```

#### POST /api/auth/password/check-breach

**Request**:
```json
{
    "password": "password123"
}
```

**Response** (200):
```json
{
    "is_breached": true,
    "breach_count": 86453,
    "warning": "This password has appeared in 86,453 data breaches. We strongly recommend choosing a different password."
}
```

---

### Audit Log Endpoints

#### GET /api/auth/audit-logs

**Query Parameters**:
- `event_type` (optional): Filter by event type
- `user_id` (optional): Filter by user
- `start_date` (optional): ISO 8601 date
- `end_date` (optional): ISO 8601 date
- `result` (optional): success|failure|blocked
- `severity` (optional): info|warning|critical
- `page` (default: 1)
- `page_size` (default: 50, max: 100)

**Response** (200):
```json
{
    "logs": [
        {
            "id": "uuid",
            "event_type": "login_success",
            "event_category": "authentication",
            "user_id": "uuid",
            "ip_address": "192.168.1.1",
            "user_agent": "Mozilla/5.0...",
            "metadata": {
                "mfa_used": true,
                "session_id": "uuid"
            },
            "result": "success",
            "severity": "info",
            "created_at": "2024-01-15T10:30:00Z"
        }
    ],
    "pagination": {
        "page": 1,
        "page_size": 50,
        "total_pages": 10,
        "total_count": 487
    }
}
```

#### POST /api/auth/audit-logs/export

**Request**:
```json
{
    "event_type": "login_attempt",
    "start_date": "2024-01-01",
    "end_date": "2024-01-31",
    "format": "csv"
}
```

**Response**: CSV file download with headers:
```csv
id,event_type,event_category,user_id,ip_address,result,severity,created_at,metadata
...
```

---

### IP Whitelist Endpoints (Enterprise Only)

#### GET /api/auth/ip-whitelist

**Response** (200):
```json
{
    "rules": [
        {
            "id": "uuid",
            "ip_range": "192.168.1.0/24",
            "description": "Office Network",
            "created_by": "uuid",
            "created_at": "2024-01-01T00:00:00Z"
        }
    ]
}
```

#### POST /api/auth/ip-whitelist

**Request**:
```json
{
    "ip_range": "192.168.1.0/24",
    "description": "Office Network"
}
```

**Response** (201):
```json
{
    "id": "uuid",
    "ip_range": "192.168.1.0/24",
    "description": "Office Network",
    "created_by": "uuid",
    "created_at": "2024-01-01T00:00:00Z"
}
```

**Error** (400):
```json
{
    "error": "invalid_ip_range",
    "message": "The IP range format is invalid. Use CIDR notation (e.g., 192.168.1.0/24)"
}
```

#### DELETE /api/auth/ip-whitelist/{rule_id}

**Response** (200):
```json
{
    "success": true,
    "message": "IP whitelist rule removed successfully"
}
```

---

### Organization Security Policy Endpoints

#### GET /api/auth/organization/security-policy

**Response** (200):
```json
{
    "require_2fa": false,
    "enforce_2fa_grace_days": 7,
    "require_password_rotation": false,
    "password_rotation_days": 90,
    "session_expiry_days": 7,
    "updated_at": "2024-01-01T00:00:00Z",
    "updated_by": "uuid"
}
```

#### PUT /api/auth/organization/security-policy

**Request**:
```json
{
    "require_2fa": true,
    "enforce_2fa_grace_days": 7,
    "require_password_rotation": true,
    "password_rotation_days": 90,
    "session_expiry_days": 7
}
```

**Response** (200):
```json
{
    "success": true,
    "policy": {
        "require_2fa": true,
        "enforce_2fa_grace_days": 7,
        "require_password_rotation": true,
        "password_rotation_days": 90,
        "session_expiry_days": 7,
        "updated_at": "2024-01-15T10:30:00Z",
        "updated_by": "uuid"
    }
}
```

---

This design document provides a comprehensive technical blueprint for implementing advanced authentication and security features in the MKChain platform while maintaining backwards compatibility with the existing Supabase authentication system.
