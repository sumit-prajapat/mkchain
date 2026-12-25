# API Key Scoping and Permission Checks

## Overview

This document describes the implementation of API key scoping and permission checks for the MKChain platform. The implementation enforces scope-based access control for API keys, ensuring that keys can be restricted to specific operations and endpoints.

## Requirements Implemented

This implementation satisfies requirements 5.1-5.5 from the Advanced Authentication & Security specification:

- **5.1**: Users can specify scope when creating API keys: read-only, full access, or custom endpoints
- **5.2**: Read-only scope rejects write operations (POST, PUT, DELETE)
- **5.3**: Custom scope validates requests against specified endpoints
- **5.4**: Unauthorized operations return HTTP 403 Forbidden
- **5.5**: All rejected operations are logged to the Audit Logger

## Scope Types

### 1. Full Access (`full_access`)

Allows all HTTP methods (GET, POST, PUT, DELETE, etc.) on all endpoints.

**Use Case**: Administrative tools, full-featured integrations, internal services

**Example**:
```python
# Creating a full access key
api_key_result = await api_key_manager.create_api_key(
    user_id=user_id,
    org_id=org_id,
    name="Admin Integration",
    scope="full_access"
)
```

### 2. Read-Only (`read_only`)

Allows only GET requests. All write operations (POST, PUT, DELETE, PATCH) are rejected with HTTP 403.

**Use Case**: Reporting tools, analytics dashboards, read-only integrations

**Example**:
```python
# Creating a read-only key
api_key_result = await api_key_manager.create_api_key(
    user_id=user_id,
    org_id=org_id,
    name="Analytics Dashboard",
    scope="read_only"
)
```

**Behavior**:
- ✅ GET /api/analysis/data → Allowed
- ❌ POST /api/analysis/data → HTTP 403 Forbidden
- ❌ PUT /api/analysis/data → HTTP 403 Forbidden
- ❌ DELETE /api/analysis/data → HTTP 403 Forbidden

### 3. Custom (`custom`)

Allows access only to specified endpoints. Requires `custom_endpoints` parameter.

**Use Case**: Limited integrations, third-party services with restricted access, principle of least privilege

**Example**:
```python
# Creating a custom scope key
api_key_result = await api_key_manager.create_api_key(
    user_id=user_id,
    org_id=org_id,
    name="Report Generator",
    scope="custom",
    custom_endpoints=["/api/reports", "/api/analysis"]
)
```

**Behavior**:
- ✅ GET /api/reports/list → Allowed (matches /api/reports)
- ✅ POST /api/analysis/data → Allowed (matches /api/analysis)
- ❌ GET /api/admin/users → HTTP 403 Forbidden (not in allowed list)

## Implementation Details

### Core Method: `check_scope_permission`

Located in `services/api_key_manager.py`:

```python
async def check_scope_permission(
    self, 
    key_context: APIKeyContext, 
    endpoint: str, 
    method: str,
    ip_address: Optional[str] = None,
    audit_logger = None
) -> bool
```

**Parameters**:
- `key_context`: APIKeyContext object from `validate_api_key()`
- `endpoint`: API endpoint path (e.g., `/api/analysis/analyze`)
- `method`: HTTP method (GET, POST, PUT, DELETE)
- `ip_address`: Optional IP address for audit logging
- `audit_logger`: Optional AuditLogger instance for logging rejected operations

**Returns**:
- `True` if the API key has permission for the endpoint/method
- `False` if the API key does not have permission

**Side Effects**:
- When permission is denied, automatically logs the rejection to the audit logger with:
  - Event type: `api_key_scope_rejected`
  - Event category: `authorization`
  - Result: `blocked`
  - Severity: `warning`
  - Metadata: key_id, scope, endpoint, method, reason

### Middleware Integration

The `api_key_auth_middleware.py` module provides utilities for enforcing scope permissions:

#### `validate_api_key_and_scope()`

High-level function that:
1. Validates the API key
2. Checks scope permissions
3. Logs rejected operations
4. Raises HTTP 403 if scope is insufficient
5. Updates last_used_at timestamp

**Usage in Endpoints**:
```python
from middleware.api_key_auth import validate_api_key_and_scope

@router.post("/api/analysis/data")
async def create_analysis(
    request: Request,
    db: Session = Depends(get_db)
):
    # Extract API key from Authorization header
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer mkc_"):
        api_key = auth_header.replace("Bearer ", "")
        
        # Validate and check scope (raises HTTP 403 if insufficient)
        key_context = await validate_api_key_and_scope(request, api_key, db)
        
        # Use key_context.org_id, key_context.user_id for the request
        ...
```

## HTTP Response Codes

### 401 Unauthorized

Returned when the API key is invalid, expired, or malformed.

**Example Response**:
```json
{
  "detail": "Invalid or expired API key"
}
```

### 403 Forbidden

Returned when the API key is valid but the scope does not permit the requested operation.

**Example Responses**:

**Read-Only Scope**:
```json
{
  "detail": "API key scope 'read_only' does not permit POST requests to /api/analysis/data"
}
```

**Custom Scope**:
```json
{
  "detail": "API key scope 'custom' does not permit GET requests to /api/admin/users"
}
```

## Audit Logging

All scope permission rejections are automatically logged to the audit log with the following structure:

```json
{
  "org_id": "550e8400-e29b-41d4-a716-446655440000",
  "user_id": "660e8400-e29b-41d4-a716-446655440001",
  "event_type": "api_key_scope_rejected",
  "event_category": "authorization",
  "ip_address": "192.168.1.1",
  "metadata": {
    "key_id": "770e8400-e29b-41d4-a716-446655440002",
    "scope": "read_only",
    "endpoint": "/api/analysis/data",
    "method": "POST",
    "reason": "read_only scope does not allow POST requests"
  },
  "result": "blocked",
  "severity": "warning",
  "created_at": "2024-01-15T10:30:00Z"
}
```

This allows security administrators to:
- Track unauthorized access attempts
- Identify misconfigured API keys
- Detect potential security threats
- Audit compliance with access policies

## Testing

### Unit Tests

See `tests/test_api_key_manager.py` for comprehensive unit tests including:
- Full access scope allows all methods
- Read-only scope blocks write methods
- Custom scope validates against endpoint list
- Audit logging for rejected operations

### Integration Tests

See `tests/test_api_key_auth_middleware.py` for integration tests including:
- HTTP 403 returned for insufficient scope
- HTTP 401 returned for invalid keys
- Audit logger called for rejections
- Last_used_at timestamp updated on success

**Run Tests**:
```bash
# Run all API key tests
pytest tests/test_api_key_manager.py -v
pytest tests/test_api_key_auth_middleware.py -v

# Run with coverage
pytest tests/test_api_key_*.py --cov=services.api_key_manager --cov=middleware.api_key_auth
```

## Security Considerations

1. **Principle of Least Privilege**: Always create API keys with the minimum necessary scope
2. **Regular Audits**: Review audit logs regularly for rejected operations
3. **Key Rotation**: Rotate API keys periodically, especially those with full access
4. **Monitoring**: Set up alerts for high volumes of HTTP 403 responses
5. **Custom Scopes**: Use custom scopes with specific endpoints for third-party integrations

## Best Practices

### Creating API Keys

```python
# ✅ GOOD: Limited scope for specific use case
api_key = await api_key_manager.create_api_key(
    user_id=user_id,
    org_id=org_id,
    name="Report Generator",
    scope="custom",
    custom_endpoints=["/api/reports"],
    expires_at=datetime.now(timezone.utc) + timedelta(days=30)
)

# ❌ AVOID: Full access without expiry
api_key = await api_key_manager.create_api_key(
    user_id=user_id,
    org_id=org_id,
    name="General Integration",
    scope="full_access"  # Too permissive
    # No expiry date set
)
```

### Handling Scope Errors

```python
from fastapi import HTTPException, status
from middleware.api_key_auth import validate_api_key_and_scope

@router.post("/api/data")
async def create_data(request: Request, db: Session = Depends(get_db)):
    try:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer mkc_"):
            api_key = auth_header.replace("Bearer ", "")
            key_context = await validate_api_key_and_scope(request, api_key, db)
            # Continue with operation...
    except HTTPException as e:
        if e.status_code == 403:
            # Handle scope error - log additional context if needed
            logger.warning(f"Scope error for key: {e.detail}")
        raise  # Re-raise to return proper error response
```

## Migration Guide

If you have existing code that validates API keys without scope checking, update it as follows:

### Before:
```python
key_context = await api_key_manager.validate_api_key(api_key)
if not key_context:
    raise HTTPException(status_code=401, detail="Invalid API key")
# Continue with operation...
```

### After:
```python
from middleware.api_key_auth import validate_api_key_and_scope

# This now includes scope checking and audit logging
key_context = await validate_api_key_and_scope(request, api_key, db)
# Continue with operation...
```

## Related Documentation

- [API Key Management](./API.md#api-key-management)
- [Audit Logging](./AUDIT_LOGGING.md)
- [Security Architecture](./ARCHITECTURE.md#security)
- [Advanced Authentication & Security Requirements](../../.kiro/specs/advanced-authentication-security/requirements.md)

## Support

For questions or issues related to API key scoping:
1. Check the audit logs for detailed rejection reasons
2. Review the API key's scope configuration
3. Consult the test files for usage examples
4. Refer to the requirements specification for detailed scope behavior
