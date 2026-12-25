"""
Unit tests for 2FA enforcement in the auth middleware

Tests the middleware logic that enforces mandatory 2FA policies
with grace period support. Token validation and membership lookup are
stubbed; they are covered end to end in test_auth_flow_e2e.py.
"""
import uuid
from contextlib import contextmanager
from unittest.mock import Mock, patch

import pytest
from starlette.requests import Request

from middleware.auth import SKIP_2FA_ENFORCEMENT_PATHS, auth_middleware


def make_request(path, token="test-token", method="GET"):
    headers = [(b"authorization", f"Bearer {token}".encode())] if token else []
    return Request({
        "type": "http",
        "method": method,
        "path": path,
        "headers": headers,
        "query_string": b"",
        "scheme": "http",
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 12345),
    })


async def call_next(request):
    return Mock(status_code=200)


@contextmanager
def authenticated_as_member(check_result, org_id=None):
    """Stub a valid token for a member of an org whose policy returns check_result."""
    user_id = uuid.uuid4()
    member = Mock(organization_id=org_id or uuid.uuid4(), role="analyst")
    policy_service = Mock()

    async def check_2fa_enforcement(user_id, org_id):
        return check_result

    policy_service.check_2fa_enforcement = Mock(side_effect=check_2fa_enforcement)

    with patch("middleware.auth.decode_supabase_jwt", return_value={"sub": str(user_id)}), \
         patch("middleware.auth._resolve_membership", return_value=(member if org_id is not False else None, None)), \
         patch("middleware.auth.SessionLocal", return_value=Mock()), \
         patch("middleware.auth.SecurityPolicyService", return_value=policy_service):
        yield policy_service


class TestTwoFactorEnforcementMiddleware:
    """Test cases for 2FA enforcement in auth middleware"""

    @pytest.mark.asyncio
    async def test_public_paths_skip_2fa_enforcement(self):
        """Public paths skip all authentication including 2FA checks"""
        response = await auth_middleware(make_request("/docs", token=None), call_next)
        assert response.status_code == 200

    @pytest.mark.asyncio
    @pytest.mark.parametrize("path", SKIP_2FA_ENFORCEMENT_PATHS)
    async def test_2fa_setup_endpoints_skip_enforcement(self, path):
        """2FA setup endpoints skip enforcement so the user can set it up"""
        with authenticated_as_member((True, "2FA required")) as policy:
            response = await auth_middleware(make_request(path), call_next)

        assert response.status_code == 200
        policy.check_2fa_enforcement.assert_not_called()

    @pytest.mark.asyncio
    async def test_enforce_2fa_when_policy_requires_and_user_has_no_2fa(self):
        """Middleware returns 403 when the org requires 2FA and the user lacks it"""
        with authenticated_as_member((True, "Your organization requires 2FA")):
            response = await auth_middleware(make_request("/api/analyses"), call_next)

        assert response.status_code == 403
        assert b'"2fa_required"' in response.body
        assert b"Your organization requires 2FA" in response.body

    @pytest.mark.asyncio
    async def test_allow_access_when_user_has_2fa_enabled(self):
        """Middleware allows access when the user has 2FA enabled"""
        with authenticated_as_member((False, None)) as policy:
            response = await auth_middleware(make_request("/api/analyses"), call_next)

        assert response.status_code == 200
        policy.check_2fa_enforcement.assert_called_once()

    @pytest.mark.asyncio
    async def test_grace_period_allows_access(self):
        """Users within the grace period can still access without 2FA"""
        with authenticated_as_member((False, "2FA will be required in 5 days")):
            response = await auth_middleware(make_request("/api/analyses"), call_next)

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_users_without_an_org_are_not_checked(self):
        """No organization means no organization policy to enforce"""
        with authenticated_as_member((True, "2FA required"), org_id=False) as policy:
            response = await auth_middleware(make_request("/api/organizations"), call_next)

        assert response.status_code == 200
        policy.check_2fa_enforcement.assert_not_called()
