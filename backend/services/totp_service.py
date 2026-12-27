"""
TOTP Service for Two-Factor Authentication
Handles TOTP secret generation, validation, backup codes, and 2FA management
"""
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from typing import Optional, List, Tuple
from datetime import datetime, timedelta, timezone
import uuid
import pyotp
import qrcode
import io
import base64
import secrets
import string
import bcrypt
import hmac
import os
from cryptography.fernet import Fernet

from models_auth_security import UserTOTPSecret, UserBackupCode, TOTPRecoveryCode

# Email recovery limits
RECOVERY_CODE_TTL_MINUTES = 10
MAX_RECOVERY_CODE_ATTEMPTS = 5
RECOVERY_RESEND_COOLDOWN_SECONDS = 60


class TOTPService:
    """Service for TOTP-based two-factor authentication"""
    
    def __init__(self, db: Session):
        self.db = db
        self.issuer_name = "MKChain"
        
        # Load encryption key from environment
        encryption_key = os.getenv("TOTP_ENCRYPTION_KEY")
        if not encryption_key:
            raise ValueError(
                "TOTP_ENCRYPTION_KEY environment variable not set. "
                "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        
        self.cipher = Fernet(encryption_key.encode() if isinstance(encryption_key, str) else encryption_key)
    
    def _encrypt_secret(self, secret: str) -> str:
        """Encrypt TOTP secret using Fernet"""
        return self.cipher.encrypt(secret.encode()).decode()
    
    def _decrypt_secret(self, encrypted_secret: str) -> str:
        """Decrypt TOTP secret using Fernet"""
        return self.cipher.decrypt(encrypted_secret.encode()).decode()
    
    def _constant_time_compare(self, val1: str, val2: str) -> bool:
        """
        Constant-time string comparison to prevent timing attacks
        Uses HMAC compare_digest for timing-attack resistance
        """
        return hmac.compare_digest(val1.encode(), val2.encode())
    
    async def setup_totp(self, user_id: uuid.UUID, org_id: uuid.UUID) -> dict:
        """
        Generate TOTP secret and QR code for user
        
        Args:
            user_id: UUID of the user
            org_id: UUID of the user's organization
            
        Returns:
            Dictionary with:
                - secret: Base32 TOTP secret (shown once)
                - qr_code_url: Data URL for QR code image
                - backup_codes: List of 10 backup codes (shown once)
                
        Raises:
            ValueError: If user already has 2FA enabled
        """
        # Check if user already has TOTP configured
        existing = self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
        
        if existing and existing.is_enabled:
            raise ValueError("2FA is already enabled for this user. Disable it first to set up again.")
        
        # Generate new TOTP secret
        secret = pyotp.random_base32()
        
        # Encrypt secret before storing
        encrypted_secret = self._encrypt_secret(secret)
        
        # Create or update TOTP record
        if existing:
            existing.encrypted_secret = encrypted_secret
            existing.is_enabled = False
            existing.verified_at = None
            totp_record = existing
        else:
            totp_record = UserTOTPSecret(
                id=uuid.uuid4(),
                user_id=user_id,
                org_id=org_id,
                encrypted_secret=encrypted_secret,
                is_enabled=False
            )
            self.db.add(totp_record)
        
        self.db.commit()
        
        # Generate QR code
        totp = pyotp.TOTP(secret)
        provisioning_uri = totp.provisioning_uri(
            name=str(user_id),  # Could be email if available
            issuer_name=self.issuer_name
        )
        
        # Create QR code image
        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        qr.add_data(provisioning_uri)
        qr.make(fit=True)
        
        img = qr.make_image(fill_color="black", back_color="white")
        
        # Convert to base64 data URL
        buffer = io.BytesIO()
        img.save(buffer, format="PNG")
        buffer.seek(0)
        img_base64 = base64.b64encode(buffer.getvalue()).decode()
        qr_code_url = f"data:image/png;base64,{img_base64}"
        
        # Generate backup codes
        backup_codes = await self.generate_backup_codes(user_id)
        
        return {
            "secret": secret,
            "qr_code_url": qr_code_url,
            "backup_codes": backup_codes
        }
    
    async def verify_totp_code(self, user_id: uuid.UUID, code: str) -> bool:
        """
        Validate TOTP code against stored secret
        
        Uses 30-second window with 1 time-step tolerance (±30s)
        Implements timing attack protection using constant-time comparison
        
        Args:
            user_id: UUID of the user
            code: 6-digit TOTP code to validate
            
        Returns:
            True if code is valid, False otherwise
        """
        # Get user's TOTP secret
        totp_record = self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
        
        if not totp_record:
            return False
        
        # Decrypt secret
        secret = self._decrypt_secret(totp_record.encrypted_secret)
        
        # Create TOTP instance
        totp = pyotp.TOTP(secret)
        
        # Verify with 1 time-step tolerance (±30 seconds)
        # This allows for clock skew between server and authenticator app
        valid = totp.verify(code, valid_window=1)
        
        return valid
    
    async def verify_backup_code(self, user_id: uuid.UUID, code: str) -> bool:
        """
        Validate backup code and invalidate if valid
        
        Uses constant-time comparison to prevent timing attacks
        
        Args:
            user_id: UUID of the user
            code: 8-character backup code
            
        Returns:
            True if code is valid and unused, False otherwise
        """
        # Get all unused backup codes for user
        backup_codes = self.db.query(UserBackupCode).filter(
            UserBackupCode.user_id == user_id,
            UserBackupCode.is_used == False
        ).all()
        
        if not backup_codes:
            return False
        
        # Check each code using constant-time comparison
        for backup_code_record in backup_codes:
            # Use bcrypt to verify the hash
            try:
                if bcrypt.checkpw(code.encode(), backup_code_record.code_hash.encode()):
                    # Mark code as used
                    backup_code_record.is_used = True
                    backup_code_record.used_at = datetime.now(timezone.utc)
                    self.db.commit()
                    return True
            except ValueError:
                # Invalid hash format, skip
                continue
        
        return False
    
    async def enable_totp(self, user_id: uuid.UUID, verification_code: str) -> bool:
        """
        Enable TOTP after successful verification
        
        Args:
            user_id: UUID of the user
            verification_code: 6-digit TOTP code to verify before enabling
            
        Returns:
            True if enabled successfully, False if verification failed
            
        Raises:
            ValueError: If no TOTP setup exists for user
        """
        # Get TOTP record first to check if setup exists
        totp_record = self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
        
        if not totp_record:
            raise ValueError("No 2FA setup found. Please set up 2FA first.")
        
        # Verify the code
        if not await self.verify_totp_code(user_id, verification_code):
            return False
        
        # Enable 2FA
        totp_record.is_enabled = True
        totp_record.verified_at = datetime.now(timezone.utc)
        self.db.commit()
        
        return True
    
    async def disable_totp(self, user_id: uuid.UUID) -> bool:
        """
        Disable TOTP for user
        
        The route checks the second factor (or an email recovery code) first.
        
        Args:
            user_id: UUID of the user
            
        Returns:
            True if disabled successfully, False if no 2FA was enabled
        """
        totp_record = self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
        
        if not totp_record or not totp_record.is_enabled:
            return False
        
        # Disable 2FA
        totp_record.is_enabled = False
        totp_record.verified_at = None
        
        # Delete all backup codes for security
        self.db.query(UserBackupCode).filter(
            UserBackupCode.user_id == user_id
        ).delete()

        # Pending email recovery codes have nothing left to recover
        self.db.query(TOTPRecoveryCode).filter(
            TOTPRecoveryCode.user_id == user_id,
            TOTPRecoveryCode.is_used == False
        ).delete()

        self.db.commit()

        return True
    
    async def generate_backup_codes(self, user_id: uuid.UUID, count: int = 10) -> List[str]:
        """
        Generate backup codes for 2FA recovery
        
        Args:
            user_id: UUID of the user
            count: Number of backup codes to generate (default: 10)
            
        Returns:
            List of plaintext backup codes (8 characters each)
            
        Note:
            Codes are returned in plaintext but stored hashed with bcrypt.
            The plaintext codes should only be shown to the user once.
        """
        # Delete existing backup codes
        self.db.query(UserBackupCode).filter(
            UserBackupCode.user_id == user_id
        ).delete()
        
        # Generate new backup codes
        backup_codes = []
        alphabet = string.ascii_lowercase + string.digits
        
        for _ in range(count):
            # Generate 8-character code
            code = ''.join(secrets.choice(alphabet) for _ in range(8))
            backup_codes.append(code)
            
            # Hash code with bcrypt (cost factor 10)
            code_hash = bcrypt.hashpw(code.encode(), bcrypt.gensalt(rounds=10)).decode()
            
            # Store hashed code
            backup_code_record = UserBackupCode(
                id=uuid.uuid4(),
                user_id=user_id,
                code_hash=code_hash,
                is_used=False
            )
            self.db.add(backup_code_record)
        
        self.db.commit()
        
        return backup_codes
    
    async def check_2fa_status(self, user_id: uuid.UUID) -> bool:
        """
        Check if user has 2FA enabled
        
        Args:
            user_id: UUID of the user
            
        Returns:
            True if 2FA is enabled, False otherwise
        """
        totp_record = self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
        
        return totp_record is not None and totp_record.is_enabled
    
    async def get_totp_record(self, user_id: uuid.UUID) -> Optional[UserTOTPSecret]:
        """
        Get TOTP record for user
        
        Args:
            user_id: UUID of the user
            
        Returns:
            UserTOTPSecret record or None if not found
        """
        return self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
    
    async def regenerate_backup_codes(self, user_id: uuid.UUID) -> List[str]:
        """
        Regenerate backup codes for user
        
        This invalidates all existing backup codes and generates new ones.
        
        Args:
            user_id: UUID of the user
            
        Returns:
            List of new plaintext backup codes
            
        Raises:
            ValueError: If user doesn't have 2FA enabled
        """
        totp_record = self.db.query(UserTOTPSecret).filter(
            UserTOTPSecret.user_id == user_id
        ).first()
        
        if not totp_record or not totp_record.is_enabled:
            raise ValueError("2FA must be enabled to regenerate backup codes")
        
        return await self.generate_backup_codes(user_id)
    
    async def generate_recovery_code(self, user_id: uuid.UUID) -> Tuple[str, datetime]:
        """
        Generate a time-limited recovery code for email-based 2FA recovery
        
        Args:
            user_id: UUID of the user
            
        Returns:
            Tuple of (plaintext_code, expires_at datetime)
            
        Notes:
            - Code is 6 digits for easy entry
            - Code expires in 10 minutes (per requirement 21.3)
            - Previous unused codes are invalidated
        """
        # Invalidate any existing unused recovery codes for this user
        self.db.query(TOTPRecoveryCode).filter(
            TOTPRecoveryCode.user_id == user_id,
            TOTPRecoveryCode.is_used == False
        ).delete()
        
        # Generate 6-digit recovery code
        code = ''.join(secrets.choice(string.digits) for _ in range(6))
        
        # Hash code with bcrypt
        code_hash = bcrypt.hashpw(code.encode(), bcrypt.gensalt(rounds=10)).decode()
        
        # Set expiry to 10 minutes from now
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=RECOVERY_CODE_TTL_MINUTES)
        
        # Store hashed code
        recovery_code_record = TOTPRecoveryCode(
            id=uuid.uuid4(),
            user_id=user_id,
            code_hash=code_hash,
            is_used=False,
            failed_attempts=0,
            expires_at=expires_at,
            created_at=datetime.now(timezone.utc),
        )
        self.db.add(recovery_code_record)
        self.db.commit()

        return code, expires_at

    async def invalidate_recovery_codes(self, user_id: uuid.UUID) -> None:
        """Delete the user's unused recovery codes, e.g. when the email failed."""
        self.db.query(TOTPRecoveryCode).filter(
            TOTPRecoveryCode.user_id == user_id,
            TOTPRecoveryCode.is_used == False
        ).delete()
        self.db.commit()

    async def recovery_code_cooldown_remaining(self, user_id: uuid.UUID) -> int:
        """
        Seconds the user must wait before another recovery email can be sent.

        Stops a signed-in session from flooding the user's inbox.
        """
        latest = self.db.query(TOTPRecoveryCode).filter(
            TOTPRecoveryCode.user_id == user_id
        ).order_by(TOTPRecoveryCode.created_at.desc()).first()

        if not latest or not latest.created_at:
            return 0

        created_at = latest.created_at
        if created_at.tzinfo is None:
            # SQLite drops the timezone; stored values are UTC.
            created_at = created_at.replace(tzinfo=timezone.utc)

        elapsed = (datetime.now(timezone.utc) - created_at).total_seconds()
        return max(0, int(RECOVERY_RESEND_COOLDOWN_SECONDS - elapsed))

    async def verify_recovery_code(self, user_id: uuid.UUID, code: str) -> bool:
        """
        Verify recovery code and mark as used if valid

        A wrong guess counts against every active code. After
        MAX_RECOVERY_CODE_ATTEMPTS wrong guesses the code is burned and the
        user has to request a new one, so the six digits cannot be guessed
        within the code's lifetime.

        Args:
            user_id: UUID of the user
            code: 6-digit recovery code

        Returns:
            True if code is valid and not expired, False otherwise
        """
        # Get unused, non-expired recovery codes for user
        now = datetime.now(timezone.utc)
        recovery_codes = self.db.query(TOTPRecoveryCode).filter(
            TOTPRecoveryCode.user_id == user_id,
            TOTPRecoveryCode.is_used == False,
            TOTPRecoveryCode.expires_at > now
        ).all()
        
        if not recovery_codes:
            return False
        
        # Check each code using constant-time comparison
        for recovery_code_record in recovery_codes:
            try:
                if bcrypt.checkpw(code.encode(), recovery_code_record.code_hash.encode()):
                    # Mark code as used
                    recovery_code_record.is_used = True
                    recovery_code_record.used_at = datetime.now(timezone.utc)
                    self.db.commit()
                    return True
            except ValueError:
                # Invalid hash format, skip
                continue

        # Wrong code: count the attempt and burn codes that hit the limit
        for recovery_code_record in recovery_codes:
            attempts = (recovery_code_record.failed_attempts or 0) + 1
            recovery_code_record.failed_attempts = attempts
            if attempts >= MAX_RECOVERY_CODE_ATTEMPTS:
                recovery_code_record.is_used = True
                recovery_code_record.used_at = datetime.now(timezone.utc)
        self.db.commit()

        return False

    async def cleanup_expired_recovery_codes(self) -> int:
        """
        Clean up expired recovery codes (background job)
        
        Returns:
            Number of codes deleted
        """
        now = datetime.now(timezone.utc)
        
        # Delete expired codes
        deleted = self.db.query(TOTPRecoveryCode).filter(
            TOTPRecoveryCode.expires_at <= now
        ).delete()
        
        self.db.commit()
        
        return deleted

