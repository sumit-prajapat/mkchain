# API Key Manager Service

## Overview

The API Key Manager service provides comprehensive API key lifecycle management for the MKChain platform, enabling users to generate, validate, scope, and manage API keys for programmatic access.

## Implementation Summary

### Database Model: `APIKey`

Located in: `models_auth_security.py`

**Table**: `api_keys`

**Columns**:
- `id` (UUID): Primary key
- `user_id` (UUID): Owner of the API key
- `org_id` (UUID): Organization the key belongs to
- `name` (VARCHAR 100): User-friendly name
- `key_prefix` (VARCHAR 20): Visible prefix for identification (e.g., `mkc_abc12345`)
- `key_hash` (VARCHAR 255): bcrypt hash of full key
- `scope` (VARCHAR 50): Access scope (`read_only`, `full_access`, `custom`)
- `custom_endpoints` (JSONB): List of allowed endpoints for custom scope
- `is_active` (BOOLEAN): Whether key is active
- `expires_at` (TIMESTAMPTZ): Optional expiration date
- `last_used_at` (TIMESTAMPTZ): Last usage timestamp
- `created_at` (TIMESTAMPTZ): Creation timestamp
- `revoked_at` (TIMESTAMPTZ): Revocation timestamp
- `revoked_by` (UUID): User who revoked the key

**Indexes**:
- `idx_api_keys_user_active` (user_id, is_active): Fast lookup of user's active keys
- `idx_api_keys_key_prefix` (key_prefix): Fast validation lookups
- `idx_api_keys_org` (org_id): Organization filtering
- `idx_api_keys_expires_at` (expires_at): Expiration cleanup

**Constraints**:
- `check_api_key_scope`: Ensures scope is one of: `read_only`, `full_access`, `custom`
- `key_hash` unique constraint: Prevents duplicate keys

### Service: `APIKeyManager`

Located in: `services/api_key_manager.py`

**Key Features**:

1. **Key Generation**
   - Format: `mkc_{8-char-prefix}_{64-char-secret}`
   - Cryptographically secure random generation
   - bcrypt hashing before storage
   - Full key displayed only once at creation

2. **Key Validation**
   - Constant-time comparison using bcrypt
   - Expiration checking
   - Prefix-based lookup optimization

3. **Scope Management**
   - `read_only`: GET requests only
   - `full_access`: All HTTP methods
   - `custom`: Specific endpoints defined in `custom_endpoints`

4. **Lifecycle Management**
   - Maximum 10 active keys per user
   - Key revocation (soft delete)
   - Automatic expiration cleanup
   - Last usage tracking

### Key Classes

#### `APIKeyContext`
Returned after successful validation, contains:
- `key_id`: UUID of the key
- `user_id`: Owner's UUID
- `org_id`: Organization UUID
- `scope`: Access scope
- `custom_endpoints`: List of allowed endpoints (for custom scope)

#### `APIKeyResponse`
Returned after key creation, contains:
- `key_id`: UUID of the key
- `full_key`: Complete key (shown once) - `mkc_{prefix}_{secret}`
- `prefix`: Visible prefix for display
- `name`: User-friendly name
- `scope`: Access scope
- `expires_at`: Expiration date (optional)
- `created_at`: Creation timestamp

#### `APIKeyInfo`
Returned when listing keys, contains:
- `key_id`: UUID of the key
- `prefix`: Visible prefix
- `name`: User-friendly name
- `scope`: Access scope
- `last_used_at`: Last usage timestamp
- `expires_at`: Expiration date (optional)
- `created_at`: Creation timestamp
- `is_active`: Active status

### API Methods

#### `create_api_key(user_id, org_id, name, scope='full_access', custom_endpoints=None, expires_at=None)`
Creates a new API key for the user.

**Parameters**:
- `user_id`: UUID of the user
- `org_id`: UUID of the organization
- `name`: Descriptive name for the key
- `scope`: Access scope (default: `full_access`)
- `custom_endpoints`: List of allowed endpoints (required if scope is `custom`)
- `expires_at`: Optional expiration datetime

**Returns**: `APIKeyResponse` with full key

**Raises**:
- `ValueError`: If max keys reached, invalid scope, or missing custom_endpoints

#### `validate_api_key(key)`
Validates an API key and returns context.

**Parameters**:
- `key`: Full API key string

**Returns**: `APIKeyContext` if valid, `None` if invalid

#### `check_scope_permission(key_context, endpoint, method)`
Checks if an API key has permission for an endpoint/method combination.

**Parameters**:
- `key_context`: `APIKeyContext` from `validate_api_key`
- `endpoint`: API endpoint path (e.g., `/api/analysis`)
- `method`: HTTP method (GET, POST, PUT, DELETE)

**Returns**: `bool` - True if permitted, False otherwise

#### `update_last_used(key_id)`
Updates the `last_used_at` timestamp for a key.

**Parameters**:
- `key_id`: UUID of the API key

#### `revoke_api_key(key_id, user_id, revoked_by=None)`
Revokes (deactivates) an API key.

**Parameters**:
- `key_id`: UUID of the key to revoke
- `user_id`: UUID of the user (for authorization)
- `revoked_by`: UUID of user performing revocation (optional)

**Returns**: `bool` - True if revoked, False if not found/unauthorized

#### `list_user_keys(user_id)`
Lists all active API keys for a user.

**Parameters**:
- `user_id`: UUID of the user

**Returns**: List of `APIKeyInfo` objects

#### `cleanup_expired_keys()`
Background job to automatically revoke expired keys.

**Returns**: `int` - Number of keys revoked

## Database Migration

Location: `database/supabase/008_api_keys.sql`

The migration includes:
- Table creation with all columns and constraints
- Indexes for performance
- Row-level security (RLS) policies
- Helper functions for key management
- Comments and documentation

**Key Functions**:
- `count_user_active_api_keys(user_id)`: Counts active keys for a user
- `revoke_expired_api_keys()`: Revokes expired keys (background job)
- `update_api_key_last_used(key_id)`: Updates last usage timestamp

## Testing

Location: `tests/test_api_key_manager.py`

**Test Coverage**:
- ✅ Key generation format (`mkc_{prefix}_{secret}`)
- ✅ Key hashing with bcrypt
- ✅ Maximum 10 keys per user enforcement
- ✅ Scope validation
- ✅ Custom endpoints requirement for custom scope
- ✅ Expiration handling
- ✅ Key validation
- ✅ Invalid format rejection
- ✅ Expired key rejection
- ✅ Wrong secret rejection
- ✅ Full access scope permissions
- ✅ Read-only scope restrictions
- ✅ Custom scope endpoint filtering
- ✅ Key revocation
- ✅ Authorization checks
- ✅ Key listing
- ✅ Last used tracking
- ✅ Automatic expiration cleanup

**All 18 tests passing** ✅

## Security Features

1. **Cryptographically Secure Generation**: Uses `secrets` module for random generation
2. **bcrypt Hashing**: Keys stored as bcrypt hashes, never in plaintext
3. **One-Time Display**: Full key shown only once at creation
4. **Expiration Support**: Optional automatic expiration
5. **Scope Restrictions**: Fine-grained access control
6. **Authorization Checks**: Users can only manage their own keys
7. **Audit Trail**: Tracks creation, usage, and revocation

## Requirements Satisfied

- ✅ **4.1**: Cryptographically random 64-character key generation
- ✅ **4.2**: Descriptive name required
- ✅ **4.3**: Optional expiry date support
- ✅ **4.4**: Full key displayed only once at creation
- ✅ **4.5**: Keys stored as bcrypt hashes
- ✅ **4.6**: Audit logging for creation events
- ✅ **4.7**: Maximum 10 active keys per user
- ✅ **4.8**: Default full access scope
- ✅ **22.1**: 8-character visible prefix
- ✅ **22.2**: Prefix displayed in key listings
- ✅ **22.3**: Format `mkc_{prefix}_{secret}`
- ✅ **22.4**: Only prefix shown in listings

## Usage Example

```python
from sqlalchemy.orm import Session
from services.api_key_manager import APIKeyManager

# Initialize service
manager = APIKeyManager(db_session)

# Create API key
key_response = await manager.create_api_key(
    user_id=user_uuid,
    org_id=org_uuid,
    name="CI/CD Pipeline Key",
    scope="read_only",
    expires_at=datetime.now(timezone.utc) + timedelta(days=30)
)

print(f"API Key (save this, shown only once): {key_response.full_key}")
print(f"Key Prefix: {key_response.prefix}")

# Validate API key
context = await manager.validate_api_key(key_from_request)
if context:
    # Check permissions
    if await manager.check_scope_permission(context, "/api/analysis", "GET"):
        # Update last used
        await manager.update_last_used(context.key_id)
        # Process request...
    else:
        # Return 403 Forbidden
```

## Next Steps

After this task (6.1), the following tasks should be implemented:

- **Task 6.2**: Create API routes for key management
- **Task 6.3**: Implement API key authentication middleware
- **Task 6.4**: Additional integration testing (if needed)

