"""
Two-Factor Authentication (2FA) API Routes
Handles TOTP-based 2FA setup, enable, verify, and disable operations
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from datetime import datetime, timezone
import uuid
import logging

from database import get_db
from middleware.auth_helper import get_current_user_id
from services.totp_service import TOTPService
from services.audit_logger import AuditLogger
from schemas_auth import (
    TOTPSetupResponse,
    TOTPEnableRequest,
    TOTPVerifyRequest,
    TOTPDisableRequest,
    TOTPStatusResponse,
    AuthSuccessResponse,
    BackupCodesResponse,
    ErrorResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/2fa", tags=["2FA Authentication"])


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
# 2FA Setup and Configuration
# ============================================================================

@router.post("/setup", response_model=TOTPSetupResponse, status_code=status.HTTP_200_OK)
async def setup_2fa(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Generate TOTP secret and QR code for 2FA setup
    
    Returns:
        - secret: Base32 TOTP secret (shown only once)
        - qr_code_url: Data URL for QR code image
        - backup_codes: List of 10 backup codes (shown only once)
    
    Raises:
        - 400: If 2FA is already enabled
        - 401: If user is not authenticated
    
    Requirements: 1.1-1.8
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        # Initialize TOTP service
        totp_service = TOTPService(db)
        
        # Generate TOTP secret and backup codes
        result = await totp_service.setup_totp(user_uuid, org_id)
        
        # Log setup event
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=AuditLogger.EVENT_2FA_ENABLED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={"action": "setup_initiated"},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        return TOTPSetupResponse(**result)
        
    except ValueError as e:
        # 2FA already enabled or other validation error
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error setting up 2FA for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to set up two-factor authentication"
        )


@router.post("/enable", response_model=AuthSuccessResponse, status_code=status.HTTP_200_OK)
async def enable_2fa(
    enable_request: TOTPEnableRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Enable 2FA after verifying TOTP code
    
    User must first call /setup to generate secret, then call this endpoint
    with a valid TOTP code to activate 2FA.
    
    Args:
        enable_request: Contains 6-digit TOTP code for verification
    
    Returns:
        Success message and status
    
    Raises:
        - 400: If verification code is invalid or no setup exists
        - 401: If user is not authenticated
    
    Requirements: 1.4, 1.7, 17.3
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        # Initialize TOTP service
        totp_service = TOTPService(db)
        
        # Verify code and enable 2FA
        enabled = await totp_service.enable_totp(user_uuid, enable_request.code)
        
        if not enabled:
            # Log failed attempt
            audit_logger = AuditLogger(db)
            await audit_logger.log_event(
                org_id=org_id,
                user_id=user_uuid,
                event_type=AuditLogger.EVENT_2FA_VERIFY_FAILURE,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address=get_client_ip(request),
                user_agent=get_user_agent(request),
                metadata={"action": "enable_failed", "reason": "invalid_code"},
                result=AuditLogger.RESULT_FAILURE,
                severity=AuditLogger.SEVERITY_WARNING
            )
            
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The code you entered is incorrect. Please try again."
            )
        
        # Log successful enablement
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=AuditLogger.EVENT_2FA_ENABLED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={"action": "enabled"},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        return AuthSuccessResponse(
            success=True,
            message="Two-factor authentication enabled successfully"
        )
        
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error enabling 2FA for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to enable two-factor authentication"
        )


@router.post("/verify", response_model=AuthSuccessResponse, status_code=status.HTTP_200_OK)
async def verify_2fa(
    verify_request: TOTPVerifyRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Verify TOTP code or backup code during login
    
    This endpoint is called during the login flow when a user with 2FA enabled
    attempts to authenticate. Accepts either a 6-digit TOTP code or an 8-character
    backup code.
    
    Args:
        verify_request: Contains TOTP code (6 digits) or backup code (8 chars)
    
    Returns:
        Success message if code is valid
    
    Raises:
        - 400: If code is invalid
        - 401: If user is not authenticated
    
    Requirements: 2.1-2.8
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        # Initialize TOTP service
        totp_service = TOTPService(db)
        
        # Check if it's a TOTP code (6 digits) or backup code (8 chars)
        code = verify_request.code
        is_backup_code = len(code) == 8
        
        if is_backup_code:
            # Verify backup code
            valid = await totp_service.verify_backup_code(user_uuid, code)
            verification_type = "backup_code"
        else:
            # Verify TOTP code
            valid = await totp_service.verify_totp_code(user_uuid, code)
            verification_type = "totp_code"
        
        if not valid:
            # Log failed verification
            audit_logger = AuditLogger(db)
            await audit_logger.log_event(
                org_id=org_id,
                user_id=user_uuid,
                event_type=AuditLogger.EVENT_2FA_VERIFY_FAILURE,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address=get_client_ip(request),
                user_agent=get_user_agent(request),
                metadata={"verification_type": verification_type},
                result=AuditLogger.RESULT_FAILURE,
                severity=AuditLogger.SEVERITY_WARNING
            )
            
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The code you entered is incorrect. Please try again."
            )
        
        # Log successful verification
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=AuditLogger.EVENT_2FA_VERIFY_SUCCESS,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={"verification_type": verification_type},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        return AuthSuccessResponse(
            success=True,
            message="Two-factor authentication verified successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error verifying 2FA for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to verify two-factor authentication"
        )


@router.post("/disable", response_model=AuthSuccessResponse, status_code=status.HTTP_200_OK)
async def disable_2fa(
    disable_request: TOTPDisableRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Disable 2FA with password confirmation
    
    Requires the user's current password for security. This will:
    - Disable TOTP authentication
    - Delete all backup codes
    - Log the disablement event
    
    Args:
        disable_request: Contains current password for confirmation
    
    Returns:
        Success message if 2FA is disabled
    
    Raises:
        - 400: If password is incorrect or 2FA is not enabled
        - 401: If user is not authenticated
    
    Requirements: 1.8, 17.3
    
    Note: Password verification should be done against Supabase Auth.
    For now, we'll disable 2FA without password check since password
    verification requires Supabase integration.
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        # TODO: Verify password with Supabase Auth
        # For now, we proceed without password verification
        # In production, this should verify the password first
        
        # Initialize TOTP service
        totp_service = TOTPService(db)
        
        # Disable 2FA
        disabled = await totp_service.disable_totp(user_uuid)
        
        if not disabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Two-factor authentication is not enabled"
            )
        
        # Log disablement
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=AuditLogger.EVENT_2FA_DISABLED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={"action": "disabled"},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_WARNING
        )
        
        return AuthSuccessResponse(
            success=True,
            message="Two-factor authentication disabled successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error disabling 2FA for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to disable two-factor authentication"
        )


@router.get("/status", response_model=TOTPStatusResponse, status_code=status.HTTP_200_OK)
async def get_2fa_status(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Get current 2FA status for the authenticated user
    
    Returns:
        - is_enabled: Whether 2FA is currently enabled
        - verified_at: When 2FA was last verified (if enabled)
    
    Raises:
        - 401: If user is not authenticated
    """
    try:
        user_uuid = uuid.UUID(user_id)
        
        # Initialize TOTP service
        totp_service = TOTPService(db)
        
        # Get TOTP record
        totp_record = await totp_service.get_totp_record(user_uuid)
        
        if totp_record:
            return TOTPStatusResponse(
                is_enabled=totp_record.is_enabled,
                verified_at=totp_record.verified_at
            )
        else:
            return TOTPStatusResponse(
                is_enabled=False,
                verified_at=None
            )
        
    except Exception as e:
        logger.error(f"Error getting 2FA status for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve 2FA status"
        )


@router.post("/backup-codes/regenerate", response_model=BackupCodesResponse, status_code=status.HTTP_200_OK)
async def regenerate_backup_codes(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Regenerate backup codes for 2FA recovery
    
    This invalidates all existing backup codes and generates 10 new ones.
    Requires 2FA to be already enabled.
    
    Returns:
        - backup_codes: List of 10 new backup codes (shown only once)
    
    Raises:
        - 400: If 2FA is not enabled
        - 401: If user is not authenticated
    
    Requirements: 1.5
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        # Initialize TOTP service
        totp_service = TOTPService(db)
        
        # Regenerate backup codes
        backup_codes = await totp_service.regenerate_backup_codes(user_uuid)
        
        # Log regeneration
        audit_logger = AuditLogger(db)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type="backup_codes_regenerated",
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={"action": "regenerated", "count": len(backup_codes)},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
        
        return BackupCodesResponse(backup_codes=backup_codes)
        
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error regenerating backup codes for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to regenerate backup codes"
        )


# ============================================================================
# 2FA Email Recovery Endpoints
# ============================================================================

RECOVERY_NOT_AVAILABLE = (
    "2FA recovery by email is not available yet. "
    "Use a backup code, or ask an organization admin for help."
)


@router.post("/recovery/request", status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def request_2fa_recovery():
    """Not implemented yet: answers 501 instead of claiming an email was sent."""
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=RECOVERY_NOT_AVAILABLE)


@router.post("/recovery/verify", status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def verify_2fa_recovery():
    """Not implemented yet: answers 501 instead of claiming 2FA was disabled."""
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=RECOVERY_NOT_AVAILABLE)
