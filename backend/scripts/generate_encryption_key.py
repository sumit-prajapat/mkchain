#!/usr/bin/env python3
"""
Generate a Fernet encryption key for TOTP secret encryption.

Usage:
    python scripts/generate_encryption_key.py

This will generate a secure encryption key that should be added to your .env file
as TOTP_ENCRYPTION_KEY.

IMPORTANT: Keep this key secure and never commit it to version control!
"""
from cryptography.fernet import Fernet


def main():
    """Generate and display a new Fernet encryption key."""
    key = Fernet.generate_key()
    key_str = key.decode()
    
    print("=" * 70)
    print("TOTP ENCRYPTION KEY GENERATED")
    print("=" * 70)
    print()
    print("Copy the following line to your .env file:")
    print()
    print(f"TOTP_ENCRYPTION_KEY={key_str}")
    print()
    print("=" * 70)
    print("IMPORTANT SECURITY NOTES:")
    print("=" * 70)
    print("1. Keep this key secure and private")
    print("2. Never commit this key to version control")
    print("3. Store it securely (e.g., password manager, secrets manager)")
    print("4. If the key is lost, all encrypted TOTP secrets will be unrecoverable")
    print("5. Rotate the key periodically for enhanced security")
    print("=" * 70)


if __name__ == "__main__":
    main()
