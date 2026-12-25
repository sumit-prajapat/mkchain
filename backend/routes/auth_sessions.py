"""
Session Management API Routes
Handles user session listing, revocation, and management operations
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from typing import Optional
import uuid
import logging

from database import get_db
from middleware.auth_helper import get_current_user_id
from services.session_manager import SessionManager
from services.audit_logger import AuditLogger
from schemas_auth import (
    SessionInfo,
    SessionListResponse,
    SessionRevokeResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/sessions", tags=["Session Management"])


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


def get_current_session_id(request: Request) -> Optional[uuid.UUID]:
    """Extract current session ID from request state (set by auth middleware)"""
    session_id = getattr(request.state, "session_id", None)
    if session_id:
        if isinstance(session_id, str):
            try:
                return uuid.UUID(session_id)
            except ValueError:
                return None
        return session_id
    return None


# ============================================================================
# Session Management Endpoints
# ============================================================================

@router.get("", response_model=SessionListResponse, status_code=status.HTTP_200_OK)
async def list_active_sessions(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    List all active sessions for the authenticated user
    
    Returns detailed information about each session including:
    - Device information (type, browser, OS)
    - Location (IP address and approximate city/country)
    - Activity timestamps (created, last activity, expiry)
    - Whether it's the current session
    
    Returns:
        List of active sessions with device and location info
    
    Raises:
        - 401: If user is not authenticated
        - 500: If an error occurs retrieving sessions
    
    Requirements: 10.1-10.7
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        current_session_id = get_current_session_id(request)
        
        # Initialize session manager
        session_manager = SessionManager(db)
        
        # Get active sessions
        sessions = await session_manager.get_active_sessions(user_uuid)
        
        # Convert to response format
        session_infos = []
        for session in sessions:
            # Format location string
            location = None
            if session.city and session.country:
                location = f"{session.city}, {session.country}"
            elif session.country:
                location = session.country
            
            # Check if this is the current session
            is_current = (current_session_id is not None and 
                         session.id == current_session_id)
            
            session_info = SessionInfo(
                id=str(session.id),
                device_type=session.device_type,
                browser=session.browser,
                os=session.os,
                ip_address=session.ip_address,
                location=location,
                created_at=session.created_at,
                last_activity_at=session.last_activity_at,
                expires_at=session.expires_at,
                is_current=is_current
            )
            session_infos.append(session_info)
        
        # Log session list access
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type="session_list_accessed",
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={"session_count": len(session_infos)},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        return SessionListResponse(sessions=session_infos)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing sessions for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve active sessions"
        )


@router.delete("/{session_id}", response_model=SessionRevokeResponse, status_code=status.HTTP_200_OK)
async def revoke_specific_session(
    session_id: str,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Revoke a specific session
    
    Immediately invalidates the specified session. If the session is currently
    active, the user will be logged out and need to re-authenticate.
    
    Args:
        session_id: UUID of the session to revoke
    
    Returns:
        Success confirmation
    
    Raises:
        - 400: If session_id is invalid
        - 401: If user is not authenticated
        - 403: If session doesn't belong to the user
        - 404: If session not found
        - 500: If an error occurs revoking the session
    
    Requirements: 11.1, 11.4, 11.5
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        # Validate session_id format
        try:
            session_uuid = uuid.UUID(session_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid session ID format"
            )
        
        # Initialize session manager
        session_manager = SessionManager(db)
        
        # Revoke the session
        revoked = await session_manager.revoke_session(session_uuid, user_uuid)
        
        if not revoked:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found or already revoked"
            )
        
        # Log session revocation
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type="session_revoked",
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={"session_id": session_id, "action": "individual_revocation"},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_WARNING
        )
        
        return SessionRevokeResponse(
            success=True,
            revoked_count=1,
            message="Session revoked successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error revoking session {session_id} for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to revoke session"
        )


@router.post("/revoke-all", response_model=SessionRevokeResponse, status_code=status.HTTP_200_OK)
async def revoke_all_sessions(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Revoke all sessions except the current one
    
    Immediately invalidates all other active sessions for the user. This is useful
    when a user suspects unauthorized access or wants to ensure they're the only
    one logged in.
    
    The current session (used to make this request) is preserved so the user
    remains authenticated.
    
    Returns:
        Success confirmation with count of revoked sessions
    
    Raises:
        - 401: If user is not authenticated
        - 500: If an error occurs revoking sessions
    
    Requirements: 11.2, 11.3, 11.4
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        current_session_id = get_current_session_id(request)
        
        # Initialize session manager
        session_manager = SessionManager(db)
        
        # Revoke all sessions except current
        revoked_count = await session_manager.revoke_all_sessions(
            user_uuid, 
            except_session_id=current_session_id
        )
        
        # Log bulk revocation
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type="sessions_revoked_all",
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={
                "action": "revoke_all_except_current",
                "revoked_count": revoked_count,
                "current_session_id": str(current_session_id) if current_session_id else None
            },
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_WARNING
        )
        
        message = f"All sessions revoked successfully"
        if revoked_count > 0:
            message = f"{revoked_count} session(s) revoked successfully"
        elif revoked_count == 0:
            message = "No other sessions to revoke"
        
        return SessionRevokeResponse(
            success=True,
            revoked_count=revoked_count,
            message=message
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error revoking all sessions for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to revoke sessions"
        )
