"""
Security Policy Service
Manages organization-level security policies including 2FA enforcement
"""
from sqlalchemy.orm import Session
from typing import Optional, Tuple
from datetime import datetime, timezone, timedelta
import uuid

from models_auth_security import OrganizationSecurityPolicy, UserTOTPSecret


class SecurityPolicyService:
    """Service for checking and enforcing security policies"""
    
    def __init__(self, db: Session):
        self.db = db
    
    async def get_organization_policy(self, org_id: uuid.UUID) -> Optional[OrganizationSecurityPolicy]:
        """
        Get security policy for organization
        
        Args:
            org_id: Organization UUID
            
        Returns:
            OrganizationSecurityPolicy or None if not found
        """
        return self.db.query(OrganizationSecurityPolicy).filter(
            OrganizationSecurityPolicy.org_id == org_id
        ).first()
    
    async def is_2fa_required(self, org_id: uuid.UUID) -> bool:
        """
        Check if organization requires 2FA
        
        Args:
            org_id: Organization UUID
            
        Returns:
            True if 2FA is required, False otherwise
        """
        policy = await self.get_organization_policy(org_id)
        return policy is not None and policy.require_2fa
    
    async def check_2fa_enforcement(
        self, 
        user_id: uuid.UUID, 
        org_id: uuid.UUID
    ) -> Tuple[bool, Optional[str]]:
        """
        Check if user needs to be enforced to set up 2FA
        
        This implements the 7-day grace period after policy activation.
        
        Args:
            user_id: User UUID
            org_id: Organization UUID
            
        Returns:
            Tuple of (should_enforce, reason)
            - should_enforce: True if user should be redirected to 2FA setup
            - reason: Explanation string if enforcement is needed, None otherwise
        """
        # Get organization policy
        policy = await self.get_organization_policy(org_id)
        
        # If policy doesn't exist or doesn't require 2FA, no enforcement needed
        if not policy or not policy.require_2fa:
            return False, None
        
        # Check if user already has 2FA enabled
        totp_record = self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
        
        if totp_record and totp_record.is_enabled:
            # User already has 2FA enabled
            return False, None
        
        # Check grace period
        if policy.require_2fa_enabled_at is not None:
            grace_period_end = policy.require_2fa_enabled_at + timedelta(days=policy.enforce_2fa_grace_days)
            current_time = datetime.now(timezone.utc)
            
            if current_time < grace_period_end:
                # Still within grace period
                days_remaining = (grace_period_end - current_time).days
                return False, f"2FA will be required in {days_remaining} days"
        
        # User needs to set up 2FA
        return True, "Your organization requires two-factor authentication. Please set up 2FA to continue."
    
    async def user_has_2fa_enabled(self, user_id: uuid.UUID) -> bool:
        """
        Check if user has 2FA enabled
        
        Args:
            user_id: User UUID
            
        Returns:
            True if 2FA is enabled, False otherwise
        """
        totp_record = self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
        
        return totp_record is not None and totp_record.is_enabled
