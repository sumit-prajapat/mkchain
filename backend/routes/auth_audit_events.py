"""
Authentication Audit Event Logging Endpoints
Allows frontend to log authentication events handled by Supabase
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
import uuid
import logging

from database import get_db
from middleware.auth_helper import get_current_user_id
from services.audit_logger import AuditLogger
from schemas_auth import (
    LoginAttemptLogRequest,
    LogoutLogRequest,
    PasswordChangeLogRequest,
    AuthSuccessResponse
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/audit", tags=["Authentication Audit Logging"])


# ============================================================================
# Helper Functions
# ============================================================================

def get_client_ip(request: Request) -> str:
    """
    Extract client IP address from request
    
    Handles X-Forwarded-For header for proxied requests
    Falls back to direct client host
    """
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # X-Forwarded-For can be a comma-separated list; take first IP
        return forwarded.split(",")[0].strip()
    
    if request.client:
        return request.client.host
    
    return "unknown"


def get_user_agent(request: Request) -> str:
    """Extract User-Agent header from request"""
    return request.headers.get("User-Agent", "unknown")


def get_org_id_from_request(request: Request) -> uuid.UUID:
    """
    Extract organization ID from request state (set by auth middleware)
    
    Raises HTTPException if organization_id is not found in request state
    """
    org_id_str = getattr(request.state, 'organization_id', None)
    if not org_id_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization context not found"
        )
    return uuid.UUID(org_id_str)


# ============================================================================
# Audit Event Logging Endpoints
# ============================================================================

@router.post("/login-attempt", response_model=AuthSuccessResponse, status_code=status.HTTP_200_OK)
async def log_login_attempt(
    log_request: LoginAttemptLogRequest,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Log a login attempt (success or failure)
    
    This endpoint is called by the frontend after Supabase authentication
    to record login events in the audit log for security monitoring.
    
    Args:
        log_request: Contains user_id (if successful), org_id, success status, and optional reason
    
    Returns:
        Success confirmation
    
    Requirements: 17.1
    
    Note: This endpoint does not require authentication (for failed login attempts)
    but should be rate-limited to prevent abuse.
    """
    try:
        audit_logger = AuditLogger(db)
        
        # Determine event type and result
        if log_request.success:
            event_type = AuditLogger.EVENT_LOGIN_SUCCESS
            result = AuditLogger.RESULT_SUCCESS
            severity = AuditLogger.SEVERITY_INFO
        else:
            event_type = AuditLogger.EVENT_LOGIN_FAILURE
            result = AuditLogger.RESULT_FAILURE
            severity = AuditLogger.SEVERITY_WARNING
        
        # Build metadata
        metadata = {}
        if log_request.reason:
            metadata['reason'] = log_request.reason
        if log_request.email:
            metadata['email'] = log_request.email
        
        # Log the event
        await audit_logger.log_event(
            org_id=log_request.org_id,
            user_id=log_request.user_id if log_request.user_id else None,
            event_type=event_type,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata=metadata,
            result=result,
            severity=severity
        )
        
        return AuthSuccessResponse(
            success=True,
            message="Login attempt logged successfully"
        )
        
    except Exception as e:
        logger.error(f"Error logging login attempt: {e}")
        # Don't fail the request if audit logging fails
        return AuthSuccessResponse(
            success=True,
            message="Login attempt processed (audit logging may have failed)"
        )


@router.post("/logout", response_model=AuthSuccessResponse, status_code=status.HTTP_200_OK)
async def log_logout(
    log_request: LogoutLogRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Log a user logout event
    
    This endpoint is called by the frontend when a user logs out
    to record the logout event in the audit log.
    
    Args:
        log_request: Can include optional metadata
    
    Returns:
        Success confirmation
    
    Requirements: 17.1
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        audit_logger = AuditLogger(db)
        
        # Build metadata
        metadata = {}
        if log_request.session_id:
            metadata['session_id'] = log_request.session_id
        
        # Log the logout event
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=AuditLogger.EVENT_LOGOUT,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata=metadata,
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        return AuthSuccessResponse(
            success=True,
            message="Logout logged successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error logging logout for user {user_id}: {e}")
        # Don't fail the request if audit logging fails
        return AuthSuccessResponse(
            success=True,
            message="Logout processed (audit logging may have failed)"
        )


@router.post("/password-change", response_model=AuthSuccessResponse, status_code=status.HTTP_200_OK)
async def log_password_change(
    log_request: PasswordChangeLogRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Log a password change event
    
    This endpoint is called by the frontend after a user successfully
    changes their password through Supabase Auth.
    
    Args:
        log_request: Can include optional metadata like strength
    
    Returns:
        Success confirmation
    
    Requirements: 17.2
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        audit_logger = AuditLogger(db)
        
        # Build metadata
        metadata = {}
        if log_request.password_strength:
            metadata['password_strength'] = log_request.password_strength
        if log_request.forced_by_policy:
            metadata['forced_by_policy'] = log_request.forced_by_policy
        
        # Log the password change event
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=AuditLogger.EVENT_PASSWORD_CHANGED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata=metadata,
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        return AuthSuccessResponse(
            success=True,
            message="Password change logged successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error logging password change for user {user_id}: {e}")
        # Don't fail the request if audit logging fails
        return AuthSuccessResponse(
            success=True,
            message="Password change processed (audit logging may have failed)"
        )
