"""Tests for TOTP secret encryption/decryption utilities."""
import pytest
from cryptography.fernet import Fernet
from unittest.mock import patch, MagicMock

from core.security import (
    encrypt_totp_secret,
    decrypt_totp_secret,
    verify_encryption_key,
    get_fernet_cipher,
    EncryptionError,
)


class TestTOTPEncryption:
    """Test TOTP secret encryption/decryption functionality."""
    
    @pytest.fixture
    def valid_encryption_key(self):
        """Generate a valid Fernet encryption key for testing."""
        return Fernet.generate_key().decode()
    
    @pytest.fixture
    def mock_settings(self, valid_encryption_key):
        """Mock settings with valid encryption key."""
        settings = MagicMock()
        settings.totp_encryption_key = valid_encryption_key
        return settings
    
    def test_encrypt_totp_secret_success(self, mock_settings):
        """Test successful encryption of TOTP secret."""
        with patch('core.security.get_settings', return_value=mock_settings):
            secret = "JBSWY3DPEHPK3PXP"
            encrypted = encrypt_totp_secret(secret)
            
            assert encrypted is not None
            assert encrypted != secret
            assert isinstance(encrypted, str)
    
    def test_decrypt_totp_secret_success(self, mock_settings):
        """Test successful decryption of TOTP secret."""
        with patch('core.security.get_settings', return_value=mock_settings):
            secret = "JBSWY3DPEHPK3PXP"
            encrypted = encrypt_totp_secret(secret)
            decrypted = decrypt_totp_secret(encrypted)
            
            assert decrypted == secret
    
    def test_encrypt_empty_secret_fails(self, mock_settings):
        """Test that encrypting empty secret raises error."""
        with patch('core.security.get_settings', return_value=mock_settings):
            with pytest.raises(EncryptionError, match="Secret cannot be empty"):
                encrypt_totp_secret("")
    
    def test_decrypt_empty_secret_fails(self, mock_settings):
        """Test that decrypting empty secret raises error."""
        with patch('core.security.get_settings', return_value=mock_settings):
            with pytest.raises(EncryptionError, match="Encrypted secret cannot be empty"):
                decrypt_totp_secret("")
    
    def test_decrypt_invalid_token_fails(self, mock_settings):
        """Test that decrypting invalid token raises error."""
        with patch('core.security.get_settings', return_value=mock_settings):
            with pytest.raises(EncryptionError, match="Invalid or corrupted token"):
                decrypt_totp_secret("invalid_encrypted_data")
    
    def test_get_fernet_cipher_no_key_configured(self):
        """Test that get_fernet_cipher fails when key is not configured."""
        settings = MagicMock()
        settings.totp_encryption_key = ""
        
        with patch('core.security.get_settings', return_value=settings):
            with pytest.raises(EncryptionError, match="TOTP_ENCRYPTION_KEY is not configured"):
                get_fernet_cipher()
    
    def test_get_fernet_cipher_invalid_key_format(self):
        """Test that get_fernet_cipher fails with invalid key format."""
        settings = MagicMock()
        settings.totp_encryption_key = "invalid_key_format"
        
        with patch('core.security.get_settings', return_value=settings):
            with pytest.raises(EncryptionError, match="Invalid TOTP_ENCRYPTION_KEY format"):
                get_fernet_cipher()
    
    def test_verify_encryption_key_valid(self, mock_settings):
        """Test verification succeeds with valid key."""
        with patch('core.security.get_settings', return_value=mock_settings):
            assert verify_encryption_key() is True
    
    def test_verify_encryption_key_invalid(self):
        """Test verification fails with invalid key."""
        settings = MagicMock()
        settings.totp_encryption_key = ""
        
        with patch('core.security.get_settings', return_value=settings):
            assert verify_encryption_key() is False
    
    def test_round_trip_encryption(self, mock_settings):
        """Test full round-trip encryption/decryption with various secrets."""
        with patch('core.security.get_settings', return_value=mock_settings):
            test_secrets = [
                "JBSWY3DPEHPK3PXP",
                "ABCDEFGHIJKLMNOP",
                "1234567890ABCDEF",
                "BASE32ENCODEDSECRET",
            ]
            
            for secret in test_secrets:
                encrypted = encrypt_totp_secret(secret)
                decrypted = decrypt_totp_secret(encrypted)
                assert decrypted == secret, f"Round-trip failed for secret: {secret}"
    
    def test_encrypted_secrets_are_unique(self, mock_settings):
        """Test that encrypting the same secret multiple times produces different results."""
        with patch('core.security.get_settings', return_value=mock_settings):
            secret = "JBSWY3DPEHPK3PXP"
            
            encrypted1 = encrypt_totp_secret(secret)
            encrypted2 = encrypt_totp_secret(secret)
            
            # Fernet includes a timestamp, so encryptions should differ
            # But both should decrypt to the same value
            assert encrypted1 != encrypted2
            assert decrypt_totp_secret(encrypted1) == secret
            assert decrypt_totp_secret(encrypted2) == secret
