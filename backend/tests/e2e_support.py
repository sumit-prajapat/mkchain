"""
Shared harness for end-to-end tests that drive the real FastAPI app (main.app)
through its full middleware stack with Supabase-shaped JWTs, against a
throwaway SQLite database. Import with `from e2e_support import *` so the
fixtures below are picked up by pytest.

Importing this module first configures the environment, so the real .env
database is never touched.
"""
import os
import tempfile
import time
import uuid

# Configure the environment before anything imports database/main, so the real
# .env database is never touched.
_TMP_DIR = tempfile.mkdtemp(prefix="mkchain-e2e-")
_DB_PATH = os.path.join(_TMP_DIR, "e2e.db")
_DB_URL = f"sqlite:///{_DB_PATH}"
_SECRET = "e2e-test-secret-" + "x" * 32
os.environ.update(
    DATABASE_URL=_DB_URL,
    SUPABASE_JWT_SECRET=_SECRET,
    SUPABASE_URL="",
    DEMO_MODE="false",
    BILLING_ENABLED="false",
    REDIS_URL="redis://127.0.0.1:1/0",  # unreachable: rate limiting degrades open
    GROQ_API_KEY="",                    # AI summaries use the deterministic fallback
)

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _jsonb_as_json_on_sqlite(type_, compiler, **kw):
    return "JSON"


import database  # noqa: E402

# Another test module may have imported `database` first with a different URL.
# Rebinding the shared sessionmaker points every importer at the test database.
_engine = create_engine(_DB_URL, connect_args={"check_same_thread": False})
database.engine = _engine
database.SessionLocal.configure(bind=_engine)

import main  # noqa: E402
from core.config import get_settings  # noqa: E402
from models import Base, WalletAnalysis  # noqa: E402
from models_organization import OrganizationMember  # noqa: E402
import ml.risk_scorer as _risk_scorer  # noqa: E402

# Train/load the risk model in the temp dir instead of writing ml/risk_model.pkl.
_risk_scorer.MODEL_PATH = os.path.join(_TMP_DIR, "risk_model.pkl")

FRONTEND_ORIGIN = "http://localhost:5173"


@pytest.fixture(autouse=True)
def _fresh_db(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", _SECRET)
    monkeypatch.setenv("SUPABASE_URL", "")
    get_settings.cache_clear()

    async def no_redis():
        return None

    # Rate limiting degrades open without Redis; skip the slow connection attempts.
    monkeypatch.setattr("middleware.rate_limit.get_redis", no_redis)
    Base.metadata.drop_all(_engine)
    Base.metadata.create_all(_engine)
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    # No context manager: startup events (the job scheduler) are not run.
    return TestClient(main.app, raise_server_exceptions=False)


def make_token(user_id=None, *, secret=_SECRET, aud="authenticated", exp_in=3600, **claims):
    payload = {
        "sub": str(user_id or uuid.uuid4()),
        "aud": aud,
        "role": "authenticated",
        "exp": int(time.time()) + exp_in,
        **claims,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def bearer(token, org_id=None):
    headers = {"Authorization": f"Bearer {token}"}
    if org_id:
        headers["X-Organization-ID"] = str(org_id)
    return headers


def create_org(client, user_id, name="Acme Forensics"):
    resp = client.post("/api/organizations", json={"name": name}, headers=bearer(make_token(user_id)))
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def seed_analysis(org_id, address):
    db = database.SessionLocal()
    try:
        row = WalletAnalysis(
            org_id=uuid.UUID(str(org_id)), user_id=uuid.uuid4(), address=address,
            chain="eth", risk_score=10, risk_label="LOW", flags=[],
        )
        db.add(row)
        db.commit()
        return row.id
    finally:
        db.close()


def add_member(org_id, user_id, role):
    db = database.SessionLocal()
    try:
        db.add(OrganizationMember(
            organization_id=uuid.UUID(str(org_id)), user_id=uuid.UUID(str(user_id)), role=role,
        ))
        db.commit()
    finally:
        db.close()


__all__ = [
    "FRONTEND_ORIGIN", "_engine", "_fresh_db", "client", "make_token", "bearer",
    "create_org", "seed_analysis", "add_member", "database", "main", "jwt",
    "WalletAnalysis",
]
