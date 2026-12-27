"""
Authentication middleware.

Validates the bearer credential on every non-public request and puts the caller's
context on ``request.state``:

- ``user_id``          (str UUID)
- ``organization_id``  (str UUID, or None if the user has no organization yet)
- ``user_role``        (owner/admin/analyst/viewer, None for API keys and demo)
- ``is_demo``, ``is_api_key_auth``
- ``user_email``       (from the Supabase token; None for API keys and demo)

Two credential types are accepted in ``Authorization: Bearer ...``:

- Supabase access tokens (HS256 with SUPABASE_JWT_SECRET, or RS256/ES256 via the
  project's JWKS endpoint).
- MKChain API keys (``mkc_...``), which are scope-checked per endpoint.

The organization comes from the ``X-Organization-ID`` header (or an
``organization_id`` claim), and the user must be a member of it. Without either,
the user's earliest membership is used.

Also enforces organization-level mandatory 2FA policies.

Demo mode (DEMO_MODE=true): requests without a bearer token run as a shared demo
user/organization.
"""

import logging
import os
import uuid
from typing import Optional

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from core.security import AuthError, decode_supabase_jwt, extract_bearer_token
from database import SessionLocal
from middleware.api_key_auth import validate_api_key_and_scope
from models_organization import OrganizationMember
from services.security_policy_service import SecurityPolicyService

logger = logging.getLogger(__name__)

# Fixed identities used for unauthenticated requests in demo mode.
DEMO_USER_ID = "00000000-0000-4000-8000-000000000001"
DEMO_ORG_ID = "00000000-0000-4000-8000-000000000002"

# Paths that never require authentication, matched exactly.
PUBLIC_EXACT_PATHS = {
    "/",
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
    "/openapi.json",
}

# Paths that never require authentication, matched by prefix.
PUBLIC_PATH_PREFIXES = (
    "/api/darkweb/stats",
    "/api/darkweb/search",
    "/api/darkweb/entities",
    "/api/billing/webhooks/",           # Stripe: authenticated by signature
    "/api/auth/password/",              # password strength / breach checks at signup
    "/api/auth/audit/login-attempt",    # recorded before the user has a session
)

# Organization header is ignored here: these routes take the org from the URL
# and check membership themselves, and the frontend needs them to recover from
# a stale organization selection.
ORG_HEADER_EXEMPT_PREFIX = "/api/organizations"

# Endpoints that should skip 2FA enforcement (needed for the setup flow)
SKIP_2FA_ENFORCEMENT_PATHS = (
    "/api/auth/2fa/setup",
    "/api/auth/2fa/enable",
    "/api/auth/2fa/verify",
    "/api/auth/2fa/status",
    "/api/auth/audit/logout",
)


def _demo_mode() -> bool:
    return os.getenv("DEMO_MODE", "false").lower() == "true"


def is_public_path(request: Request) -> bool:
    path = request.url.path
    if path in PUBLIC_EXACT_PATHS or path.startswith(PUBLIC_PATH_PREFIXES):
        return True
    # Viewing an invitation is public; accepting one requires a login.
    return request.method == "GET" and path.startswith("/api/organizations/invites/")


def _error(status_code: int, error: str, message: str) -> JSONResponse:
    # "detail" keeps the shape of FastAPI's own errors, which the frontend reads.
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "message": message, "detail": message},
        headers={"WWW-Authenticate": "Bearer"} if status_code == 401 else None,
    )


def _reset_state(request: Request) -> None:
    request.state.user_id = None
    request.state.organization_id = None
    request.state.user_role = None
    request.state.is_demo = False
    request.state.is_api_key_auth = False
    request.state.user_email = None


def _resolve_membership(
    db, request: Request, user_id: uuid.UUID, claimed_org: Optional[str]
) -> tuple[Optional[OrganizationMember], Optional[JSONResponse]]:
    """Pick the organization for this request and verify the user belongs to it."""
    requested = None
    if not request.url.path.startswith(ORG_HEADER_EXEMPT_PREFIX):
        requested = request.headers.get("X-Organization-ID") or claimed_org

    if requested:
        try:
            org_id = uuid.UUID(str(requested))
        except ValueError:
            return None, _error(400, "invalid_organization", "Invalid X-Organization-ID header")
        member = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.user_id == user_id,
                OrganizationMember.organization_id == org_id,
            )
            .first()
        )
        if not member:
            return None, _error(403, "organization_access_denied", "You are not a member of this organization")
        return member, None

    member = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.user_id == user_id)
        .order_by(OrganizationMember.joined_at.asc(), OrganizationMember.invited_at.asc())
        .first()
    )
    return member, None


def _authenticate_jwt(request: Request, token: str) -> Optional[JSONResponse]:
    """Validate a Supabase access token and load the membership. Runs in a thread."""
    try:
        payload = decode_supabase_jwt(token)
    except AuthError as exc:
        return _error(401, "invalid_token", str(exc))

    user_id = uuid.UUID(str(payload["sub"]))
    db = SessionLocal()
    try:
        member, failure = _resolve_membership(db, request, user_id, payload.get("organization_id"))
    finally:
        db.close()
    if failure:
        return failure

    request.state.user_id = str(user_id)
    # Supabase puts the account's email in the token; 2FA recovery mails it.
    request.state.user_email = payload.get("email") or None
    if member:
        request.state.organization_id = str(member.organization_id)
        request.state.user_role = member.role
    return None


async def _authenticate_api_key(request: Request, api_key: str) -> Optional[JSONResponse]:
    db = SessionLocal()
    try:
        key_context = await validate_api_key_and_scope(request, api_key, db)
    except HTTPException as exc:
        error = "invalid_api_key" if exc.status_code == 401 else "insufficient_scope"
        return _error(exc.status_code, error, str(exc.detail))
    finally:
        db.close()

    request.state.api_key_context = key_context
    request.state.user_id = str(key_context.user_id)
    request.state.organization_id = str(key_context.org_id)
    request.state.is_api_key_auth = True
    return None


async def _check_2fa_enforcement(request: Request) -> Optional[JSONResponse]:
    org_id = request.state.organization_id
    if not org_id or request.url.path.startswith(SKIP_2FA_ENFORCEMENT_PATHS):
        return None

    db = SessionLocal()
    try:
        should_enforce, reason = await SecurityPolicyService(db).check_2fa_enforcement(
            user_id=uuid.UUID(request.state.user_id),
            org_id=uuid.UUID(org_id),
        )
    finally:
        db.close()

    if not should_enforce:
        return None
    return JSONResponse(
        status_code=403,
        content={
            "error": "2fa_required",
            "message": reason or "Two-factor authentication is required for your organization.",
            "action": "setup_2fa",
            "setup_url": "/api/auth/2fa/setup",
        },
    )


async def auth_middleware(request: Request, call_next):
    """
    Authenticate the request and attach user/organization context.

    Returns 401 for a missing or invalid credential, 403 when the requested
    organization is not one of the user's or mandatory 2FA is not set up,
    and 400 for a malformed X-Organization-ID header.
    """
    _reset_state(request)

    if request.method == "OPTIONS" or is_public_path(request):
        return await call_next(request)

    token = extract_bearer_token(request.headers.get("Authorization"))

    if not token:
        if _demo_mode():
            request.state.user_id = DEMO_USER_ID
            request.state.organization_id = DEMO_ORG_ID
            request.state.is_demo = True
            return await call_next(request)
        return _error(401, "not_authenticated", "Missing or invalid authorization header")

    if token.startswith("mkc_"):
        failure = await _authenticate_api_key(request, token)
    else:
        failure = await run_in_threadpool(_authenticate_jwt, request, token)
        if not failure:
            failure = await _check_2fa_enforcement(request)

    if failure:
        return failure
    return await call_next(request)
