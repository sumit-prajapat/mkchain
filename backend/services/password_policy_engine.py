"""
Password Policy Engine Service
Handles password complexity validation, strength calculation, and history tracking
"""
from sqlalchemy.orm import Session
from typing import Optional, Dict, List, Tuple
from datetime import datetime, timedelta
import re
import bcrypt
import uuid
import hashlib
import httpx

from models_auth_security import PasswordHistory, OrganizationSecurityPolicy


class PasswordValidationResult:
    """Result of password complexity validation"""
    
    def __init__(
        self,
        valid: bool,
        strength: str,
        strength_score: int,
        requirements_met: Dict[str, bool],
        feedback: List[str]
    ):
        self.valid = valid
        self.strength = strength
        self.strength_score = strength_score
        self.requirements_met = requirements_met
        self.feedback = feedback


class PasswordStrength:
    """Password strength assessment"""
    
    def __init__(self, level: str, score: int):
        self.level = level  # weak, fair, strong, very strong
        self.score = score  # 0-100


class BreachCheckResult:
    """Result of password breach check"""
    
    def __init__(self, is_breached: bool, breach_count: int, warning: Optional[str] = None):
        self.is_breached = is_breached
        self.breach_count = breach_count
        self.warning = warning


class PasswordPolicyEngine:
    """Service for password policy enforcement"""
    
    def __init__(self, db: Session):
        self.db = db
        self.min_length = 8
        self.max_length = 100
        self.hibp_api_url = "https://api.pwnedpasswords.com/range/"
        self.hibp_timeout = 5.0  # 5 second timeout
    
    def validate_password_complexity(self, password: str) -> PasswordValidationResult:
        """
        Validate password against complexity requirements
        
        Requirements:
        - Minimum 8 characters
        - Maximum 100 characters
        - At least one uppercase letter
        - At least one lowercase letter
        - At least one number
        - At least one special character
        
        Args:
            password: Password to validate
            
        Returns:
            PasswordValidationResult with validation details
        """
        requirements_met = {
            "min_length": len(password) >= self.min_length,
            "max_length": len(password) <= self.max_length,
            "uppercase": bool(re.search(r'[A-Z]', password)),
            "lowercase": bool(re.search(r'[a-z]', password)),
            "number": bool(re.search(r'[0-9]', password)),
            "special_char": bool(re.search(r'[!@#$%^&*(),.?":{}|<>_\-+=\[\]\\\/;\'`~]', password))
        }
        
        feedback = []
        
        if not requirements_met["min_length"]:
            feedback.append(f"Password must be at least {self.min_length} characters long")
        
        if not requirements_met["max_length"]:
            feedback.append(f"Password must not exceed {self.max_length} characters")
        
        if not requirements_met["uppercase"]:
            feedback.append("Password must contain at least one uppercase letter")
        
        if not requirements_met["lowercase"]:
            feedback.append("Password must contain at least one lowercase letter")
        
        if not requirements_met["number"]:
            feedback.append("Password must contain at least one number")
        
        if not requirements_met["special_char"]:
            feedback.append("Password must contain at least one special character")
        
        # All requirements must be met
        valid = all(requirements_met.values())
        
        # Calculate password strength
        strength_result = self.calculate_password_strength(password)
        
        return PasswordValidationResult(
            valid=valid,
            strength=strength_result.level,
            strength_score=strength_result.score,
            requirements_met=requirements_met,
            feedback=feedback
        )
    
    def calculate_password_strength(self, password: str) -> PasswordStrength:
        """
        Calculate password strength score
        
        Scoring factors:
        - Length (up to 30 points)
        - Character diversity (up to 40 points)
        - Pattern detection (penalty up to -20 points)
        - Common words (penalty up to -20 points)
        
        Returns:
            PasswordStrength with level (weak/fair/strong/very strong) and score (0-100)
        """
        score = 0
        
        # Length scoring (up to 30 points)
        length = len(password)
        if length >= 8:
            score += min(30, (length - 7) * 3)
        
        # Character diversity (up to 40 points)
        has_lowercase = bool(re.search(r'[a-z]', password))
        has_uppercase = bool(re.search(r'[A-Z]', password))
        has_digit = bool(re.search(r'[0-9]', password))
        has_special = bool(re.search(r'[!@#$%^&*(),.?":{}|<>_\-+=\[\]\\\/;\'`~]', password))
        
        diversity_score = 0
        if has_lowercase:
            diversity_score += 10
        if has_uppercase:
            diversity_score += 10
        if has_digit:
            diversity_score += 10
        if has_special:
            diversity_score += 10
        
        score += diversity_score
        
        # Variety within character types (up to 30 points)
        unique_chars = len(set(password))
        variety_score = min(30, unique_chars * 2)
        score += variety_score
        
        # Penalty for common patterns
        # Repeated characters (e.g., "aaa", "111")
        if re.search(r'(.)\1{2,}', password):
            score -= 10
        
        # Sequential characters (e.g., "abc", "123")
        if re.search(r'(abc|bcd|cde|def|efg|fgh|ghi|hij|ijk|jkl|klm|lmn|mno|nop|opq|pqr|qrs|rst|stu|tuv|uvw|vwx|wxy|xyz)', password.lower()):
            score -= 5
        
        if re.search(r'(012|123|234|345|456|567|678|789)', password):
            score -= 5
        
        # Penalty for common words (simplified check)
        common_words = ['password', 'pass', 'admin', 'user', 'login', '1234', 'qwerty']
        password_lower = password.lower()
        for word in common_words:
            if word in password_lower:
                score -= 15
                break
        
        # Ensure score is within 0-100
        score = max(0, min(100, score))
        
        # Determine strength level
        if score < 40:
            level = "weak"
        elif score < 60:
            level = "fair"
        elif score < 80:
            level = "strong"
        else:
            level = "very strong"
        
        return PasswordStrength(level=level, score=score)
    
    async def check_password_breach(self, password: str) -> BreachCheckResult:
        """
        Check password against HaveIBeenPwned database using k-anonymity
        
        Uses first 5 characters of SHA-1 hash for privacy protection.
        The full password hash never leaves the system.
        
        Args:
            password: Password to check for breaches
            
        Returns:
            BreachCheckResult with is_breached status and breach count
            
        Raises:
            No exceptions - gracefully handles API failures
        """
        try:
            # Hash password with SHA-1
            sha1_hash = hashlib.sha1(password.encode('utf-8')).hexdigest().upper()
            
            # Send only first 5 characters to API (k-anonymity model)
            prefix = sha1_hash[:5]
            suffix = sha1_hash[5:]
            
            # Make request to HIBP API with timeout
            async with httpx.AsyncClient(timeout=self.hibp_timeout) as client:
                response = await client.get(
                    f"{self.hibp_api_url}{prefix}",
                    headers={'User-Agent': 'MKChain-Password-Checker'}
                )
                
                # Check if request was successful
                if response.status_code != 200:
                    # API error - allow password creation with warning
                    return BreachCheckResult(
                        is_breached=False,
                        breach_count=0,
                        warning="Unable to verify password breach status. Password check service temporarily unavailable."
                    )
                
                # Parse response to find matching suffix
                for line in response.text.splitlines():
                    if ':' not in line:
                        continue
                    
                    hash_suffix, count_str = line.split(':', 1)
                    
                    if hash_suffix == suffix:
                        # Password found in breach database
                        breach_count = int(count_str)
                        warning = f"This password has appeared in {breach_count:,} data breaches. We strongly recommend choosing a different password."
                        
                        return BreachCheckResult(
                            is_breached=True,
                            breach_count=breach_count,
                            warning=warning
                        )
                
                # Password not found in breach database
                return BreachCheckResult(
                    is_breached=False,
                    breach_count=0
                )
                
        except httpx.TimeoutException:
            # Timeout - allow password creation with warning
            return BreachCheckResult(
                is_breached=False,
                breach_count=0,
                warning="Password breach check timed out. Password created without breach verification."
            )
        
        except httpx.RequestError as e:
            # Network error - allow password creation with warning
            return BreachCheckResult(
                is_breached=False,
                breach_count=0,
                warning=f"Unable to verify password breach status due to network error. Password created without breach verification."
            )
        
        except Exception as e:
            # Unexpected error - allow password creation with warning
            return BreachCheckResult(
                is_breached=False,
                breach_count=0,
                warning="Unable to verify password breach status due to unexpected error. Password created without breach verification."
            )
    
    def check_password_history(self, user_id: uuid.UUID, password: str) -> bool:
        """
        Check if password matches any of the last 5 passwords
        
        Args:
            user_id: User UUID
            password: Password to check
            
        Returns:
            True if password is in history (should be rejected), False otherwise
        """
        # Get last 5 password hashes for user
        history_records = (
            self.db.query(PasswordHistory)
            .filter(PasswordHistory.user_id == user_id)
            .order_by(PasswordHistory.created_at.desc())
            .limit(5)
            .all()
        )
        
        # Check if password matches any historical password
        for record in history_records:
            if bcrypt.checkpw(password.encode('utf-8'), record.password_hash.encode('utf-8')):
                return True  # Password found in history
        
        return False  # Password not in history
    
    def add_to_password_history(self, user_id: uuid.UUID, password_hash: str) -> None:
        """
        Add password hash to history
        
        Args:
            user_id: User UUID
            password_hash: bcrypt hashed password
        """
        history_entry = PasswordHistory(
            id=uuid.uuid4(),
            user_id=user_id,
            password_hash=password_hash,
            created_at=datetime.utcnow()
        )
        
        self.db.add(history_entry)
        self.db.commit()
    
    def check_rotation_required(self, user_id: uuid.UUID, org_id: uuid.UUID) -> Tuple[bool, Optional[datetime]]:
        """
        Check if password rotation is required based on org policy
        
        Args:
            user_id: User UUID
            org_id: Organization UUID
            
        Returns:
            Tuple of (rotation_required: bool, last_password_change: Optional[datetime])
        """
        # Get organization security policy
        policy = (
            self.db.query(OrganizationSecurityPolicy)
            .filter(OrganizationSecurityPolicy.org_id == org_id)
            .first()
        )
        
        # If no policy or password rotation not required, return False
        if not policy or not policy.require_password_rotation:
            return False, None
        
        # Get the most recent password change from history
        last_password = (
            self.db.query(PasswordHistory)
            .filter(PasswordHistory.user_id == user_id)
            .order_by(PasswordHistory.created_at.desc())
            .first()
        )
        
        # If no password history, require rotation (edge case)
        if not last_password:
            return True, None
        
        # Calculate if rotation is required based on policy days
        rotation_days = policy.password_rotation_days
        rotation_threshold = datetime.utcnow() - timedelta(days=rotation_days)
        
        rotation_required = last_password.created_at < rotation_threshold
        
        return rotation_required, last_password.created_at
    
    def get_password_requirements_description(self) -> Dict[str, str]:
        """
        Get human-readable description of password requirements
        
        Returns:
            Dictionary with requirement descriptions
        """
        return {
            "min_length": f"At least {self.min_length} characters",
            "max_length": f"No more than {self.max_length} characters",
            "uppercase": "At least one uppercase letter (A-Z)",
            "lowercase": "At least one lowercase letter (a-z)",
            "number": "At least one number (0-9)",
            "special_char": "At least one special character (!@#$%^&*...)"
        }
