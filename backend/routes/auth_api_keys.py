"""
API Key Management API Routes
Handles API key creation, listing, and revocation
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from datetime import datetime, timezone
import uuid
import logging

from database import get_db
from middleware.auth_helper import get_current_user_id
from services.api_key_manager import APIKeyManager, APIKeyResponse as APIKeyServiceResponse
from services.audit_logger import AuditLogger
from schemas_auth import (
    APIKeyCreateRequest,
    APIKeyResponse,
    APIKeyListResponse,
    APIKeyInfo,
    AuthSuccessResponse,
    ErrorResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/api-keys", tags=["API Key Management"])


def get_client_ip(request: Request) -> str:
    """Extract client IP address from request"""
    # Check for forwarded IP first (behind proxy/load balancer)
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    
    # Check X-Real-IP header
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip
    
    # Fall back to direct client IP
    if request.client:
        return request.client.host
    
    return "unknown"


def get_user_agent(request: Request) -> str:
    """Extract user agent from request"""
    return request.headers.get("User-Agent", "unknown")


def get_org_id_from_request(request: Request) -> uuid.UUID:
    """Extract organization ID from request state (set by auth middleware)"""
    org_id = getattr(request.state, "organization_id", None)
    if not org_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Organization ID not found in request context"
        )
    
    # Handle both string and UUID types
    if isinstance(org_id, str):
        try:
            return uuid.UUID(org_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid organization ID format"
            )
    
    return org_id


# ============================================================================
# API Key Management Endpoints
# ============================================================================

@router.post("/", response_model=APIKeyResponse, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    key_request: APIKeyCreateRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Create a new API key with specified scope and expiry
    
    API keys allow programmatic access to the MKChain platform. Each user can have
    up to 10 active API keys. The full key is shown only once at creation.
    
    Args:
        key_request: Contains name, scope, custom_endpoints, and expiry
    
    Returns:
        APIKeyResponse with full key (shown only once)
    
    Raises:
        - 400: If maximum keys reached or invalid scope
        - 401: If user is not authenticated
    
    Requirements: 4.1-4.8, 22.1-22.4
    
    Scope Options:
        - read_only: Only GET requests allowed
        - full_access: All HTTP methods allowed
        - custom: Specific endpoints defined in custom_endpoints
    
    Security Note:
        The full API key is displayed only once. Save it securely.
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        # Initialize API Key Manager
        api_key_manager = APIKeyManager(db)
        
        # Validate custom scope requirement
        if key_request.scope == "custom" and not key_request.custom_endpoints:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="custom_endpoints is required when scope is 'custom'"
            )
        
        # Create API key
        try:
            api_key_result = await api_key_manager.create_api_key(
                user_id=user_uuid,
                org_id=org_id,
                name=key_request.name,
                scope=key_request.scope,
                custom_endpoints=key_request.custom_endpoints,
                expires_at=key_request.expires_at
            )
        except ValueError as e:
            # Maximum keys reached or other validation error
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e)
            )
        
        # Log API key creation
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type="api_key_created",
            event_category=AuditLogger.CATEGORY_CONFIGURATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={
                "key_id": str(api_key_result.key_id),
                "key_name": key_request.name,
                "scope": key_request.scope,
                "expires_at": key_request.expires_at.isoformat() if key_request.expires_at else None
            },
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        # Convert service response to API response
        return APIKeyResponse(
            id=str(api_key_result.key_id),
            key=api_key_result.full_key,  # Full key shown once
            prefix=api_key_result.prefix,
            name=api_key_result.name,
            scope=api_key_result.scope,
            expires_at=api_key_result.expires_at,
            created_at=api_key_result.created_at,
            last_used_at=None,
            warning="This key will only be shown once. Save it securely."
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating API key for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create API key"
        )


@router.get("/", response_model=APIKeyListResponse, status_code=status.HTTP_200_OK)
async def list_api_keys(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    List all active API keys for the authenticated user
    
    Returns metadata for all active API keys including:
    - Key prefix (for identification)
    - Name
    - Scope
    - Last used timestamp
    - Expiry date
    - Creation date
    
    The full key is never returned in list endpoints for security.
    
    Returns:
        APIKeyListResponse with list of API keys
    
    Raises:
        - 401: If user is not authenticated
    
    Requirements: 6.1-6.7
    """
    try:
        user_uuid = uuid.UUID(user_id)
        
        # Initialize API Key Manager
        api_key_manager = APIKeyManager(db)
        
        # Get user's API keys
        api_keys = await api_key_manager.list_user_keys(user_uuid)
        
        # Convert to response format
        keys_info = [
            APIKeyInfo(
                id=key.key_id if hasattr(key, 'key_id') else key.to_dict()['id'],
                prefix=key.prefix if hasattr(key, 'prefix') else key.to_dict()['prefix'],
                name=key.name if hasattr(key, 'name') else key.to_dict()['name'],
                scope=key.scope if hasattr(key, 'scope') else key.to_dict()['scope'],
                last_used_at=key.last_used_at if hasattr(key, 'last_used_at') else key.to_dict().get('last_used_at'),
                expires_at=key.expires_at if hasattr(key, 'expires_at') else key.to_dict().get('expires_at'),
                created_at=key.created_at if hasattr(key, 'created_at') else key.to_dict()['created_at']
            )
            for key in api_keys
        ]
        
        return APIKeyListResponse(keys=keys_info)
        
    except Exception as e:
        logger.error(f"Error listing API keys for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve API keys"
        )


@router.delete("/{key_id}", response_model=AuthSuccessResponse, status_code=status.HTTP_200_OK)
async def revoke_api_key(
    key_id: str,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Revoke (delete) an API key
    
    Immediately invalidates the specified API key. This action cannot be undone.
    The key will no longer be able to authenticate requests.
    
    Args:
        key_id: UUID of the API key to revoke
    
    Returns:
        AuthSuccessResponse with success message
    
    Raises:
        - 400: If key_id is invalid format
        - 404: If key not found or doesn't belong to user
        - 401: If user is not authenticated
    
    Requirements: 6.2, 17.4
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        # Validate key_id format
        try:
            key_uuid = uuid.UUID(key_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid API key ID format"
            )
        
        # Initialize API Key Manager
        api_key_manager = APIKeyManager(db)
        
        # Revoke the API key
        revoked = await api_key_manager.revoke_api_key(
            key_id=key_uuid,
            user_id=user_uuid,
            revoked_by=user_uuid
        )
        
        if not revoked:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="API key not found or does not belong to you"
            )
        
        # Log API key revocation
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type="api_key_revoked",
            event_category=AuditLogger.CATEGORY_CONFIGURATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={
                "key_id": key_id,
                "revoked_by": str(user_uuid)
            },
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        return AuthSuccessResponse(
            success=True,
            message="API key revoked successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error revoking API key {key_id} for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to revoke API key"
        )


@router.get("/usage/{key_id}", response_model=dict, status_code=status.HTTP_200_OK)
async def get_api_key_usage(
    key_id: str,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Get usage statistics for a specific API key
    
    Returns statistics including:
    - Last used timestamp
    - Total requests in last 30 days (if tracking is implemented)
    
    Args:
        key_id: UUID of the API key
    
    Returns:
        Dictionary with usage statistics
    
    Raises:
        - 400: If key_id is invalid format
        - 404: If key not found or doesn't belong to user
        - 401: If user is not authenticated
    
    Requirements: 6.7
    
    Note: Full request tracking implementation would require additional
    infrastructure. This endpoint returns basic last_used_at information.
    """
    try:
        user_uuid = uuid.UUID(user_id)
        
        # Validate key_id format
        try:
            key_uuid = uuid.UUID(key_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid API key ID format"
            )
        
        # Initialize API Key Manager
        api_key_manager = APIKeyManager(db)
        
        # Get user's API keys
        api_keys = await api_key_manager.list_user_keys(user_uuid)
        
        # Find the specific key
        target_key = None
        for key in api_keys:
            key_dict = key.to_dict()
            if key_dict['id'] == key_id:
                target_key = key_dict
                break
        
        if not target_key:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="API key not found or does not belong to you"
            )
        
        # Return usage information
        return {
            "key_id": key_id,
            "prefix": target_key['prefix'],
            "name": target_key['name'],
            "last_used_at": target_key.get('last_used_at'),
            "created_at": target_key['created_at'],
            "note": "Full request tracking requires additional infrastructure"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting usage for API key {key_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve API key usage"
        )
