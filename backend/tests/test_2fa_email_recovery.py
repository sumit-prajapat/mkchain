"""
Tests for 2FA email recovery.

Recovery is for a signed-in user (password already checked by Supabase) who has
lost both the authenticator and the backup codes: a code is mailed to the email
in their token, and entering it turns 2FA off.

Covers the service (code lifetime, attempt limit, resend cooldown), the Resend
sender, and the /recovery and /disable routes. Runs on in-memory SQLite.
Requirements: 21.1-21.6
"""
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import httpx
import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import get_db
from models import Base
from models_auth_security import AuditEvent, TOTPRecoveryCode, UserBackupCode, UserTOTPSecret
from services import email_service as email_module
from services.email_service import EmailService
from services.totp_service import MAX_RECOVERY_CODE_ATTEMPTS, TOTPService
import routes.auth_2fa as auth_2fa_routes

USER_ID = uuid.uuid4()
ORG_ID = uuid.uuid4()
USER_EMAIL = "analyst@example.com"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def encryption_key(monkeypatch):
    monkeypatch.setenv("TOTP_ENCRYPTION_KEY", Fernet.generate_key().decode())


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    yield factory
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def service(db):
    return TOTPService(db)


def enable_2fa(db, user_id=USER_ID) -> str:
    """Give the user an enabled authenticator and two backup codes. Returns the TOTP secret."""
    secret = pyotp.random_base32()
    db.add(UserTOTPSecret(
        user_id=user_id,
        org_id=ORG_ID,
        encrypted_secret=TOTPService(db)._encrypt_secret(secret),
        is_enabled=True,
        verified_at=datetime.now(timezone.utc),
    ))
    for code in ("ABCD1234", "EFGH5678"):
        db.add(UserBackupCode(
            user_id=user_id,
            code_hash=bcrypt.hashpw(code.encode(), bcrypt.gensalt(rounds=4)).decode(),
            is_used=False,
        ))
    db.commit()
    return secret


def active_codes(db, user_id=USER_ID):
    return db.query(TOTPRecoveryCode).filter(
        TOTPRecoveryCode.user_id == user_id,
        TOTPRecoveryCode.is_used == False,  # noqa: E712
    ).all()


def wrong_code(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class TestRecoveryCodeService:

    @pytest.mark.asyncio
    async def test_code_is_six_digits_hashed_and_expires_in_ten_minutes(self, service, db):
        before = datetime.now(timezone.utc)
        code, expires_at = await service.generate_recovery_code(USER_ID)

        assert len(code) == 6 and code.isdigit()
        assert abs((expires_at - (before + timedelta(minutes=10))).total_seconds()) < 2

        [stored] = active_codes(db)
        assert stored.code_hash != code
        assert bcrypt.checkpw(code.encode(), stored.code_hash.encode())
        assert stored.failed_attempts == 0

    @pytest.mark.asyncio
    async def test_new_code_replaces_unused_one(self, service, db):
        first, _ = await service.generate_recovery_code(USER_ID)
        second, _ = await service.generate_recovery_code(USER_ID)

        assert len(active_codes(db)) == 1
        if first != second:
            assert await service.verify_recovery_code(USER_ID, first) is False
        assert await service.verify_recovery_code(USER_ID, second) is True

    @pytest.mark.asyncio
    async def test_code_works_once(self, service, db):
        code, _ = await service.generate_recovery_code(USER_ID)

        assert await service.verify_recovery_code(USER_ID, code) is True
        assert await service.verify_recovery_code(USER_ID, code) is False

    @pytest.mark.asyncio
    async def test_expired_code_is_rejected(self, service, db):
        code, _ = await service.generate_recovery_code(USER_ID)
        [stored] = active_codes(db)
        stored.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

        assert await service.verify_recovery_code(USER_ID, code) is False

    @pytest.mark.asyncio
    async def test_code_is_burned_after_too_many_wrong_guesses(self, service, db):
        code, _ = await service.generate_recovery_code(USER_ID)

        for _ in range(MAX_RECOVERY_CODE_ATTEMPTS):
            assert await service.verify_recovery_code(USER_ID, wrong_code(code)) is False

        assert active_codes(db) == []
        # Even the right code no longer works
        assert await service.verify_recovery_code(USER_ID, code) is False

    @pytest.mark.asyncio
    async def test_right_code_still_works_below_the_limit(self, service, db):
        code, _ = await service.generate_recovery_code(USER_ID)
        for _ in range(MAX_RECOVERY_CODE_ATTEMPTS - 1):
            await service.verify_recovery_code(USER_ID, wrong_code(code))

        assert await service.verify_recovery_code(USER_ID, code) is True

    @pytest.mark.asyncio
    async def test_codes_are_per_user(self, service, db):
        code, _ = await service.generate_recovery_code(USER_ID)

        assert await service.verify_recovery_code(uuid.uuid4(), code) is False
        assert await service.verify_recovery_code(USER_ID, code) is True

    @pytest.mark.asyncio
    async def test_cooldown_after_sending(self, service, db):
        assert await service.recovery_code_cooldown_remaining(USER_ID) == 0

        await service.generate_recovery_code(USER_ID)
        assert 0 < await service.recovery_code_cooldown_remaining(USER_ID) <= 60

        [stored] = active_codes(db)
        stored.created_at = datetime.now(timezone.utc) - timedelta(seconds=61)
        db.commit()
        assert await service.recovery_code_cooldown_remaining(USER_ID) == 0

    @pytest.mark.asyncio
    async def test_disabling_2fa_clears_pending_codes(self, service, db):
        enable_2fa(db)
        await service.generate_recovery_code(USER_ID)

        assert await service.disable_totp(USER_ID) is True
        assert active_codes(db) == []

    @pytest.mark.asyncio
    async def test_cleanup_deletes_expired_codes(self, service, db):
        await service.generate_recovery_code(USER_ID)
        [stored] = active_codes(db)
        stored.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

        assert await service.cleanup_expired_recovery_codes() == 1


# ---------------------------------------------------------------------------
# Email sender
# ---------------------------------------------------------------------------

class TestEmailService:

    @pytest.fixture
    def sent(self, monkeypatch):
        """Route the sender's HTTP calls to a fake Resend and record them."""
        class Recorder(list):
            pass

        requests = Recorder()
        status = {"code": 200}

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(status["code"], json={"id": "email_1"})

        real_client = httpx.AsyncClient

        def client_factory(*args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            return real_client(*args, **kwargs)

        monkeypatch.setattr(email_module.httpx, "AsyncClient", client_factory)
        requests.status = status
        return requests

    @pytest.mark.asyncio
    async def test_without_api_key_nothing_is_sent_and_code_is_not_logged(self, monkeypatch, sent, caplog):
        monkeypatch.delenv("RESEND_API_KEY", raising=False)
        caplog.set_level("DEBUG", logger=email_module.__name__)

        ok = await EmailService().send_2fa_recovery_code(USER_EMAIL, "482913", 10)

        assert ok is False
        assert sent == []
        assert "482913" not in caplog.text
        assert USER_EMAIL not in caplog.text

    @pytest.mark.asyncio
    async def test_placeholder_key_counts_as_unset(self, monkeypatch, sent):
        monkeypatch.setenv("RESEND_API_KEY", "re_your_resend_api_key")

        assert await EmailService().send_2fa_recovery_code(USER_EMAIL, "482913") is False
        assert sent == []

    @pytest.mark.asyncio
    async def test_sends_through_resend(self, monkeypatch, sent, caplog):
        monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
        monkeypatch.setenv("FROM_EMAIL", "security@example.com")
        caplog.set_level("DEBUG", logger=email_module.__name__)

        ok = await EmailService().send_2fa_recovery_code(USER_EMAIL, "482913", 10)

        assert ok is True
        [request] = sent
        assert str(request.url) == "https://api.resend.com/emails"
        assert request.headers["Authorization"] == "Bearer re_test_key"
        body = request.read().decode()
        assert USER_EMAIL in body and "482913" in body
        assert "security@example.com" in body
        assert "482913" not in caplog.text

    @pytest.mark.asyncio
    async def test_provider_error_returns_false(self, monkeypatch, sent):
        monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
        sent.status["code"] = 422

        assert await EmailService().send_2fa_recovery_code(USER_EMAIL, "482913") is False

    @pytest.mark.asyncio
    async def test_notification_escapes_ip_in_html(self, monkeypatch, sent):
        monkeypatch.setenv("RESEND_API_KEY", "re_test_key")

        ok = await EmailService().send_2fa_recovery_notification(
            USER_EMAIL, "<script>x</script>", "2026-12-27T10:00:00+00:00"
        )

        assert ok is True
        import json
        payload = json.loads(sent[0].read())
        assert "<script>" not in payload["html"]
        assert "&lt;script&gt;" in payload["html"]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

class FakeEmailService:
    """Stands in for EmailService in route tests and records what was sent."""
    outbox = []
    succeed = True

    async def send_2fa_recovery_code(self, to_email, recovery_code, expires_in_minutes=10):
        FakeEmailService.outbox.append(("code", to_email, recovery_code))
        return FakeEmailService.succeed

    async def send_2fa_recovery_notification(self, to_email, ip_address, timestamp):
        FakeEmailService.outbox.append(("notice", to_email, ip_address))
        return True


@pytest.fixture
def caller():
    """What the auth middleware would have put on request.state."""
    return {
        "user_id": str(USER_ID),
        "organization_id": str(ORG_ID),
        "user_email": USER_EMAIL,
        "is_api_key_auth": False,
    }


@pytest.fixture
def client(session_factory, caller, monkeypatch):
    FakeEmailService.outbox = []
    FakeEmailService.succeed = True
    monkeypatch.setattr(auth_2fa_routes, "EmailService", FakeEmailService)

    app = FastAPI()

    @app.middleware("http")
    async def fake_auth(request: Request, call_next):
        for key, value in caller.items():
            setattr(request.state, key, value)
        return await call_next(request)

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    app.include_router(auth_2fa_routes.router)
    return TestClient(app)


def audit_types(db):
    db.expire_all()
    return [e.event_type for e in db.query(AuditEvent).order_by(AuditEvent.created_at).all()]


def is_enabled(db):
    db.expire_all()
    return db.query(UserTOTPSecret).filter(UserTOTPSecret.user_id == USER_ID).one().is_enabled


class TestRecoveryRoutes:

    def test_full_recovery_turns_2fa_off(self, client, db):
        enable_2fa(db)

        response = client.post("/api/auth/2fa/recovery/request")
        assert response.status_code == 200, response.text
        assert response.json()["expires_in_minutes"] == 10

        [(kind, to, code)] = FakeEmailService.outbox
        assert (kind, to) == ("code", USER_EMAIL)
        assert code not in response.text

        response = client.post("/api/auth/2fa/recovery/verify", json={"recovery_code": code})
        assert response.status_code == 200, response.text

        assert is_enabled(db) is False
        assert db.query(UserBackupCode).count() == 0
        assert FakeEmailService.outbox[-1][:2] == ("notice", USER_EMAIL)
        assert audit_types(db) == ["2fa_recovery_requested", "2fa_recovery_completed"]
        completed = db.query(AuditEvent).filter(AuditEvent.event_type == "2fa_recovery_completed").one()
        assert completed.severity == "critical"

    def test_request_body_email_is_ignored(self, client, db):
        enable_2fa(db)

        client.post("/api/auth/2fa/recovery/request", json={"email": "attacker@example.com"})

        assert [to for _, to, _ in FakeEmailService.outbox] == [USER_EMAIL]

    def test_request_needs_2fa_enabled(self, client, db):
        response = client.post("/api/auth/2fa/recovery/request")

        assert response.status_code == 400
        assert "not enabled" in response.json()["detail"]
        assert FakeEmailService.outbox == []

    def test_request_needs_an_email_on_the_account(self, client, db, caller):
        enable_2fa(db)
        caller["user_email"] = None

        response = client.post("/api/auth/2fa/recovery/request")

        assert response.status_code == 400
        assert FakeEmailService.outbox == []

    def test_api_keys_cannot_recover(self, client, db, caller):
        enable_2fa(db)
        caller["is_api_key_auth"] = True

        assert client.post("/api/auth/2fa/recovery/request").status_code == 403
        assert client.post("/api/auth/2fa/recovery/verify", json={"recovery_code": "123456"}).status_code == 403
        assert FakeEmailService.outbox == []

    def test_unauthenticated_caller_is_refused(self, client, db, caller):
        enable_2fa(db)
        caller["user_id"] = None

        assert client.post("/api/auth/2fa/recovery/request").status_code == 401

    def test_second_request_within_a_minute_is_throttled(self, client, db):
        enable_2fa(db)

        assert client.post("/api/auth/2fa/recovery/request").status_code == 200
        response = client.post("/api/auth/2fa/recovery/request")

        assert response.status_code == 429
        assert int(response.headers["Retry-After"]) > 0
        assert len(FakeEmailService.outbox) == 1

    def test_failed_email_leaves_no_live_code(self, client, db):
        enable_2fa(db)
        FakeEmailService.succeed = False

        response = client.post("/api/auth/2fa/recovery/request")

        assert response.status_code == 503
        db.expire_all()
        assert active_codes(db) == []
        # And the user can retry straight away
        FakeEmailService.succeed = True
        assert client.post("/api/auth/2fa/recovery/request").status_code == 200

    def test_wrong_code_is_rejected_and_logged(self, client, db):
        enable_2fa(db)
        client.post("/api/auth/2fa/recovery/request")
        code = FakeEmailService.outbox[0][2]

        response = client.post("/api/auth/2fa/recovery/verify", json={"recovery_code": wrong_code(code)})

        assert response.status_code == 400
        assert is_enabled(db) is True
        assert audit_types(db)[-1] == "2fa_recovery_failed"

    def test_guessing_burns_the_code(self, client, db):
        enable_2fa(db)
        client.post("/api/auth/2fa/recovery/request")
        code = FakeEmailService.outbox[0][2]

        for _ in range(MAX_RECOVERY_CODE_ATTEMPTS):
            client.post("/api/auth/2fa/recovery/verify", json={"recovery_code": wrong_code(code)})
        response = client.post("/api/auth/2fa/recovery/verify", json={"recovery_code": code})

        assert response.status_code == 400
        assert is_enabled(db) is True

    def test_malformed_code_is_a_validation_error(self, client, db):
        response = client.post("/api/auth/2fa/recovery/verify", json={"recovery_code": "12ab56"})

        assert response.status_code == 422


class TestDisableRequiresSecondFactor:

    def test_disable_with_authenticator_code(self, client, db):
        secret = enable_2fa(db)

        response = client.post("/api/auth/2fa/disable", json={"code": pyotp.TOTP(secret).now()})

        assert response.status_code == 200, response.text
        assert is_enabled(db) is False
        assert audit_types(db)[-1] == "2fa_disabled"

    def test_disable_with_backup_code(self, client, db):
        enable_2fa(db)

        response = client.post("/api/auth/2fa/disable", json={"code": "ABCD1234"})

        assert response.status_code == 200, response.text
        assert is_enabled(db) is False

    def test_wrong_code_keeps_2fa_on(self, client, db):
        secret = enable_2fa(db)
        bad = wrong_code(pyotp.TOTP(secret).now())

        response = client.post("/api/auth/2fa/disable", json={"code": bad})

        assert response.status_code == 400
        assert is_enabled(db) is True
        assert audit_types(db)[-1] == "2fa_verify_failure"

    def test_password_alone_no_longer_disables(self, client, db):
        enable_2fa(db)

        response = client.post("/api/auth/2fa/disable", json={"password": "hunter2"})

        assert response.status_code == 422
        assert is_enabled(db) is True

    def test_disable_when_not_enabled(self, client, db):
        response = client.post("/api/auth/2fa/disable", json={"code": "123456"})

        assert response.status_code == 400
        assert "not enabled" in response.json()["detail"]
