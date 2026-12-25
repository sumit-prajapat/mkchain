"""Security utilities: JWT validation, token extraction, TOTP encryption."""
from functools import lru_cache
from typing import Any, Optional
from uuid import UUID

import jwt
from jwt import PyJWKClient, PyJWTError
from cryptography.fernet import Fernet, InvalidToken

from core.config import get_settings


class AuthError(Exception):
    """Raised when authentication fails"""
    pass


class EncryptionError(Exception):
    """Raised when encryption/decryption operations fail"""
    pass


def get_require_auth() -> bool:
    """Check if authentication is required"""
    settings = get_settings()
    return settings.require_auth


_ASYMMETRIC_ALGORITHMS = ("RS256", "ES256")


@lru_cache
def _jwks_client(supabase_url: str) -> PyJWKClient:
    # Keys are cached by the client, so the endpoint is only hit on a cache miss.
    return PyJWKClient(f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json")


def _verification_key(token: str) -> tuple[Any, str]:
    """Return (key, algorithm) for a Supabase token, based on its header."""
    settings = get_settings()
    try:
        algorithm = jwt.get_unverified_header(token).get("alg")
    except PyJWTError as exc:
        raise AuthError("Invalid or expired token") from exc

    if algorithm == "HS256":
        if not settings.supabase_jwt_secret:
            raise AuthError("SUPABASE_JWT_SECRET is not configured")
        return settings.supabase_jwt_secret, algorithm

    if algorithm in _ASYMMETRIC_ALGORITHMS:
        if not settings.supabase_url:
            raise AuthError("SUPABASE_URL is not configured")
        try:
            return _jwks_client(settings.supabase_url).get_signing_key_from_jwt(token).key, algorithm
        except PyJWTError as exc:
            raise AuthError("Invalid or expired token") from exc

    raise AuthError("Unsupported token algorithm")


def decode_supabase_jwt(token: str) -> dict[str, Any]:
    """
    Decode and validate a Supabase access token.

    Supports the legacy shared secret (HS256) and asymmetric signing keys
    (RS256/ES256) published at the project's JWKS endpoint.

    Raises:
        AuthError: If token is invalid or expired
    """
    key, algorithm = _verification_key(token)

    try:
        payload = jwt.decode(
            token,
            key,
            algorithms=[algorithm],
            audience="authenticated",
        )
    except PyJWTError as exc:
        raise AuthError("Invalid or expired token") from exc

    sub = payload.get("sub")
    if not sub:
        raise AuthError("Token missing subject")
    
    try:
        UUID(str(sub))
    except ValueError as exc:
        raise AuthError("Invalid user id in token") from exc

    return payload


def extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    """Extract Bearer token from Authorization header."""
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None


# ============================================================================
# TOTP Secret Encryption/Decryption Utilities
# ============================================================================

def get_fernet_cipher() -> Fernet:
    """
    Get Fernet cipher instance using the encryption key from settings.
    
    Returns:
        Fernet: Configured Fernet cipher instance
        
    Raises:
        EncryptionError: If encryption key is not configured or invalid
    """
    settings = get_settings()
    
    if not settings.totp_encryption_key:
        raise EncryptionError(
            "TOTP_ENCRYPTION_KEY is not configured. "
            "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )
    
    try:
        # Ensure the key is in bytes format
        key = settings.totp_encryption_key.encode() if isinstance(settings.totp_encryption_key, str) else settings.totp_encryption_key
        return Fernet(key)
    except Exception as exc:
        raise EncryptionError(f"Invalid TOTP_ENCRYPTION_KEY format: {exc}") from exc


def encrypt_totp_secret(secret: str) -> str:
    """
    Encrypt a TOTP secret using Fernet symmetric encryption.
    
    Args:
        secret: Plaintext TOTP secret (base32 encoded string)
        
    Returns:
        str: Encrypted secret (base64 encoded)
        
    Raises:
        EncryptionError: If encryption fails
        
    Example:
        >>> encrypted = encrypt_totp_secret("JBSWY3DPEHPK3PXP")
        >>> # Returns: "gAAAAABl..."
    """
    if not secret:
        raise EncryptionError("Secret cannot be empty")
    
    try:
        cipher = get_fernet_cipher()
        encrypted_bytes = cipher.encrypt(secret.encode('utf-8'))
        return encrypted_bytes.decode('utf-8')
    except EncryptionError:
        raise
    except Exception as exc:
        raise EncryptionError(f"Failed to encrypt TOTP secret: {exc}") from exc


def decrypt_totp_secret(encrypted_secret: str) -> str:
    """
    Decrypt a TOTP secret using Fernet symmetric encryption.
    
    Args:
        encrypted_secret: Encrypted secret (base64 encoded string)
        
    Returns:
        str: Decrypted plaintext TOTP secret
        
    Raises:
        EncryptionError: If decryption fails or token is invalid
        
    Example:
        >>> decrypted = decrypt_totp_secret("gAAAAABl...")
        >>> # Returns: "JBSWY3DPEHPK3PXP"
    """
    if not encrypted_secret:
        raise EncryptionError("Encrypted secret cannot be empty")
    
    try:
        cipher = get_fernet_cipher()
        decrypted_bytes = cipher.decrypt(encrypted_secret.encode('utf-8'))
        return decrypted_bytes.decode('utf-8')
    except InvalidToken as exc:
        raise EncryptionError("Failed to decrypt TOTP secret: Invalid or corrupted token") from exc
    except EncryptionError:
        raise
    except Exception as exc:
        raise EncryptionError(f"Failed to decrypt TOTP secret: {exc}") from exc


def verify_encryption_key() -> bool:
    """
    Verify that the TOTP encryption key is properly configured and valid.
    
    Performs a round-trip encryption/decryption test.
    
    Returns:
        bool: True if encryption key is valid, False otherwise
        
    Example:
        >>> if verify_encryption_key():
        ...     print("Encryption key is valid")
    """
    test_secret = "TEST_SECRET_123"
    
    try:
        encrypted = encrypt_totp_secret(test_secret)
        decrypted = decrypt_totp_secret(encrypted)
        return decrypted == test_secret
    except EncryptionError:
        return False
