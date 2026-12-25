# Session Manager Service

## Overview

The `SessionManager` service handles user session lifecycle management, device tracking, and concurrent session limits for the MKChain platform. It provides comprehensive session monitoring with device fingerprinting and enforces tier-based concurrent session limits.

## Features

- **Session Creation**: Creates sessions with automatic device fingerprinting
- **Device Tracking**: Parses user agent to extract device type, browser, and OS information
- **Session Validation**: Validates sessions with expiry and revocation checks
- **Activity Tracking**: Updates last activity timestamp on authenticated requests
- **Session Revocation**: Supports individual and bulk session revocation
- **Concurrent Limits**: Enforces tier-based concurrent session limits (Free: 2, Pro: 5, Enterprise: 10)
- **Automatic Cleanup**: Background job to clean up expired sessions

## Database Model

### Session Table

```python
sessions:
  - id: UUID (primary key)
  - user_id: UUID (indexed)
  - org_id: UUID (foreign key to organizations)
  - ip_address: String(45) - IPv4 or IPv6
  - user_agent: Text
  - device_type: String(50) - mobile, desktop, tablet, unknown
  - browser: String(100) - e.g., "Chrome 120", "Firefox 121"
  - os: String(100) - e.g., "Windows 11", "macOS 14", "iOS 15.0"
  - country: String(100) - Optional location
  - city: String(100) - Optional location
  - is_active: Boolean (indexed)
  - created_at: DateTime (UTC)
  - last_activity_at: DateTime (UTC, indexed)
  - expires_at: DateTime (UTC, indexed)
  - revoked_at: DateTime (UTC)
```

### Indexes

- `idx_sessions_user_id`: User-based queries
- `idx_sessions_ip_address`: IP-based security monitoring
- `idx_sessions_is_active`: Active session queries
- `idx_sessions_last_activity_at`: Activity-based sorting
- `idx_sessions_expires_at`: Expiry checks
- `idx_sessions_user_active`: Composite index for user + active status
- `idx_sessions_user_active_last_activity`: Composite index for common query pattern
- `idx_sessions_org_id`: Multi-tenancy queries

## Usage

### Initialize the Service

```python
from services.session_manager import SessionManager
from database import get_db

db = next(get_db())
session_manager = SessionManager(db, redis_client=None)  # Redis optional
```

### Create a Session

```python
session = await session_manager.create_session(
    user_id=user_uuid,
    org_id=org_uuid,
    ip_address="192.168.1.1",
    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)...",
    expiry_days=7  # Optional, defaults to 7
)
```

**Returns**: `Session` object with device information automatically parsed

### Validate a Session

```python
context = await session_manager.validate_session(session_id)

if context:
    # Session is valid
    user_id = context["user_id"]
    org_id = context["org_id"]
    device_type = context["device_type"]
else:
    # Session is invalid, expired, or revoked
    pass
```

**Returns**: Dictionary with session context or `None` if invalid

### Get Active Sessions

```python
sessions = await session_manager.get_active_sessions(user_id)

for session in sessions:
    print(f"Device: {session.device_type}")
    print(f"Browser: {session.browser}")
    print(f"OS: {session.os}")
    print(f"IP: {session.ip_address}")
    print(f"Last Active: {session.last_activity_at}")
```

### Update Last Activity

```python
await session_manager.update_last_activity(session_id)
```

Call this on every authenticated request to track session activity.

### Revoke a Session

```python
# Revoke specific session
success = await session_manager.revoke_session(session_id, user_id)

# Revoke all sessions except current
count = await session_manager.revoke_all_sessions(
    user_id=user_id,
    except_session_id=current_session_id  # Optional
)
```

### Enforce Concurrent Limits

```python
# Automatically called after session creation
# Can also be called manually
await session_manager.enforce_concurrent_limit(user_id, org_id)
```

Enforces tier-based limits:
- **Free tier**: 2 concurrent sessions
- **Pro tier**: 5 concurrent sessions
- **Enterprise tier**: 10 concurrent sessions

When limit is exceeded, oldest inactive sessions are automatically terminated.

### Background Cleanup

```python
# Run as background job (e.g., hourly)
count = await session_manager.cleanup_expired_sessions()
print(f"Cleaned up {count} expired sessions")
```

## Device Fingerprinting

The service automatically parses user agent strings to extract:

### Device Type
- `desktop`: Desktop/laptop computers
- `mobile`: Smartphones
- `tablet`: Tablets (iPad, Android tablets)
- `unknown`: Could not determine

### Browser Information
- Chrome (with version)
- Firefox (with version)
- Safari (with version)
- Edge (with version)
- Unknown (for unrecognized browsers)

### Operating System
- Windows (10/11, or generic)
- macOS (with version)
- iOS (with version)
- Android (with version)
- Linux
- Unknown (for unrecognized OS)

### Example Parsed Data

```python
# Input: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# Output:
{
    "device_type": "desktop",
    "browser": "Chrome 120",
    "os": "Windows 10/11"
}
```

## Location Tracking

The service includes placeholder methods for IP-based geolocation:

```python
def _get_location_from_ip(self, ip_address: str) -> Dict[str, Optional[str]]:
    # TODO: Integrate with GeoIP service
    return {"country": None, "city": None}
```

To enable location tracking, integrate a GeoIP service like:
- MaxMind GeoIP2
- ipapi.co
- ip-api.com

## Redis Caching (Future Enhancement)

The service is designed to support Redis caching for performance:

```python
session_manager = SessionManager(db, redis_client=redis_client)
```

When Redis is available:
- Session validation results are cached with TTL
- Cache is invalidated on activity updates and revocations
- Reduces database queries for high-frequency validation

## Integration with Authentication Flow

### Login Flow

```python
# After successful authentication
session = await session_manager.create_session(
    user_id=user.id,
    org_id=user.org_id,
    ip_address=request.client.host,
    user_agent=request.headers.get("user-agent")
)

# Return session_id to client (store in JWT or cookie)
return {"session_id": str(session.id)}
```

### Request Validation

```python
# Middleware: On every authenticated request
context = await session_manager.validate_session(session_id)

if not context:
    raise HTTPException(status_code=401, detail="Invalid or expired session")

# Update activity timestamp
await session_manager.update_last_activity(session_id)

# Continue with request processing
request.state.user_id = context["user_id"]
request.state.org_id = context["org_id"]
```

### Password Change

```python
# Revoke all sessions except current when password changes
await session_manager.revoke_all_sessions(
    user_id=user.id,
    except_session_id=current_session_id
)
```

### Logout

```python
# Single logout
await session_manager.revoke_session(session_id, user_id)

# Logout everywhere
await session_manager.revoke_all_sessions(user_id)
```

## Performance Considerations

### Database Queries

- Most common queries use composite indexes for optimal performance
- `validate_session()` is optimized with caching support
- `get_active_sessions()` uses indexed queries with ORDER BY

### Session Cleanup

- Run cleanup job hourly or daily based on traffic
- Cleanup only updates `is_active` flag, doesn't delete records
- Maintains audit trail of all sessions

### Concurrent Limit Enforcement

- Only runs after new session creation
- Sorts by `last_activity_at` to terminate oldest inactive sessions
- Terminates sessions in single transaction

## Security Considerations

### Session Validation

- Checks `is_active`, `revoked_at`, and `expires_at`
- Automatically invalidates expired sessions on validation
- Returns `None` for any invalid state

### Session Binding (Future Enhancement)

Consider adding session binding validation:
- IP address validation (with tolerance for mobile networks)
- User agent validation (with tolerance for browser updates)

### Audit Logging

Recommended to log:
- Session creation events
- Session revocation events
- Auto-termination due to concurrent limits
- Suspicious activity (IP changes, multiple failed validations)

## Testing

Basic tests are provided in `tests/test_session_manager_basic.py`:

```bash
pytest tests/test_session_manager_basic.py -v
```

Tests cover:
- User agent parsing (Chrome, Firefox, mobile, tablet)
- Device type detection
- Browser version extraction
- OS detection
- Session limits configuration

## Migration

Run the migration to create the sessions table:

```bash
# Using Alembic (if configured)
alembic upgrade head

# Or run migration script directly
python database/alembic/007_add_sessions_table.py
```

## Dependencies

- `user-agents==2.2.0`: User agent parsing library
- `sqlalchemy>=2.0`: Database ORM
- `redis>=5.0` (optional): Caching support

Install dependencies:

```bash
pip install user-agents==2.2.0
```

## API Response Format

### Session List Response

```json
{
  "sessions": [
    {
      "id": "uuid",
      "device_type": "desktop",
      "browser": "Chrome 120",
      "os": "Windows 11",
      "ip_address": "192.168.1.1",
      "location": "San Francisco, US",
      "created_at": "2024-01-01T00:00:00Z",
      "last_activity_at": "2024-01-15T14:30:00Z",
      "is_current": true
    }
  ]
}
```

## Troubleshooting

### Sessions Not Being Created

- Check database connection
- Verify organizations table exists (foreign key dependency)
- Check user-agents library is installed

### Device Information Shows "Unknown"

- User agent string may be non-standard
- Fallback parser handles most cases
- Consider updating parsing logic for new browsers

### Concurrent Limits Not Enforced

- Verify organization tier is set correctly
- Check `enforce_concurrent_limit()` is called after session creation
- Review session limit configuration in `__init__()`

## Future Enhancements

1. **Redis Caching**: Full Redis integration for session validation caching
2. **GeoIP Integration**: Real location tracking from IP addresses
3. **Session Binding**: Validate IP/user agent to prevent session hijacking
4. **Anomaly Detection**: Detect suspicious session patterns
5. **Session Analytics**: Track session duration, active hours, etc.
6. **Remember Device**: 30-day device tracking for 2FA bypass
