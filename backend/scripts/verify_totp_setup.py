#!/usr/bin/env python3
"""
Verify TOTP encryption setup is complete and working.

Usage:
    python scripts/verify_totp_setup.py
"""
import sys
import os

# Add parent directory to path to allow importing from core
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def verify_dependencies():
    """Verify all required dependencies are installed."""
    required_packages = {
        'pyotp': 'TOTP generation and validation',
        'qrcode': 'QR code generation',
        'cryptography': 'Fernet encryption',
        'bcrypt': 'Password hashing',
    }
    
    print("Checking dependencies...")
    missing_packages = []
    
    for package, description in required_packages.items():
        try:
            __import__(package)
            print(f"  ✓ {package:15} - {description}")
        except ImportError:
            print(f"  ✗ {package:15} - {description} (NOT INSTALLED)")
            missing_packages.append(package)
    
    if missing_packages:
        print(f"\nMissing packages: {', '.join(missing_packages)}")
        print("Install with: pip install -r requirements.txt")
        return False
    
    print("All dependencies installed!\n")
    return True


def verify_utilities():
    """Verify encryption utilities are importable."""
    print("Checking encryption utilities...")
    
    try:
        from core.security import (
            encrypt_totp_secret,
            decrypt_totp_secret,
            verify_encryption_key,
            get_fernet_cipher,
            EncryptionError,
        )
        print("  ✓ All encryption utilities imported successfully\n")
        return True
    except ImportError as e:
        print(f"  ✗ Failed to import encryption utilities: {e}\n")
        return False


def verify_config():
    """Verify encryption key configuration."""
    print("Checking encryption key configuration...")
    
    try:
        from core.config import get_settings
        settings = get_settings()
        
        if not settings.totp_encryption_key:
            print("  ✗ TOTP_ENCRYPTION_KEY is not configured")
            print("\nTo configure:")
            print("  1. Run: python scripts/generate_encryption_key.py")
            print("  2. Add the generated key to your .env file")
            print("  3. Restart the application\n")
            return False
        
        print(f"  ✓ TOTP_ENCRYPTION_KEY is configured (length: {len(settings.totp_encryption_key)})\n")
        return True
    except Exception as e:
        print(f"  ✗ Failed to check configuration: {e}\n")
        return False


def verify_encryption():
    """Verify encryption/decryption works."""
    print("Testing encryption/decryption...")
    
    try:
        from core.security import verify_encryption_key
        
        if verify_encryption_key():
            print("  ✓ Encryption key is valid and working correctly\n")
            return True
        else:
            print("  ✗ Encryption key validation failed")
            print("\nPossible issues:")
            print("  - TOTP_ENCRYPTION_KEY is not set in .env")
            print("  - TOTP_ENCRYPTION_KEY format is invalid")
            print("\nTo fix:")
            print("  1. Run: python scripts/generate_encryption_key.py")
            print("  2. Add the generated key to your .env file\n")
            return False
    except Exception as e:
        print(f"  ✗ Encryption test failed: {e}\n")
        return False


def verify_round_trip():
    """Verify full round-trip encryption/decryption."""
    print("Testing round-trip encryption/decryption...")
    
    try:
        from core.security import encrypt_totp_secret, decrypt_totp_secret
        
        test_secret = "JBSWY3DPEHPK3PXP"
        encrypted = encrypt_totp_secret(test_secret)
        decrypted = decrypt_totp_secret(encrypted)
        
        if decrypted == test_secret:
            print(f"  ✓ Round-trip test successful")
            print(f"    Original:  {test_secret}")
            print(f"    Encrypted: {encrypted[:50]}...")
            print(f"    Decrypted: {decrypted}\n")
            return True
        else:
            print(f"  ✗ Round-trip test failed")
            print(f"    Original:  {test_secret}")
            print(f"    Decrypted: {decrypted}\n")
            return False
    except Exception as e:
        print(f"  ✗ Round-trip test failed: {e}\n")
        return False


def main():
    """Run all verification checks."""
    print("=" * 70)
    print("TOTP ENCRYPTION SETUP VERIFICATION")
    print("=" * 70)
    print()
    
    checks = [
        ("Dependencies", verify_dependencies),
        ("Utilities", verify_utilities),
        ("Configuration", verify_config),
        ("Encryption", verify_encryption),
        ("Round-trip", verify_round_trip),
    ]
    
    results = {}
    for name, check_func in checks:
        try:
            results[name] = check_func()
        except Exception as e:
            print(f"  ✗ {name} check failed with error: {e}\n")
            results[name] = False
    
    # Summary
    print("=" * 70)
    print("VERIFICATION SUMMARY")
    print("=" * 70)
    
    all_passed = True
    for name, passed in results.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {status} - {name}")
        if not passed:
            all_passed = False
    
    print("=" * 70)
    
    if all_passed:
        print("\n✓ All checks passed! TOTP encryption is ready to use.\n")
        return 0
    else:
        print("\n✗ Some checks failed. Please review the output above.\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
