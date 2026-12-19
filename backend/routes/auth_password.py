"""
Password Validation API Routes
Handles password complexity validation and breach checking
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
import logging

from database import get_db
from services.password_policy_engine import PasswordPolicyEngine
from schemas_auth import (
    PasswordValidateRequest,
    PasswordValidateResponse,
    PasswordBreachResponse,
    PasswordRequirementsMet,
    ErrorResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/password", tags=["Password Validation"])


# ============================================================================
# Password Validation Endpoints
# ============================================================================

@router.post("/validate", response_model=PasswordValidateResponse, status_code=status.HTTP_200_OK)
async def validate_password(
    validate_request: PasswordValidateRequest,
    db: Session = Depends(get_db)
):
    """
    Validate password complexity and check breach status
    
    This endpoint performs comprehensive password validation including:
    - Complexity requirements (length, uppercase, lowercase, number, special char)
    - Password strength calculation (weak, fair, strong, very strong)
    - Breach detection using HaveIBeenPwned API with k-anonymity
    
    Args:
        validate_request: Contains password to validate
    
    Returns:
        Detailed validation results including:
        - valid: Whether password meets all requirements
        - strength: Password strength level (weak/fair/strong/very strong)
        - strength_score: Numeric score 0-100
        - is_breached: Whether password found in breach databases
        - breach_count: Number of times found in breaches
        - requirements_met: Detailed breakdown of each requirement
        - feedback: List of improvement suggestions
    
    Requirements: 14.1-14.8, 15.1-15.5
    
    Note: This endpoint does not require authentication and can be used
    during registration or password change flows to provide real-time feedback.
    """
    try:
        # Initialize password policy engine
        password_engine = PasswordPolicyEngine(db)
        
        # Validate password complexity
        complexity_result = password_engine.validate_password_complexity(validate_request.password)
        
        # Check password breach status
        breach_result = await password_engine.check_password_breach(validate_request.password)
        
        # Construct response
        response = PasswordValidateResponse(
            valid=complexity_result.valid,
            strength=complexity_result.strength,
            strength_score=complexity_result.strength_score,
            is_breached=breach_result.is_breached,
            breach_count=breach_result.breach_count,
            requirements_met=PasswordRequirementsMet(**complexity_result.requirements_met),
            feedback=complexity_result.feedback
        )
        
        # Add breach warning to feedback if applicable
        if breach_result.is_breached and breach_result.warning:
            response.feedback.append(breach_result.warning)
        elif breach_result.warning:
            # API unavailability or timeout warning
            response.feedback.append(breach_result.warning)
        
        return response
        
    except Exception as e:
        logger.error(f"Error validating password: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to validate password"
        )


@router.post("/check-breach", response_model=PasswordBreachResponse, status_code=status.HTTP_200_OK)
async def check_password_breach(
    validate_request: PasswordValidateRequest,
    db: Session = Depends(get_db)
):
    """
    Check if password appears in known data breaches
    
    Uses the HaveIBeenPwned Passwords API with k-anonymity model to check
    if a password has been compromised in known data breaches. The full password
    is never transmitted - only the first 5 characters of the SHA-1 hash are sent.
    
    Args:
        validate_request: Contains password to check
    
    Returns:
        Breach status including:
        - is_breached: Whether password found in breach databases
        - breach_count: Number of times found in breaches (0 if not breached)
        - warning: Human-readable warning message if breached
    
    Requirements: 15.1-15.5
    
    Privacy Protection:
    - Uses k-anonymity model - full password hash never leaves system
    - Only first 5 characters of SHA-1 hash sent to API
    - Gracefully handles API unavailability without blocking
    
    Note: This endpoint does not require authentication and can be used
    during registration or password change flows to provide real-time feedback.
    """
    try:
        # Initialize password policy engine
        password_engine = PasswordPolicyEngine(db)
        
        # Check password breach status
        breach_result = await password_engine.check_password_breach(validate_request.password)
        
        return PasswordBreachResponse(
            is_breached=breach_result.is_breached,
            breach_count=breach_result.breach_count,
            warning=breach_result.warning
        )
        
    except Exception as e:
        logger.error(f"Error checking password breach: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to check password breach status"
        )
