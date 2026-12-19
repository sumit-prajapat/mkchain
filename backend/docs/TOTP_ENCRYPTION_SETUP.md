# TOTP Encryption Setup Guide

This guide explains how to set up TOTP secret encryption for the Advanced Authentication & Security feature.

## Overview

TOTP (Time-based One-Time Password) secrets must be stored encrypted in the database for security. We use Fernet symmetric encryption from the `cryptography` library to protect these secrets.

## Prerequisites

The following dependencies must be installed (already added to `requirements.txt`):
- `pyotp==2.9.0` - TOTP generation and validation
- `qrcode[pil]==7.4.2` - QR code generation for 2FA setup
- `cryptography==41.0.7` - Fernet encryption
- `bcrypt==4.1.2` - Password and backup code hashing

## Setup Steps

### 1. Generate Encryption Key

Run the key generation script:

```bash
cd backend
python scripts/generate_encryption_key.py
```

This will output a secure Fernet encryption key that looks like:

```
TOTP_ENCRYPTION_KEY=jzzJMxP1trNSVAX3OqpHq_6GMKAL8d1k1ti2Jpn1aiA=
```

### 2. Add Key to Environment

Copy the generated key to your `.env` file:

```bash
# Authentication & Security Configuration
TOTP_ENCRYPTION_KEY=your_generated_key_here
```

**IMPORTANT**: 
- Never commit the `.env` file to version control
- Store the key securely (password manager, secrets manager, etc.)
- If the key is lost, all encrypted TOTP secrets will be unrecoverable

### 3. Verify Setup

You can verify the encryption key is properly configured by running:

```bash
python -c "from core.security import verify_encryption_key; print('Encryption key is valid!' if verify_encryption_key() else 'Encryption key is INVALID!')"
```

## Usage

### Encrypting a TOTP Secret

```python
from core.security import encrypt_totp_secret

secret = "JBSWY3DPEHPK3PXP"  # Base32 encoded TOTP secret
encrypted_secret = encrypt_totp_secret(secret)
# Store encrypted_secret in database
```

### Decrypting a TOTP Secret

```python
from core.security import decrypt_totp_secret

# Retrieve encrypted_secret from database
decrypted_secret = decrypt_totp_secret(encrypted_secret)
# Use decrypted_secret for TOTP validation
```

### Error Handling

```python
from core.security import encrypt_totp_secret, EncryptionError

try:
    encrypted = encrypt_totp_secret(secret)
except EncryptionError as e:
    # Handle encryption error (missing key, invalid format, etc.)
    print(f"Encryption failed: {e}")
```

## Security Considerations

### Key Storage

- **Development**: Store in `.env` file (never commit!)
- **Production**: Use environment variables or a secrets manager (AWS Secrets Manager, Azure Key Vault, HashiCorp Vault)

### Key Rotation

To rotate the encryption key:

1. Generate a new key: `python scripts/generate_encryption_key.py`
2. Support dual keys temporarily during migration
3. Re-encrypt all existing TOTP secrets with the new key
4. Remove the old key

**Note**: Key rotation implementation is planned for a future task.

### Encryption Algorithm

- **Algorithm**: Fernet (symmetric encryption)
- **Key Size**: 256-bit
- **Features**:
  - Authenticated encryption (AES-128 in CBC mode + HMAC)
  - Timestamp included (prevents replay attacks)
  - Automatic padding

### Compliance

This encryption implementation aligns with:
- **Requirement 23.2**: Use bcrypt or Argon2 for password hashing with appropriate work factors
- **Requirement 1.1**: TOTP_Service SHALL generate a unique secret key
- **Requirement 1.2**: Store secrets in encrypted format

## Testing

Run the encryption tests:

```bash
pytest tests/test_totp_encryption.py -v
```

Expected output:
```
tests/test_totp_encryption.py::TestTOTPEncryption::test_encrypt_totp_secret_success PASSED
tests/test_totp_encryption.py::TestTOTPEncryption::test_decrypt_totp_secret_success PASSED
tests/test_totp_encryption.py::TestTOTPEncryption::test_encrypt_empty_secret_fails PASSED
tests/test_totp_encryption.py::TestTOTPEncryption::test_decrypt_invalid_token_fails PASSED
... (11 tests total)
```

## Troubleshooting

### "TOTP_ENCRYPTION_KEY is not configured"

**Cause**: The `TOTP_ENCRYPTION_KEY` environment variable is not set.

**Solution**: 
1. Generate a key: `python scripts/generate_encryption_key.py`
2. Add it to your `.env` file
3. Restart the application

### "Invalid TOTP_ENCRYPTION_KEY format"

**Cause**: The encryption key is not a valid Fernet key.

**Solution**:
1. Generate a new key: `python scripts/generate_encryption_key.py`
2. Replace the invalid key in `.env`
3. Ensure no extra spaces or characters in the key

### "Failed to decrypt TOTP secret: Invalid or corrupted token"

**Cause**: The encrypted secret was encrypted with a different key, or the data is corrupted.

**Solution**:
1. Verify the encryption key matches the one used to encrypt the secret
2. If key rotation occurred, ensure the correct key is being used
3. If data is corrupted, the user will need to re-setup 2FA

## API Reference

### `encrypt_totp_secret(secret: str) -> str`

Encrypts a TOTP secret using Fernet symmetric encryption.

**Parameters:**
- `secret` (str): Plaintext TOTP secret (base32 encoded string)

**Returns:**
- `str`: Encrypted secret (base64 encoded)

**Raises:**
- `EncryptionError`: If encryption fails or key is not configured

**Example:**
```python
encrypted = encrypt_totp_secret("JBSWY3DPEHPK3PXP")
# Returns: "gAAAAABl..."
```

### `decrypt_totp_secret(encrypted_secret: str) -> str`

Decrypts a TOTP secret using Fernet symmetric encryption.

**Parameters:**
- `encrypted_secret` (str): Encrypted secret (base64 encoded string)

**Returns:**
- `str`: Decrypted plaintext TOTP secret

**Raises:**
- `EncryptionError`: If decryption fails or token is invalid

**Example:**
```python
decrypted = decrypt_totp_secret("gAAAAABl...")
# Returns: "JBSWY3DPEHPK3PXP"
```

### `verify_encryption_key() -> bool`

Verifies that the TOTP encryption key is properly configured and valid.

**Returns:**
- `bool`: True if encryption key is valid, False otherwise

**Example:**
```python
if verify_encryption_key():
    print("Encryption key is valid")
else:
    print("Encryption key is invalid or not configured")
```

## References

- [Cryptography Documentation](https://cryptography.io/en/latest/)
- [Fernet Specification](https://github.com/fernet/spec/)
- [TOTP RFC 6238](https://tools.ietf.org/html/rfc6238)
