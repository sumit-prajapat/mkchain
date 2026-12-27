# 2FA email recovery

For a user who has lost both their authenticator app and their backup codes.
Implements requirements 21.1-21.6 of the authentication and security spec.

## How it works

Recovery needs two things: the account password and access to the account's
inbox.

1. The user signs in with their password as usual. Supabase checks the
   password and issues a session token.
2. The app calls `POST /api/auth/2fa/recovery/request`. The backend emails a
   6-digit code to the address in the user's Supabase token.
3. The user enters the code, and the app calls
   `POST /api/auth/2fa/recovery/verify`. 2FA is turned off and the backup
   codes are deleted.
4. The user gets an email saying 2FA was turned off, and sets it up again from
   Security settings.

Passwords are never changed here. A user who has also forgotten their password
resets it through Supabase first.

Someone who still has their authenticator or a backup code does not need
recovery. `POST /api/auth/2fa/disable` takes either code.

## Endpoints

All three need a Supabase session (`Authorization: Bearer <access token>`).
API keys are refused with 403 on the recovery endpoints.

### `POST /api/auth/2fa/recovery/request`

No body. The code always goes to the email in the session token. An email in
the request body is ignored.

```json
{ "success": true, "message": "A recovery code has been sent to the email address on your account.", "expires_in_minutes": 10 }
```

| Status | When |
|---|---|
| 400 | 2FA is not enabled, or the account has no email |
| 401 | Not signed in |
| 403 | Called with an API key |
| 429 | A code was sent less than a minute ago. `Retry-After` gives the seconds to wait |
| 503 | The email could not be sent. No code is left active |

### `POST /api/auth/2fa/recovery/verify`

```json
{ "recovery_code": "482913" }
```

Returns `{ "success": true, "message": "..." }` and turns 2FA off.

| Status | When |
|---|---|
| 400 | The code is wrong, expired, already used, or burned after 5 wrong tries |
| 401 | Not signed in |
| 403 | Called with an API key |
| 422 | The code is not 6 digits |

### `POST /api/auth/2fa/disable`

```json
{ "code": "123456" }
```

`code` is a current 6-digit authenticator code or an unused 8-character backup
code. A password is no longer accepted: on its own it would let anyone holding
a session token turn 2FA off.

## Limits

| Rule | Value | Where |
|---|---|---|
| Code lifetime | 10 minutes | `RECOVERY_CODE_TTL_MINUTES` in `services/totp_service.py` |
| Wrong guesses before the code is burned | 5 | `MAX_RECOVERY_CODE_ATTEMPTS` |
| Time between recovery emails | 60 seconds | `RECOVERY_RESEND_COOLDOWN_SECONDS` |

Codes are stored as bcrypt hashes in `totp_recovery_codes`. A new request
replaces any unused code, and turning 2FA off deletes pending codes. Wrong
guesses are counted in `totp_recovery_codes.failed_attempts` (migration 0002).

## Audit events

| Event | Severity |
|---|---|
| `2fa_recovery_requested` | warning |
| `2fa_recovery_failed` | warning |
| `2fa_recovery_completed` | critical |
| `2fa_verify_failure` (wrong code on `/disable`) | warning |
| `2fa_disabled` | warning |

## Email

Email goes through [Resend](https://resend.com). Set these in `backend/.env`:

```
RESEND_API_KEY=re_...
FROM_EMAIL=security@your-verified-domain.com
FROM_NAME=MKChain Security      # optional
```

`FROM_EMAIL` must be on a domain verified in Resend.

Without `RESEND_API_KEY`, nothing is sent: the backend logs a warning and
`/recovery/request` returns 503. Logs never include the code or the message
body, and recipient addresses are masked (`a***@example.com`).

## Middleware

`middleware/auth.py` stores the email from the Supabase token on
`request.state.user_email`. The recovery paths are not public; they go through
normal authentication. 2FA enforcement does not block them, because enforcement
only checks that 2FA is set up, and a user doing recovery has it set up.

## Tests

`tests/test_2fa_email_recovery.py` covers the code lifetime, single use, the
attempt limit, the cooldown, the Resend sender (with a fake HTTP transport),
and the recovery and disable routes on SQLite.

```
DATABASE_URL=sqlite:///./test.db python -m pytest tests/test_2fa_email_recovery.py -q
```

## Not done yet

- The frontend has no screens for 2FA setup, disable or recovery.
- There is no per-session 2FA challenge at sign-in. Enforcement only checks
  that an organization's members have set 2FA up.
- Expired codes are deleted by `TOTPService.cleanup_expired_recovery_codes()`,
  which is not scheduled anywhere yet. Expired codes are rejected either way.
