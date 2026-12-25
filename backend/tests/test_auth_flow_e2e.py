"""
End-to-end tests for authentication, organization resolution and middleware order.

These drive the real FastAPI app (main.app) through its full middleware stack
with Supabase-shaped JWTs, against a throwaway SQLite database. No network calls.
"""
import asyncio
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from e2e_support import *  # noqa: F401,F403  (environment, app, fixtures, helpers)


# --- public paths ----------------------------------------------------------------

def test_health_is_public(client):
    assert client.get("/").status_code == 200


def test_root_path_does_not_make_every_route_public(client):
    resp = client.get("/api/analyses")
    assert resp.status_code == 401
    assert resp.json()["error"] == "not_authenticated"


def test_invite_lookup_is_public(client):
    assert client.get("/api/organizations/invites/does-not-exist").status_code == 404


def test_invite_link_flow(client):
    owner = uuid.uuid4()
    org_id = create_org(client, owner, name="Invite Test Org")
    resp = client.post(f"/api/organizations/{org_id}/members/invite", headers=bearer(make_token(owner)),
                       json={"email": "new.analyst@example.com", "role": "analyst"})
    assert resp.status_code == 201, resp.text
    token = resp.json()["token"]

    # Anyone with the link sees who is inviting them, but not the token or inviter id.
    public = client.get(f"/api/organizations/invites/{token}")
    assert public.status_code == 200, public.text
    body = public.json()
    assert body["organization"]["name"] == "Invite Test Org"
    assert body["role"] == "analyst"
    assert "token" not in body and "invited_by" not in body

    invitee = uuid.uuid4()
    accepted = client.post(f"/api/organizations/invites/{token}/accept", headers=bearer(make_token(invitee)))
    assert accepted.status_code == 200, accepted.text

    # The new member can now use the organization.
    assert client.get("/api/analyses", headers=bearer(make_token(invitee), org_id)).status_code == 200
    assert client.get(f"/api/organizations/invites/{token}").json()["accepted_at"] is not None


def test_osint_stats_are_public(client):
    assert client.get("/api/darkweb/stats").status_code == 200


# --- token validation -------------------------------------------------------------

@pytest.mark.parametrize("token", [
    "not-a-jwt",
    make_token(secret="wrong-secret-" + "y" * 32),
    make_token(exp_in=-60),
    make_token(aud="anon"),
])
def test_bad_tokens_are_rejected_with_401(client, token):
    resp = client.get("/api/analyses", headers=bearer(token))
    assert resp.status_code == 401
    assert resp.json()["error"] == "invalid_token"


def test_token_with_non_uuid_subject_is_rejected(client):
    resp = client.get("/api/analyses", headers=bearer(make_token("not-a-uuid")))
    assert resp.status_code == 401


# --- organization resolution ------------------------------------------------------

def test_user_without_org_can_list_orgs_but_gets_403_on_org_data(client):
    headers = bearer(make_token())
    assert client.get("/api/organizations", headers=headers).json() == []
    # 403, not 401: the frontend signs the user out on any 401.
    assert client.get("/api/analyses", headers=headers).status_code == 403


def test_org_is_resolved_from_membership_and_data_is_isolated(client):
    user_a, user_b = uuid.uuid4(), uuid.uuid4()
    org_a = create_org(client, user_a, "Org A")
    org_b = create_org(client, user_b, "Org B")
    own_id = seed_analysis(org_a, "0x" + "a" * 40)
    other_id = seed_analysis(org_b, "0x" + "b" * 40)

    headers = bearer(make_token(user_a))  # Supabase tokens carry no org claim
    listed = client.get("/api/analyses", headers=headers)
    assert listed.status_code == 200, listed.text
    assert [a["id"] for a in listed.json()] == [own_id]

    assert client.get(f"/api/analyses/{own_id}", headers=headers).status_code == 200
    assert client.get(f"/api/analyses/{other_id}", headers=headers).status_code == 404
    assert client.delete(f"/api/analyses/{other_id}", headers=headers).status_code == 404


def test_org_header_must_be_a_membership(client):
    user_a, user_b = uuid.uuid4(), uuid.uuid4()
    org_a = create_org(client, user_a, "Org A")
    org_b = create_org(client, user_b, "Org B")
    token = make_token(user_a)

    assert client.get("/api/analyses", headers=bearer(token, org_a)).status_code == 200
    denied = client.get("/api/analyses", headers=bearer(token, org_b))
    assert denied.status_code == 403
    assert denied.json()["error"] == "organization_access_denied"
    assert client.get("/api/analyses", headers=bearer(token, "garbage")).status_code == 400


def test_org_claim_in_token_is_also_checked(client):
    user_a, user_b = uuid.uuid4(), uuid.uuid4()
    create_org(client, user_a, "Org A")
    org_b = create_org(client, user_b, "Org B")
    token = make_token(user_a, organization_id=org_b)
    assert client.get("/api/analyses", headers=bearer(token)).status_code == 403


def test_stale_org_header_does_not_block_org_listing(client):
    user = uuid.uuid4()
    create_org(client, user)
    resp = client.get("/api/organizations", headers=bearer(make_token(user), uuid.uuid4()))
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_header_selects_between_users_orgs(client):
    user = uuid.uuid4()
    first = create_org(client, user, "First")
    second = create_org(client, user, "Second")
    seed_analysis(second, "0x" + "c" * 40)
    token = make_token(user)
    assert client.get("/api/analyses", headers=bearer(token, first)).json() == []
    assert len(client.get("/api/analyses", headers=bearer(token, second)).json()) == 1


# --- roles and per-request DB sessions --------------------------------------------

def test_role_checks_use_the_resolved_org(client):
    owner, viewer = uuid.uuid4(), uuid.uuid4()
    org = create_org(client, owner)
    add_member(org, viewer, "viewer")

    # require_role used to read request.state.db / org_id, which nothing set.
    # Payment methods are restricted to owners and admins.
    owner_resp = client.get("/api/billing/payment-methods", headers=bearer(make_token(owner)))
    assert owner_resp.status_code == 200, owner_resp.text
    assert owner_resp.json() == []
    assert client.get("/api/billing/payment-methods", headers=bearer(make_token(viewer))).status_code == 403


def test_org_routes_get_a_db_session(client):
    user = uuid.uuid4()
    org = create_org(client, user)
    resp = client.get(f"/api/organizations/{org}/members", headers=bearer(make_token(user)))
    assert resp.status_code == 200, resp.text
    assert resp.json()[0]["role"] == "owner"


# --- API keys ---------------------------------------------------------------------

def test_api_key_authenticates_and_scope_is_enforced(client):
    from services.api_key_manager import APIKeyManager

    user = uuid.uuid4()
    org = create_org(client, user)
    seed_analysis(org, "0x" + "d" * 40)
    db = database.SessionLocal()
    try:
        created = asyncio.run(APIKeyManager(db).create_api_key(
            user_id=user, org_id=uuid.UUID(org), name="ci", scope="read_only",
        ))
    finally:
        db.close()

    headers = {"Authorization": f"Bearer {created.full_key}"}
    listed = client.get("/api/analyses", headers=headers)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()) == 1
    assert client.post("/api/alerts/watch", json={"address": "0x1"}, headers=headers).status_code == 403
    assert client.get("/api/analyses", headers={"Authorization": "Bearer mkc_bogus_key"}).status_code == 401


# --- demo mode --------------------------------------------------------------------

def test_demo_mode_gives_anonymous_requests_a_valid_org(client, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    resp = client.get("/api/analyses")
    assert resp.status_code == 200, resp.text
    # A bad token is still rejected in demo mode.
    assert client.get("/api/analyses", headers=bearer("bad")).status_code == 401


# --- CORS / middleware order ------------------------------------------------------

def test_cors_preflight_is_answered_before_auth(client):
    resp = client.options("/api/analyses", headers={
        "Origin": FRONTEND_ORIGIN,
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization,x-organization-id",
    })
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == FRONTEND_ORIGIN


def test_auth_errors_carry_cors_headers(client):
    resp = client.get("/api/analyses", headers={"Origin": FRONTEND_ORIGIN})
    assert resp.status_code == 401
    assert resp.headers.get("access-control-allow-origin") == FRONTEND_ORIGIN


def _app_with(middleware, org_id):
    """Minimal app: the given middleware behind a stub that plays the auth role."""
    calls = {"n": 0}
    app = FastAPI()

    @app.get("/api/boom")
    async def boom():
        calls["n"] += 1
        raise RuntimeError("route failure")

    app.middleware("http")(middleware)

    @app.middleware("http")
    async def fake_auth(request, call_next):
        request.state.organization_id = org_id
        return await call_next(request)

    return TestClient(app, raise_server_exceptions=False), calls


def test_usage_enforcer_never_runs_a_failing_route_twice(client):
    from middleware.usage_enforcer import usage_enforcer_middleware

    test_client, calls = _app_with(usage_enforcer_middleware, str(uuid.uuid4()))
    assert test_client.get("/api/boom").status_code == 500
    assert calls["n"] == 1


def test_rate_limiter_never_runs_a_failing_route_twice(monkeypatch):
    import middleware.rate_limit as rate_limit

    class Allowed:
        allowed, limit, remaining, reset_at, retry_after_seconds = True, 60, 59, 0, 0

    class StubLimiter:
        def __init__(self, *args):
            pass

        async def check_rate_limit(self, **kwargs):
            return Allowed()

        def get_endpoint_limits(self, path):
            return None

    async def fake_redis():
        return object()

    monkeypatch.setattr(rate_limit, "get_redis", fake_redis)
    monkeypatch.setattr(rate_limit, "RateLimiter", StubLimiter)
    test_client, calls = _app_with(rate_limit.rate_limit_middleware, str(uuid.uuid4()))
    assert test_client.get("/api/boom").status_code == 500
    assert calls["n"] == 1


def test_usage_enforcer_reads_the_org_set_by_auth():
    from middleware import usage_enforcer
    from middleware.usage_enforcer import usage_enforcer_middleware

    seen = []
    original = usage_enforcer.UsageEnforcerMiddleware.check_rate_limit

    async def spy(self, db, org_id, plan_tier):
        seen.append(org_id)
        return await original(self, db, org_id, plan_tier)

    org = str(uuid.uuid4())
    usage_enforcer.UsageEnforcerMiddleware.check_rate_limit = spy
    try:
        test_client, _ = _app_with(usage_enforcer_middleware, org)
        test_client.get("/api/boom")
    finally:
        usage_enforcer.UsageEnforcerMiddleware.check_rate_limit = original
    assert seen == [uuid.UUID(org)]

