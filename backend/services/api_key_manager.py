"""
API Key Manager Service
Handles API key generation, validation, scoping, and lifecycle management
"""
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from typing import Optional, List, Dict
from datetime import datetime, timezone
import uuid
import secrets
import string
import bcrypt
import logging

from models_auth_security import APIKey

logger = logging.getLogger(__name__)


class APIKeyContext:
    """Context information returned after successful API key validation"""
    
    def __init__(self, key_id: uuid.UUID, user_id: uuid.UUID, org_id: uuid.UUID, 
                 scope: str, custom_endpoints: Optional[List[str]] = None):
        self.key_id = key_id
        self.user_id = user_id
        self.org_id = org_id
        self.scope = scope
        self.custom_endpoints = custom_endpoints or []
    
    def __repr__(self):
        return f"<APIKeyContext org_id={self.org_id} scope={self.scope}>"


class APIKeyResponse:
    """Response object for API key creation (includes full key shown once)"""
    
    def __init__(self, key_id: uuid.UUID, full_key: str, prefix: str, name: str, 
                 scope: str, expires_at: Optional[datetime], created_at: datetime):
        self.key_id = key_id
        self.full_key = full_key
        self.prefix = prefix
        self.name = name
        self.scope = scope
        self.expires_at = expires_at
        self.created_at = created_at
    
    def to_dict(self):
        return {
            "id": str(self.key_id),
            "key": self.full_key,  # Full key shown once
            "prefix": self.prefix,
            "name": self.name,
            "scope": self.scope,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "created_at": self.created_at.isoformat()
        }


class APIKeyInfo:
    """Information about an API key (without the secret)"""
    
    def __init__(self, key_id: uuid.UUID, prefix: str, name: str, scope: str,
                 last_used_at: Optional[datetime], expires_at: Optional[datetime],
                 created_at: datetime, is_active: bool):
        self.key_id = key_id
        self.prefix = prefix
        self.name = name
        self.scope = scope
        self.last_used_at = last_used_at
        self.expires_at = expires_at
        self.created_at = created_at
        self.is_active = is_active
    
    def to_dict(self):
        return {
            "id": str(self.key_id),
            "prefix": self.prefix,
            "name": self.name,
            "scope": self.scope,
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "created_at": self.created_at.isoformat(),
            "is_active": self.is_active
        }


class APIKeyManager:
    """Service for API key lifecycle management"""
    
    # Constants
    KEY_LENGTH = 64  # Total length of the secret part
    PREFIX_LENGTH = 8  # Length of the visible prefix
    MAX_KEYS_PER_USER = 10  # Maximum active keys per user
    
    def __init__(self, db: Session):
        self.db = db
    
    def _generate_random_string(self, length: int) -> str:
        """Generate a cryptographically secure random string"""
        # Use alphanumeric characters for the key
        alphabet = string.ascii_letters + string.digits
        return ''.join(secrets.choice(alphabet) for _ in range(length))
    
    def _hash_key(self, key: str) -> str:
        """Hash API key using bcrypt"""
        return bcrypt.hashpw(key.encode(), bcrypt.gensalt()).decode()
    
    def _verify_key_hash(self, key: str, key_hash: str) -> bool:
        """Verify API key against stored hash"""
        try:
            return bcrypt.checkpw(key.encode(), key_hash.encode())
        except Exception:
            return False
    
    async def create_api_key(
        self, 
        user_id: uuid.UUID, 
        org_id: uuid.UUID,
        name: str,
        scope: str = "full_access",
        custom_endpoints: Optional[List[str]] = None,
        expires_at: Optional[datetime] = None
    ) -> APIKeyResponse:
        """
        Generate new API key with specified scope
        
        Format: mkc_{prefix}_{secret}
        - prefix: 8 character visible identifier
        - secret: 64 character secret key
        
        Args:
            user_id: UUID of the user creating the key
            org_id: UUID of the organization
            name: User-friendly name for the key
            scope: Access scope (read_only, full_access, custom)
            custom_endpoints: List of allowed endpoints (required if scope=custom)
            expires_at: Optional expiration datetime
            
        Returns:
            APIKeyResponse with full key (shown once)
            
        Raises:
            ValueError: If user has reached maximum key limit or invalid scope
        """
        # Validate scope
        if scope not in ("read_only", "full_access", "custom"):
            raise ValueError(f"Invalid scope: {scope}. Must be read_only, full_access, or custom")
        
        if scope == "custom" and not custom_endpoints:
            raise ValueError("custom_endpoints is required when scope is 'custom'")
        
        # Check maximum keys limit
        active_keys_count = self.db.query(APIKey).filter(
            APIKey.user_id == user_id,
            APIKey.is_active == True
        ).count()
        
        if active_keys_count >= self.MAX_KEYS_PER_USER:
            raise ValueError(f"Maximum of {self.MAX_KEYS_PER_USER} active API keys reached. Please revoke an existing key.")
        
        # Generate key components
        prefix = self._generate_random_string(self.PREFIX_LENGTH)
        secret = self._generate_random_string(self.KEY_LENGTH)
        full_key = f"mkc_{prefix}_{secret}"
        
        # Hash the full key for storage
        key_hash = self._hash_key(full_key)
        
        # Create database record
        api_key = APIKey(
            id=uuid.uuid4(),
            user_id=user_id,
            org_id=org_id,
            name=name,
            key_prefix=f"mkc_{prefix}",
            key_hash=key_hash,
            scope=scope,
            custom_endpoints=custom_endpoints,
            expires_at=expires_at,
            is_active=True,
            created_at=datetime.now(timezone.utc)
        )
        
        self.db.add(api_key)
        
        try:
            self.db.commit()
            self.db.refresh(api_key)
        except IntegrityError as e:
            self.db.rollback()
            # In the extremely unlikely event of a collision, retry once
            raise ValueError("Failed to create API key due to collision. Please try again.")
        
        return APIKeyResponse(
            key_id=api_key.id,
            full_key=full_key,
            prefix=api_key.key_prefix,
            name=api_key.name,
            scope=api_key.scope,
            expires_at=api_key.expires_at,
            created_at=api_key.created_at
        )
    
    async def validate_api_key(self, key: str) -> Optional[APIKeyContext]:
        """
        Validate API key and return context
        
        Args:
            key: Full API key in format mkc_{prefix}_{secret}
            
        Returns:
            APIKeyContext with user_id, org_id, scope if valid, None otherwise
        """
        # Validate key format
        if not key.startswith("mkc_"):
            return None
        
        parts = key.split("_")
        if len(parts) != 3:
            return None
        
        prefix = f"mkc_{parts[1]}"
        
        # Find keys with matching prefix
        # Note: We need to check all keys with this prefix and verify hash
        # This is necessary because prefix is not unique
        candidates = self.db.query(APIKey).filter(
            APIKey.key_prefix == prefix,
            APIKey.is_active == True
        ).all()
        
        if not candidates:
            return None
        
        # Check each candidate against the hash
        for api_key in candidates:
            if self._verify_key_hash(key, api_key.key_hash):
                # Check expiration
                if api_key.expires_at:
                    if datetime.now(timezone.utc) > api_key.expires_at.replace(tzinfo=timezone.utc):
                        # Key has expired
                        return None
                
                # Valid key found
                return APIKeyContext(
                    key_id=api_key.id,
                    user_id=api_key.user_id,
                    org_id=api_key.org_id,
                    scope=api_key.scope,
                    custom_endpoints=api_key.custom_endpoints
                )
        
        # No matching key found
        return None
    
    async def check_scope_permission(
        self, 
        key_context: APIKeyContext, 
        endpoint: str, 
        method: str,
        ip_address: Optional[str] = None,
        audit_logger = None
    ) -> bool:
        """
        Check if API key has permission for endpoint/method
        
        Args:
            key_context: APIKeyContext from validate_api_key
            endpoint: API endpoint path (e.g., /api/analysis/analyze)
            method: HTTP method (GET, POST, PUT, DELETE)
            ip_address: Optional IP address for audit logging
            audit_logger: Optional AuditLogger instance for logging rejected operations
            
        Returns:
            True if permitted, False otherwise
        """
        scope = key_context.scope
        is_permitted = False
        rejection_reason = None
        
        if scope == "full_access":
            is_permitted = True
        elif scope == "read_only":
            # Only allow GET requests
            is_permitted = method.upper() == "GET"
            if not is_permitted:
                rejection_reason = f"read_only scope does not allow {method.upper()} requests"
        elif scope == "custom":
            # Check if endpoint is in allowed list
            if key_context.custom_endpoints:
                # Match exact endpoint or prefix
                for allowed_endpoint in key_context.custom_endpoints:
                    if endpoint == allowed_endpoint or endpoint.startswith(allowed_endpoint):
                        is_permitted = True
                        break
            
            if not is_permitted:
                allowed = ", ".join(key_context.custom_endpoints) if key_context.custom_endpoints else "none"
                rejection_reason = f"custom scope does not include endpoint {endpoint} (allowed: {allowed})"
        else:
            rejection_reason = f"unknown scope: {scope}"
        
        # Log rejected operations to audit logger
        if not is_permitted and audit_logger is not None:
            try:
                await audit_logger.log_event(
                    org_id=key_context.org_id,
                    user_id=key_context.user_id,
                    event_type="api_key_scope_rejected",
                    event_category="authorization",
                    ip_address=ip_address or "unknown",
                    metadata={
                        "key_id": str(key_context.key_id),
                        "scope": scope,
                        "endpoint": endpoint,
                        "method": method,
                        "reason": rejection_reason
                    },
                    result="blocked",
                    severity="warning"
                )
            except Exception as e:
                # Don't fail the request if audit logging fails
                # Log error but continue with rejection
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"Failed to log API key scope rejection: {e}")
        
        return is_permitted
    
    async def update_last_used(self, key_id: uuid.UUID) -> None:
        """
        Update last_used_at timestamp for an API key
        
        Args:
            key_id: UUID of the API key
        """
        api_key = self.db.query(APIKey).filter(APIKey.id == key_id).first()
        if api_key:
            api_key.last_used_at = datetime.now(timezone.utc)
            self.db.commit()
    
    async def revoke_api_key(self, key_id: uuid.UUID, user_id: uuid.UUID, revoked_by: Optional[uuid.UUID] = None) -> bool:
        """
        Revoke an API key
        
        Args:
            key_id: UUID of the key to revoke
            user_id: UUID of the user (for authorization check)
            revoked_by: UUID of the user revoking the key (optional)
            
        Returns:
            True if revoked, False if key not found or unauthorized
        """
        api_key = self.db.query(APIKey).filter(
            APIKey.id == key_id,
            APIKey.user_id == user_id
        ).first()
        
        if not api_key:
            return False
        
        api_key.is_active = False
        api_key.revoked_at = datetime.now(timezone.utc)
        api_key.revoked_by = revoked_by or user_id
        
        self.db.commit()
        return True
    
    async def list_user_keys(self, user_id: uuid.UUID) -> List[APIKeyInfo]:
        """
        List all active keys for user with metadata
        
        Args:
            user_id: UUID of the user
            
        Returns:
            List of APIKeyInfo objects
        """
        api_keys = self.db.query(APIKey).filter(
            APIKey.user_id == user_id,
            APIKey.is_active == True
        ).order_by(APIKey.created_at.desc()).all()
        
        return [
            APIKeyInfo(
                key_id=key.id,
                prefix=key.key_prefix,
                name=key.name,
                scope=key.scope,
                last_used_at=key.last_used_at,
                expires_at=key.expires_at,
                created_at=key.created_at,
                is_active=key.is_active
            )
            for key in api_keys
        ]
    
    async def cleanup_expired_keys(self) -> int:
        """
        Background job to revoke expired keys
        
        Returns:
            Number of keys revoked
        """
        now = datetime.now(timezone.utc)
        
        expired_keys = self.db.query(APIKey).filter(
            APIKey.is_active == True,
            APIKey.expires_at != None,
            APIKey.expires_at < now
        ).all()
        
        count = 0
        for key in expired_keys:
            key.is_active = False
            key.revoked_at = now
            count += 1
        
        if count > 0:
            self.db.commit()
        
        return count
