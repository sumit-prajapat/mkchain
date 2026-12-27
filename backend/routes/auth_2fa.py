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
from services.totp_service import (
    TOTPService,
    MAX_RECOVERY_CODE_ATTEMPTS,
    RECOVERY_CODE_TTL_MINUTES,
)
from services.audit_logger import AuditLogger
from services.email_service import EmailService
from schemas_auth import (
    TOTPSetupResponse,
    TOTPEnableRequest,
    TOTPVerifyRequest,
    TOTPDisableRequest,
    TOTPStatusResponse,
    AuthSuccessResponse,
    BackupCodesResponse,
    TOTPRecoveryRequestResponse,
    TOTPRecoveryVerifyRequest,
    ErrorResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/2fa", tags=["2FA Authentication"])

# Audit event types for email recovery
EVENT_2FA_RECOVERY_REQUESTED = "2fa_recovery_requested"
EVENT_2FA_RECOVERY_FAILED = "2fa_recovery_failed"
EVENT_2FA_RECOVERY_COMPLETED = "2fa_recovery_completed"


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
    Disable 2FA after proving the second factor is still in hand
    
    Takes a current authenticator code or an unused backup code, so a stolen
    session alone cannot turn 2FA off. Someone who has lost both uses email
    recovery instead (/recovery/request, then /recovery/verify). This will:
    - Disable TOTP authentication
    - Delete all backup codes
    - Log the disablement event
    
    Args:
        disable_request: 6-digit TOTP code or 8-character backup code
    
    Returns:
        Success message if 2FA is disabled
    
    Raises:
        - 400: If 2FA is not enabled or the code is incorrect
        - 401: If user is not authenticated
    
    Requirements: 1.8, 17.3
    """
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        totp_service = TOTPService(db)
        
        if not await totp_service.check_2fa_status(user_uuid):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Two-factor authentication is not enabled"
            )
        
        code = disable_request.code
        is_backup_code = len(code) == 8
        if is_backup_code:
            valid = await totp_service.verify_backup_code(user_uuid, code)
        else:
            valid = await totp_service.verify_totp_code(user_uuid, code)
        
        audit_logger = AuditLogger(db)
        if not valid:
            await audit_logger.log_event(
                org_id=org_id,
                user_id=user_uuid,
                event_type=AuditLogger.EVENT_2FA_VERIFY_FAILURE,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address=get_client_ip(request),
                user_agent=get_user_agent(request),
                metadata={
                    "action": "disable",
                    "verification_type": "backup_code" if is_backup_code else "totp_code",
                },
                result=AuditLogger.RESULT_FAILURE,
                severity=AuditLogger.SEVERITY_WARNING
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The code you entered is incorrect. Please try again."
            )
        
        disabled = await totp_service.disable_totp(user_uuid)
        
        if not disabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Two-factor authentication is not enabled"
            )
        
        # Log disablement
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=AuditLogger.EVENT_2FA_DISABLED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={
                "action": "disabled",
                "verification_type": "backup_code" if is_backup_code else "totp_code",
            },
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
#
# For a user who has lost both the authenticator and the backup codes. The
# user signs in with their password first (these routes need a Supabase
# session), then proves they own the account's inbox with a code we email to
# the address in their token. Passing both turns 2FA off; they set it up again
# from Security settings. Passwords are not touched here: resets stay with
# Supabase.
# ============================================================================

def _require_recovery_context(request: Request) -> str:
    """Return the signed-in user's email, or refuse callers recovery is not for."""
    if getattr(request.state, "is_api_key_auth", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="2FA recovery requires signing in with your password, not an API key"
        )
    email = getattr(request.state, "user_email", None)
    if not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account has no email address to send a recovery code to"
        )
    return email


@router.post("/recovery/request", response_model=TOTPRecoveryRequestResponse, status_code=status.HTTP_200_OK)
async def request_2fa_recovery(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Email a one-time recovery code to the signed-in user
    
    The code goes to the email address on the user's account, never to an
    address from the request. A new request replaces the previous code, and
    requests are limited to one per minute.
    
    Returns:
        Success message with expiry time
    
    Raises:
        - 400: If 2FA is not enabled or the account has no email
        - 401: If user is not authenticated
        - 403: If the caller used an API key
        - 429: If a code was sent less than a minute ago
        - 503: If the email could not be sent
    
    Requirements: 21.1-21.3, 21.5
    """
    email = _require_recovery_context(request)
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        totp_service = TOTPService(db)
        
        if not await totp_service.check_2fa_status(user_uuid):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Two-factor authentication is not enabled"
            )
        
        wait = await totp_service.recovery_code_cooldown_remaining(user_uuid)
        if wait > 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"A recovery code was just sent. Try again in {wait} seconds.",
                headers={"Retry-After": str(wait)},
            )
        
        recovery_code, _expires_at = await totp_service.generate_recovery_code(user_uuid)
        
        sent = await EmailService().send_2fa_recovery_code(
            to_email=email,
            recovery_code=recovery_code,
            expires_in_minutes=RECOVERY_CODE_TTL_MINUTES,
        )
        if not sent:
            # Don't leave a live code behind that nobody received
            await totp_service.invalidate_recovery_codes(user_uuid)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="We could not send the recovery email. Please try again later."
            )
        
        await AuditLogger(db).log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=EVENT_2FA_RECOVERY_REQUESTED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            metadata={"channel": "email"},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_WARNING
        )
        
        return TOTPRecoveryRequestResponse(
            success=True,
            message="A recovery code has been sent to the email address on your account.",
            expires_in_minutes=RECOVERY_CODE_TTL_MINUTES
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error requesting 2FA recovery for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process recovery request"
        )


@router.post("/recovery/verify", response_model=AuthSuccessResponse, status_code=status.HTTP_200_OK)
async def verify_2fa_recovery(
    verify_request: TOTPRecoveryVerifyRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Turn off 2FA with the emailed recovery code
    
    The code is single-use, expires after 10 minutes and stops working after
    5 wrong guesses. On success 2FA and the backup codes are removed, a
    critical audit event is written and the user is emailed a notice.
    
    Args:
        verify_request: 6-digit recovery code from the email
    
    Returns:
        Success message after 2FA is disabled
    
    Raises:
        - 400: If the code is wrong, expired or used up
        - 401: If user is not authenticated
        - 403: If the caller used an API key
    
    Requirements: 21.4-21.6
    """
    email = _require_recovery_context(request)
    try:
        org_id = get_org_id_from_request(request)
        user_uuid = uuid.UUID(user_id)
        
        totp_service = TOTPService(db)
        audit_logger = AuditLogger(db)
        
        valid = await totp_service.verify_recovery_code(user_uuid, verify_request.recovery_code)
        if not valid:
            await audit_logger.log_event(
                org_id=org_id,
                user_id=user_uuid,
                event_type=EVENT_2FA_RECOVERY_FAILED,
                event_category=AuditLogger.CATEGORY_AUTHENTICATION,
                ip_address=get_client_ip(request),
                user_agent=get_user_agent(request),
                metadata={"reason": "invalid_or_expired_code"},
                result=AuditLogger.RESULT_FAILURE,
                severity=AuditLogger.SEVERITY_WARNING
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "The recovery code is incorrect or has expired. "
                    f"A code stops working after {MAX_RECOVERY_CODE_ATTEMPTS} wrong tries; "
                    "request a new one if needed."
                )
            )
        
        await totp_service.disable_totp(user_uuid)
        
        ip_address = get_client_ip(request)
        await audit_logger.log_event(
            org_id=org_id,
            user_id=user_uuid,
            event_type=EVENT_2FA_RECOVERY_COMPLETED,
            event_category=AuditLogger.CATEGORY_AUTHENTICATION,
            ip_address=ip_address,
            user_agent=get_user_agent(request),
            metadata={"action": "2fa_disabled", "channel": "email"},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_CRITICAL
        )
        
        # Best effort: 2FA is already off, a failed notice must not undo that
        await EmailService().send_2fa_recovery_notification(
            to_email=email,
            ip_address=ip_address,
            timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds")
        )
        
        return AuthSuccessResponse(
            success=True,
            message="Two-factor authentication has been turned off. Set it up again from your security settings."
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error verifying 2FA recovery for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process recovery request"
        )
