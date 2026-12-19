# PasswordPolicyEngine Service

## Overview

The `PasswordPolicyEngine` service provides comprehensive password validation, strength assessment, history tracking, and rotation policy enforcement for the MKChain platform's Advanced Authentication & Security feature.

## Features

1. **Password Complexity Validation** - Enforces strong password requirements
2. **Password Strength Calculation** - Scores passwords from weak to very strong
3. **Password History Tracking** - Prevents reuse of last 5 passwords
4. **Password Rotation Policies** - Enforces organization-level password change requirements

## Usage

### Initialize the Service

```python
from sqlalchemy.orm import Session
from services.password_policy_engine import PasswordPolicyEngine

# Within a route or service that has db session
password_engine = PasswordPolicyEngine(db)
```

### 1. Validate Password Complexity

Checks if a password meets all security requirements:
- Minimum 8 characters
- Maximum 100 characters
- At least one uppercase letter
- At least one lowercase letter
- At least one number
- At least one special character

```python
result = password_engine.validate_password_complexity("SecureP@ss123")

if result.valid:
    print(f"Password is valid! Strength: {result.strength}")
else:
    print("Password validation failed:")
    for feedback in result.feedback:
        print(f"  - {feedback}")
```

**Response Object:**
```python
{
    "valid": True,
    "strength": "strong",
    "strength_score": 78,
    "requirements_met": {
        "min_length": True,
        "max_length": True,
        "uppercase": True,
        "lowercase": True,
        "number": True,
        "special_char": True
    },
    "feedback": []  # List of error messages if validation fails
}
```

### 2. Calculate Password Strength

Evaluates password strength on a 0-100 scale:

```python
strength = password_engine.calculate_password_strength("MyP@ssw0rd123")

print(f"Password strength: {strength.level}")  # weak, fair, strong, very strong
print(f"Password score: {strength.score}")     # 0-100
```

**Strength Levels:**
- **Weak** (0-39): Simple, short, or contains common patterns
- **Fair** (40-59): Moderate complexity
- **Strong** (60-79): Good complexity and length
- **Very Strong** (80-100): Excellent complexity, length, and uniqueness

**Scoring Factors:**
- Length (up to 30 points)
- Character diversity (up to 40 points)
- Character variety (up to 30 points)
- Penalties for repeated characters, sequential patterns, common words

### 3. Check Password History

Prevents password reuse by checking against the last 5 passwords:

```python
user_id = uuid.UUID("...")
is_in_history = password_engine.check_password_history(user_id, "OldPassword123!")

if is_in_history:
    print("Password has been used recently. Please choose a different password.")
else:
    print("Password has not been used recently.")
```

### 4. Add Password to History

After successfully changing a password, add the hashed password to history:

```python
import bcrypt

# Hash the password first
password_hash = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

# Add to history
password_engine.add_to_password_history(user_id, password_hash)
```

### 5. Check Rotation Required

Determine if a user needs to change their password based on organization policy:

```python
user_id = uuid.UUID("...")
org_id = uuid.UUID("...")

rotation_required, last_change = password_engine.check_rotation_required(user_id, org_id)

if rotation_required:
    if last_change:
        print(f"Password rotation required. Last changed: {last_change}")
    else:
        print("Password rotation required. No password history found.")
else:
    print("Password rotation not required at this time.")
```

**Note:** Rotation is only required if:
- Organization has `require_password_rotation` enabled
- Password is older than `password_rotation_days` (default: 90 days)

### 6. Get Requirements Description

Get human-readable descriptions of password requirements:

```python
requirements = password_engine.get_password_requirements_description()

for key, description in requirements.items():
    print(f"{key}: {description}")
```

## Complete Example: Password Change Flow

```python
from services.password_policy_engine import PasswordPolicyEngine
import bcrypt
import uuid

async def change_user_password(
    db: Session,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    new_password: str
) -> dict:
    """Complete password change flow with validation"""
    
    password_engine = PasswordPolicyEngine(db)
    
    # 1. Validate password complexity
    validation = password_engine.validate_password_complexity(new_password)
    if not validation.valid:
        return {
            "success": False,
            "errors": validation.feedback
        }
    
    # 2. Check password history (prevent reuse)
    if password_engine.check_password_history(user_id, new_password):
        return {
            "success": False,
            "errors": ["This password has been used recently. Please choose a different password."]
        }
    
    # 3. Hash the password
    password_hash = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    # 4. Update user's password in Supabase/database
    # ... your password update logic here ...
    
    # 5. Add to password history
    password_engine.add_to_password_history(user_id, password_hash)
    
    return {
        "success": True,
        "message": "Password changed successfully",
        "strength": validation.strength,
        "strength_score": validation.strength_score
    }
```

## Integration with Organization Security Policies

The `OrganizationSecurityPolicy` model controls password rotation requirements:

```python
# In OrganizationSecurityPolicy table
{
    "org_id": "uuid",
    "require_password_rotation": True,      # Enable/disable rotation
    "password_rotation_days": 90,            # Days before rotation required
    "updated_at": "2024-01-15T10:30:00Z"
}
```

## Database Models Used

### PasswordHistory
```python
{
    "id": "uuid",
    "user_id": "uuid",
    "password_hash": "bcrypt_hash",        # Hashed password
    "created_at": "2024-01-15T10:30:00Z"
}
```

Stores last 5 passwords per user to prevent reuse.

### OrganizationSecurityPolicy
```python
{
    "id": "uuid",
    "org_id": "uuid",
    "require_2fa": False,
    "enforce_2fa_grace_days": 7,
    "require_password_rotation": True,
    "password_rotation_days": 90,
    "session_expiry_days": 7,
    "updated_at": "2024-01-15T10:30:00Z",
    "updated_by": "uuid"
}
```

Controls organization-level security policies including password rotation.

## Security Considerations

1. **Password Storage**: Always use bcrypt with appropriate cost factor (12+) when storing passwords
2. **History Storage**: Password history stores bcrypt hashes, never plaintext
3. **Constant-Time Comparison**: The service uses bcrypt's built-in comparison which is constant-time
4. **Input Validation**: All inputs are validated before processing
5. **Database Queries**: Uses parameterized queries through SQLAlchemy ORM

## Testing

Comprehensive unit tests are available in `tests/test_password_policy_engine.py`:

```bash
# Run all password policy tests
python -m pytest tests/test_password_policy_engine.py -v

# Run specific test class
python -m pytest tests/test_password_policy_engine.py::TestPasswordComplexityValidation -v

# Run with coverage
python -m pytest tests/test_password_policy_engine.py --cov=services.password_policy_engine
```

## Requirements Mapping

This service satisfies the following requirements from the Advanced Authentication & Security spec:

- **Requirement 14.1-14.8**: Password complexity requirements
- **Requirement 16.1-16.6**: Password history and rotation policies

## Next Steps

After implementing this service, you should:

1. **Task 3.2**: Integrate HaveIBeenPwned API for breach detection
2. **Task 3.3**: Complete remaining unit tests for breach detection
3. **Task 3.4**: Create FastAPI endpoints for password validation
4. **Task 4.1**: Integrate with organization security policy management

## Support

For issues or questions, refer to:
- Design document: `.kiro/specs/advanced-authentication-security/design.md`
- Requirements: `.kiro/specs/advanced-authentication-security/requirements.md`
- Tasks: `.kiro/specs/advanced-authentication-security/tasks.md`
