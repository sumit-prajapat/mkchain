"""
Authentication Security Policy Routes
Handles organization-level security policy management (2FA, password rotation, session expiry)
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from datetime import datetime, timezone
import uuid

from middleware.organization import get_db
from middleware.auth_helper import get_current_user_id
from services.organizations import OrganizationService
from services.audit_logger import AuditLogger
from models_auth_security import OrganizationSecurityPolicy
from schemas_auth import SecurityPolicyResponse, SecurityPolicyUpdateRequest

router = APIRouter(prefix="/api/auth/organization", tags=["Security Policy"])


# ============================================================================
# Security Policy Management
# ============================================================================

@router.get("/security-policy", response_model=SecurityPolicyResponse)
async def get_security_policy(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Get organization security policy settings
    
    Requires: User must be a member of the organization
    
    Returns:
        - require_2fa: Whether 2FA is mandatory for all members
        - enforce_2fa_grace_days: Grace period (days) for 2FA setup
        - require_password_rotation: Whether periodic password changes are required
        - password_rotation_days: Days between forced password changes
        - session_expiry_days: Session expiry duration in days
        - updated_at: Last policy update timestamp
        - updated_by: UUID of user who last updated the policy
    
    If no policy exists, returns default values:
        - require_2fa: false
        - enforce_2fa_grace_days: 7
        - require_password_rotation: false
        - password_rotation_days: 90
        - session_expiry_days: 7
    """
    # Get org_id from request state (set by auth middleware)
    org_id_str = getattr(request.state, 'organization_id', None)
    
    if not org_id_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization context not found"
        )
    
    try:
        org_id = uuid.UUID(org_id_str)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid organization ID"
        )
    
    # Verify user is a member of the organization
    is_member = OrganizationService.check_permission(
        db=db,
        user_id=uuid.UUID(user_id),
        org_id=org_id,
        required_roles=["owner", "admin", "analyst", "viewer"]
    )
    
    if not is_member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this organization"
        )
    
    # Get or create policy with defaults
    policy = db.query(OrganizationSecurityPolicy).filter(
        OrganizationSecurityPolicy.org_id == org_id
    ).first()
    
    if not policy:
        # Return default policy values
        return SecurityPolicyResponse(
            require_2fa=False,
            enforce_2fa_grace_days=7,
            require_password_rotation=False,
            password_rotation_days=90,
            session_expiry_days=7,
            updated_at=datetime.now(timezone.utc),
            updated_by=None
        )
    
    return SecurityPolicyResponse(
        require_2fa=policy.require_2fa,
        enforce_2fa_grace_days=policy.enforce_2fa_grace_days,
        require_password_rotation=policy.require_password_rotation,
        password_rotation_days=policy.password_rotation_days,
        session_expiry_days=policy.session_expiry_days,
        updated_at=policy.updated_at,
        updated_by=str(policy.updated_by) if policy.updated_by else None
    )


@router.put("/security-policy", response_model=SecurityPolicyResponse)
async def update_security_policy(
    policy_update: SecurityPolicyUpdateRequest,
    request: Request,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Update organization security policy settings
    
    Requires: Owner or Admin role
    
    Body Parameters (all optional):
        - require_2fa: Make 2FA mandatory for all members
        - enforce_2fa_grace_days: Grace period for 2FA setup (0-30 days)
        - require_password_rotation: Enforce periodic password changes
        - password_rotation_days: Days between password changes (30-365)
        - session_expiry_days: Session lifetime (1-30 days)
    
    Returns:
        Updated security policy
    
    Side Effects:
        - Creates audit log entry for policy change
        - If require_2fa is enabled, users without 2FA will be prompted at next login
    """
    # Get org_id from request state (set by auth middleware)
    org_id_str = getattr(request.state, 'organization_id', None)
    
    if not org_id_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization context not found"
        )
    
    try:
        org_id = uuid.UUID(org_id_str)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid organization ID"
        )
    
    # Verify user has admin or owner role
    has_permission = OrganizationService.check_permission(
        db=db,
        user_id=uuid.UUID(user_id),
        org_id=org_id,
        required_roles=["owner", "admin"]
    )
    
    if not has_permission:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only owners and admins can update security policies"
        )
    
    # Get or create policy
    policy = db.query(OrganizationSecurityPolicy).filter(
        OrganizationSecurityPolicy.org_id == org_id
    ).first()
    
    if not policy:
        # Create new policy with defaults
        policy = OrganizationSecurityPolicy(
            id=uuid.uuid4(),
            org_id=org_id,
            require_2fa=False,
            enforce_2fa_grace_days=7,
            require_password_rotation=False,
            password_rotation_days=90,
            session_expiry_days=7,
            updated_at=datetime.now(timezone.utc),
            updated_by=uuid.UUID(user_id)
        )
        db.add(policy)
    
    # Track what changed for audit log
    changes = {}
    
    # Update fields if provided
    if policy_update.require_2fa is not None:
        if policy.require_2fa != policy_update.require_2fa:
            changes['require_2fa'] = {
                'old': policy.require_2fa,
                'new': policy_update.require_2fa
            }
        policy.require_2fa = policy_update.require_2fa
    
    if policy_update.enforce_2fa_grace_days is not None:
        if policy.enforce_2fa_grace_days != policy_update.enforce_2fa_grace_days:
            changes['enforce_2fa_grace_days'] = {
                'old': policy.enforce_2fa_grace_days,
                'new': policy_update.enforce_2fa_grace_days
            }
        policy.enforce_2fa_grace_days = policy_update.enforce_2fa_grace_days
    
    if policy_update.require_password_rotation is not None:
        if policy.require_password_rotation != policy_update.require_password_rotation:
            changes['require_password_rotation'] = {
                'old': policy.require_password_rotation,
                'new': policy_update.require_password_rotation
            }
        policy.require_password_rotation = policy_update.require_password_rotation
    
    if policy_update.password_rotation_days is not None:
        if policy.password_rotation_days != policy_update.password_rotation_days:
            changes['password_rotation_days'] = {
                'old': policy.password_rotation_days,
                'new': policy_update.password_rotation_days
            }
        policy.password_rotation_days = policy_update.password_rotation_days
    
    if policy_update.session_expiry_days is not None:
        if policy.session_expiry_days != policy_update.session_expiry_days:
            changes['session_expiry_days'] = {
                'old': policy.session_expiry_days,
                'new': policy_update.session_expiry_days
            }
        policy.session_expiry_days = policy_update.session_expiry_days
    
    # Update metadata
    policy.updated_at = datetime.now(timezone.utc)
    policy.updated_by = uuid.UUID(user_id)
    
    # Commit changes
    try:
        db.commit()
        db.refresh(policy)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update security policy: {str(e)}"
        )
    
    # Log audit event if there were changes
    if changes:
        audit_logger = AuditLogger(db)
        client_ip = request.client.host if request.client else "unknown"
        user_agent = request.headers.get("User-Agent")
        
        audit_logger.log_event_sync(
            org_id=org_id,
            user_id=uuid.UUID(user_id),
            event_type=AuditLogger.EVENT_SECURITY_POLICY_UPDATED,
            event_category=AuditLogger.CATEGORY_CONFIGURATION,
            ip_address=client_ip,
            user_agent=user_agent,
            metadata={"changes": changes},
            result=AuditLogger.RESULT_SUCCESS,
            severity=AuditLogger.SEVERITY_INFO
        )
    
    return SecurityPolicyResponse(
        require_2fa=policy.require_2fa,
        enforce_2fa_grace_days=policy.enforce_2fa_grace_days,
        require_password_rotation=policy.require_password_rotation,
        password_rotation_days=policy.password_rotation_days,
        session_expiry_days=policy.session_expiry_days,
        updated_at=policy.updated_at,
        updated_by=str(policy.updated_by) if policy.updated_by else None
    )
