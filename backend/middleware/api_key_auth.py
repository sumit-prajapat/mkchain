"""
API Key Authentication Middleware
Validates API keys and enforces scope permissions
"""
from fastapi import Request, HTTPException, status
from sqlalchemy.orm import Session
from typing import Optional
import logging

from database import get_db
from services.api_key_manager import APIKeyManager, APIKeyContext
from services.audit_logger import AuditLogger

logger = logging.getLogger(__name__)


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


async def validate_api_key_and_scope(
    request: Request,
    api_key: str,
    db: Session
) -> APIKeyContext:
    """
    Validate API key and check scope permissions for the current endpoint
    
    This function:
    1. Validates the API key
    2. Checks if the key has permission for the requested endpoint/method
    3. Logs rejected operations to audit logger
    4. Raises HTTP 403 if scope is insufficient
    
    Args:
        request: FastAPI Request object
        api_key: API key from Authorization header
        db: Database session
        
    Returns:
        APIKeyContext if validation and scope check pass
        
    Raises:
        HTTPException: 401 if key is invalid, 403 if scope is insufficient
        
    Requirements: 5.1-5.5
    
    Example usage in endpoint:
        @router.get("/api/analysis/data")
        async def get_data(
            request: Request,
            db: Session = Depends(get_db)
        ):
            # Extract API key from Authorization header
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                api_key = auth_header.replace("Bearer ", "")
                # Validate key and check scope
                key_context = await validate_api_key_and_scope(request, api_key, db)
                # Use key_context.org_id, key_context.user_id, etc.
    """
    # Initialize services
    api_key_manager = APIKeyManager(db)
    audit_logger = AuditLogger(db)
    
    # Validate API key
    key_context = await api_key_manager.validate_api_key(api_key)
    
    if not key_context:
        # Invalid or expired key
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired API key"
        )
    
    # Check scope permission for the requested endpoint and method
    endpoint = request.url.path
    method = request.method
    ip_address = get_client_ip(request)
    
    has_permission = await api_key_manager.check_scope_permission(
        key_context=key_context,
        endpoint=endpoint,
        method=method,
        ip_address=ip_address,
        audit_logger=audit_logger
    )
    
    if not has_permission:
        # Scope insufficient - HTTP 403 Forbidden
        # Note: Audit logging is already done in check_scope_permission
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"API key scope '{key_context.scope}' does not permit {method} requests to {endpoint}"
        )
    
    # Update last used timestamp (non-blocking)
    try:
        await api_key_manager.update_last_used(key_context.key_id)
    except Exception as e:
        # Don't fail the request if timestamp update fails
        logger.warning(f"Failed to update API key last_used_at: {e}")
    
    return key_context


async def api_key_auth_middleware(request: Request, call_next):
    """
    Middleware to validate API keys and enforce scope permissions
    
    This middleware:
    - Checks for API key in Authorization header
    - Validates the key and checks scope permissions
    - Returns 401 for invalid keys, 403 for insufficient scope
    - Passes key_context to request.state for downstream use
    
    This is an optional middleware that can be applied to specific routes
    or route groups that require API key authentication.
    """
    # Check if Authorization header contains an API key
    auth_header = request.headers.get("Authorization", "")
    
    if auth_header.startswith("Bearer ") and auth_header.startswith("Bearer mkc_"):
        # This looks like an API key
        api_key = auth_header.replace("Bearer ", "")
        
        # Get database session
        db = next(get_db())
        try:
            # Validate key and check scope
            key_context = await validate_api_key_and_scope(request, api_key, db)
            
            # Store context in request state for downstream handlers
            request.state.api_key_context = key_context
            request.state.user_id = str(key_context.user_id)
            request.state.organization_id = str(key_context.org_id)
            request.state.is_api_key_auth = True
            
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"API key authentication error: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="API key authentication failed"
            )
        finally:
            db.close()
    
    # Continue to next middleware or endpoint
    response = await call_next(request)
    return response
