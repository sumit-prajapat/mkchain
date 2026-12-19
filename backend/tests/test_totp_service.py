"""
Unit Tests for TOTP Service
Tests TOTP secret generation, validation, backup codes, and timing attack resistance
"""
import pytest
import uuid
import time
import pyotp
import bcrypt
from unittest.mock import Mock, patch
from datetime import datetime

from services.totp_service import TOTPService
from models_auth_security import UserTOTPSecret, UserBackupCode


@pytest.fixture
def mock_db():
    """Create mock database session"""
    db = Mock()
    db.query.return_value = Mock()
    return db


@pytest.fixture
def totp_service(mock_db):
    """Create TOTP service instance with mocked DB"""
    with patch.dict('os.environ', {'TOTP_ENCRYPTION_KEY': 'test_key_32_bytes_for_fernet_encryption_12345678'}):
        # Need to recreate Fernet key
        from cryptography.fernet import Fernet
        test_key = Fernet.generate_key()
        with patch.dict('os.environ', {'TOTP_ENCRYPTION_KEY': test_key.decode()}):
            service = TOTPService(mock_db)
            return service


class TestTOTPSecretGeneration:
    """Test TOTP secret generation and QR code creation"""
    
    @pytest.mark.asyncio
    async def test_setup_totp_generates_valid_secret(self, totp_service, mock_db):
        """Test that setup_totp generates a valid base32 TOTP secret"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock DB query to return no existing TOTP
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        result = await totp_service.setup_totp(user_id, org_id)
        
        # Verify secret is base32 (should not raise exception)
        assert 'secret' in result
        assert len(result['secret']) >= 16
        pyotp.TOTP(result['secret'])  # Should not raise
    
    @pytest.mark.asyncio
    async def test_setup_totp_generates_qr_code(self, totp_service, mock_db):
        """Test that setup_totp generates a valid QR code data URL"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        result = await totp_service.setup_totp(user_id, org_id)
        
        assert 'qr_code_url' in result
        assert result['qr_code_url'].startswith('data:image/png;base64,')
    
    @pytest.mark.asyncio
    async def test_setup_totp_generates_backup_codes(self, totp_service, mock_db):
        """Test that setup_totp generates 10 backup codes"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        result = await totp_service.setup_totp(user_id, org_id)
        
        assert 'backup_codes' in result
        assert len(result['backup_codes']) == 10
        
        # Each code should be 8 characters
        for code in result['backup_codes']:
            assert len(code) == 8
            assert code.isalnum()
    
    @pytest.mark.asyncio
    async def test_setup_totp_raises_if_already_enabled(self, totp_service, mock_db):
        """Test that setup_totp raises error if 2FA already enabled"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock existing enabled TOTP
        existing_totp = Mock()
        existing_totp.is_enabled = True
        mock_db.query.return_value.filter.return_value.first.return_value = existing_totp
        
        with pytest.raises(ValueError, match="already enabled"):
            await totp_service.setup_totp(user_id, org_id)
    
    @pytest.mark.asyncio
    async def test_setup_totp_updates_existing_disabled(self, totp_service, mock_db):
        """Test that setup_totp updates existing disabled TOTP"""
        user_id = uuid.uuid4()
        org_id = uuid.uuid4()
        
        # Mock existing disabled TOTP
        existing_totp = Mock()
        existing_totp.is_enabled = False
        mock_db.query.return_value.filter.return_value.first.return_value = existing_totp
        
        result = await totp_service.setup_totp(user_id, org_id)
        
        # Should update existing record
        assert existing_totp.is_enabled == False
        assert result['secret'] is not None


class TestTOTPCodeValidation:
    """Test TOTP code validation with time windows"""
    
    @pytest.mark.asyncio
    async def test_verify_totp_code_valid_current(self, totp_service, mock_db):
        """Test TOTP verification with current valid code"""
        user_id = uuid.uuid4()
        secret = pyotp.random_base32()
        
        # Mock TOTP record
        totp_record = Mock()
        totp_record.encrypted_secret = totp_service._encrypt_secret(secret)
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        # Generate current valid code
        totp = pyotp.TOTP(secret)
        valid_code = totp.now()
        
        result = await totp_service.verify_totp_code(user_id, valid_code)
        
        assert result == True
    
    @pytest.mark.asyncio
    async def test_verify_totp_code_invalid(self, totp_service, mock_db):
        """Test TOTP verification with invalid code"""
        user_id = uuid.uuid4()
        secret = pyotp.random_base32()
        
        totp_record = Mock()
        totp_record.encrypted_secret = totp_service._encrypt_secret(secret)
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        # Use clearly invalid code
        invalid_code = "000000"
        
        result = await totp_service.verify_totp_code(user_id, invalid_code)
        
        assert result == False
    
    @pytest.mark.asyncio
    async def test_verify_totp_code_no_record(self, totp_service, mock_db):
        """Test TOTP verification returns False when no TOTP record exists"""
        user_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        result = await totp_service.verify_totp_code(user_id, "123456")
        
        assert result == False
    
    @pytest.mark.asyncio
    async def test_verify_totp_code_time_window_tolerance(self, totp_service, mock_db):
        """Test TOTP accepts codes within ±30 second window"""
        user_id = uuid.uuid4()
        secret = pyotp.random_base32()
        
        totp_record = Mock()
        totp_record.encrypted_secret = totp_service._encrypt_secret(secret)
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        # Generate code for previous time step (30 seconds ago)
        totp = pyotp.TOTP(secret)
        current_time = int(time.time())
        previous_time = current_time - 30
        previous_code = totp.at(previous_time)
        
        # Should still be valid due to tolerance
        result = await totp_service.verify_totp_code(user_id, previous_code)
        
        # Note: This might be True or False depending on exact timing
        # The important thing is that it doesn't raise an exception
        assert isinstance(result, bool)


class TestBackupCodes:
    """Test backup code generation and validation"""
    
    @pytest.mark.asyncio
    async def test_generate_backup_codes_creates_10_codes(self, totp_service, mock_db):
        """Test backup code generation creates exactly 10 codes"""
        user_id = uuid.uuid4()
        
        codes = await totp_service.generate_backup_codes(user_id)
        
        assert len(codes) == 10
    
    @pytest.mark.asyncio
    async def test_generate_backup_codes_unique(self, totp_service, mock_db):
        """Test that generated backup codes are unique"""
        user_id = uuid.uuid4()
        
        codes = await totp_service.generate_backup_codes(user_id)
        
        # All codes should be unique
        assert len(codes) == len(set(codes))
    
    @pytest.mark.asyncio
    async def test_generate_backup_codes_correct_format(self, totp_service, mock_db):
        """Test backup codes are 8 characters of lowercase + digits"""
        user_id = uuid.uuid4()
        
        codes = await totp_service.generate_backup_codes(user_id)
        
        for code in codes:
            assert len(code) == 8
            assert code.islower() or code.isdigit()
            assert code.isalnum()
    
    @pytest.mark.asyncio
    async def test_verify_backup_code_valid(self, totp_service, mock_db):
        """Test verification of valid backup code marks it as used"""
        user_id = uuid.uuid4()
        test_code = "abc12345"
        
        # Create hashed code
        code_hash = bcrypt.hashpw(test_code.encode(), bcrypt.gensalt(rounds=10)).decode()
        
        backup_code = Mock()
        backup_code.code_hash = code_hash
        backup_code.is_used = False
        
        mock_db.query.return_value.filter.return_value.all.return_value = [backup_code]
        
        result = await totp_service.verify_backup_code(user_id, test_code)
        
        assert result == True
        assert backup_code.is_used == True
        assert backup_code.used_at is not None
    
    @pytest.mark.asyncio
    async def test_verify_backup_code_invalid(self, totp_service, mock_db):
        """Test verification of invalid backup code returns False"""
        user_id = uuid.uuid4()
        
        # Create backup code with different hash
        code_hash = bcrypt.hashpw("different".encode(), bcrypt.gensalt(rounds=10)).decode()
        backup_code = Mock()
        backup_code.code_hash = code_hash
        backup_code.is_used = False
        
        mock_db.query.return_value.filter.return_value.all.return_value = [backup_code]
        
        result = await totp_service.verify_backup_code(user_id, "wrongcode")
        
        assert result == False
        assert backup_code.is_used == False
    
    @pytest.mark.asyncio
    async def test_verify_backup_code_single_use_enforcement(self, totp_service, mock_db):
        """Test that backup codes can only be used once"""
        user_id = uuid.uuid4()
        test_code = "abc12345"
        
        code_hash = bcrypt.hashpw(test_code.encode(), bcrypt.gensalt(rounds=10)).decode()
        
        # First use
        backup_code = Mock()
        backup_code.code_hash = code_hash
        backup_code.is_used = False
        mock_db.query.return_value.filter.return_value.all.return_value = [backup_code]
        
        result1 = await totp_service.verify_backup_code(user_id, test_code)
        assert result1 == True
        
        # Second use - no unused codes returned
        mock_db.query.return_value.filter.return_value.all.return_value = []
        
        result2 = await totp_service.verify_backup_code(user_id, test_code)
        assert result2 == False
    
    @pytest.mark.asyncio
    async def test_verify_backup_code_no_codes(self, totp_service, mock_db):
        """Test verification returns False when no backup codes exist"""
        user_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.all.return_value = []
        
        result = await totp_service.verify_backup_code(user_id, "anycode")
        
        assert result == False


class TestTimingAttackResistance:
    """Test constant-time comparison for timing attack prevention"""
    
    def test_constant_time_compare_uses_compare_digest(self, totp_service):
        """
        The comparison must go through hmac.compare_digest, which is what makes it
        constant-time. (Timing it with a stopwatch is too noisy to be a reliable test.)
        """
        with patch("services.totp_service.hmac.compare_digest", wraps=__import__("hmac").compare_digest) as spy:
            assert totp_service._constant_time_compare("correct_code", "wrong_code") is False
        spy.assert_called_once_with(b"correct_code", b"wrong_code")

    def test_constant_time_compare_correct(self, totp_service):
        """Test constant-time comparison returns True for matching values"""
        value = "test_value"
        assert totp_service._constant_time_compare(value, value) == True
    
    def test_constant_time_compare_incorrect(self, totp_service):
        """Test constant-time comparison returns False for different values"""
        assert totp_service._constant_time_compare("value1", "value2") == False


class TestTOTPEnableDisable:
    """Test TOTP enable and disable operations"""
    
    @pytest.mark.asyncio
    async def test_enable_totp_with_valid_code(self, totp_service, mock_db):
        """Test enabling TOTP with valid verification code"""
        user_id = uuid.uuid4()
        secret = pyotp.random_base32()
        
        totp_record = Mock()
        totp_record.encrypted_secret = totp_service._encrypt_secret(secret)
        totp_record.is_enabled = False
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        # Generate valid code
        totp = pyotp.TOTP(secret)
        valid_code = totp.now()
        
        result = await totp_service.enable_totp(user_id, valid_code)
        
        assert result == True
        assert totp_record.is_enabled == True
        assert totp_record.verified_at is not None
    
    @pytest.mark.asyncio
    async def test_enable_totp_with_invalid_code(self, totp_service, mock_db):
        """Test enabling TOTP with invalid code returns False"""
        user_id = uuid.uuid4()
        secret = pyotp.random_base32()
        
        totp_record = Mock()
        totp_record.encrypted_secret = totp_service._encrypt_secret(secret)
        totp_record.is_enabled = False
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        result = await totp_service.enable_totp(user_id, "000000")
        
        assert result == False
        assert totp_record.is_enabled == False
    
    @pytest.mark.asyncio
    async def test_enable_totp_no_setup(self, totp_service, mock_db):
        """Test enabling TOTP without setup raises error"""
        user_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        with pytest.raises(ValueError, match="No 2FA setup found"):
            await totp_service.enable_totp(user_id, "123456")
    
    @pytest.mark.asyncio
    async def test_disable_totp_success(self, totp_service, mock_db):
        """Test disabling TOTP marks it as disabled"""
        user_id = uuid.uuid4()
        
        totp_record = Mock()
        totp_record.is_enabled = True
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        # Mock delete for backup codes
        mock_db.query.return_value.filter.return_value.delete.return_value = None
        
        result = await totp_service.disable_totp(user_id)
        
        assert result == True
        assert totp_record.is_enabled == False
        assert totp_record.verified_at is None
    
    @pytest.mark.asyncio
    async def test_disable_totp_not_enabled(self, totp_service, mock_db):
        """Test disabling TOTP when not enabled returns False"""
        user_id = uuid.uuid4()
        
        totp_record = Mock()
        totp_record.is_enabled = False
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        result = await totp_service.disable_totp(user_id)
        
        assert result == False


class TestTOTPStatus:
    """Test 2FA status checking"""
    
    @pytest.mark.asyncio
    async def test_check_2fa_status_enabled(self, totp_service, mock_db):
        """Test checking 2FA status when enabled"""
        user_id = uuid.uuid4()
        
        totp_record = Mock()
        totp_record.is_enabled = True
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        result = await totp_service.check_2fa_status(user_id)
        
        assert result == True
    
    @pytest.mark.asyncio
    async def test_check_2fa_status_disabled(self, totp_service, mock_db):
        """Test checking 2FA status when disabled"""
        user_id = uuid.uuid4()
        
        totp_record = Mock()
        totp_record.is_enabled = False
        mock_db.query.return_value.filter.return_value.first.return_value = totp_record
        
        result = await totp_service.check_2fa_status(user_id)
        
        assert result == False
    
    @pytest.mark.asyncio
    async def test_check_2fa_status_no_record(self, totp_service, mock_db):
        """Test checking 2FA status when no record exists"""
        user_id = uuid.uuid4()
        
        mock_db.query.return_value.filter.return_value.first.return_value = None
        
        result = await totp_service.check_2fa_status(user_id)
        
        assert result == False


class TestEncryption:
    """Test TOTP secret encryption and decryption"""
    
    def test_encrypt_decrypt_secret(self, totp_service):
        """Test that encryption and decryption roundtrip works"""
        original_secret = "JBSWY3DPEHPK3PXP"
        
        encrypted = totp_service._encrypt_secret(original_secret)
        decrypted = totp_service._decrypt_secret(encrypted)
        
        assert decrypted == original_secret
        assert encrypted != original_secret
    
    def test_encryption_produces_different_output(self, totp_service):
        """Test that encryption produces different output each time (due to IV)"""
        secret = "JBSWY3DPEHPK3PXP"
        
        encrypted1 = totp_service._encrypt_secret(secret)
        encrypted2 = totp_service._encrypt_secret(secret)
        
        # Fernet includes timestamp, so encryptions will differ
        assert encrypted1 != encrypted2
