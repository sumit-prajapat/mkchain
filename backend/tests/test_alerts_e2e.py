"""
End-to-end tests for the watch list, alert checks, alert feed and live stream.

Explorer calls are stubbed at services.alert_monitor.fetch_transactions; the
routes, auth, organization scoping and database writes run for real.
"""
import asyncio
import json
import time
import uuid
from types import SimpleNamespace

import pytest

from e2e_support import *  # noqa: F401,F403  (environment, app, fixtures, helpers)
from models import Alert, WatchedAddress
from routes import alerts as alerts_routes
from services import alert_monitor
from services.blockchain import KNOWN_MIXERS, BlockchainAPIError
from services.darkweb import BAD_ADDRESSES

WATCHED = "0x" + "ab" * 20
PEER = "0x" + "cd" * 20
BTC_WATCHED = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"


def now_ts(offset_seconds=0):
    return str(int(time.time()) + offset_seconds)


def tx(hash_, frm, to, value=1.0, ts=None, chain="eth"):
    return {"hash": hash_, "from": frm, "to": to, "value": value,
            "timestamp": ts or now_ts(), "chain": chain, "is_error": False}


@pytest.fixture
def explorer(monkeypatch):
    """Per-address transaction lists (newest first); set state['fail'] to raise."""
    state = {"txns": {}, "fail": None, "calls": []}

    async def fetch(address, chain, limit=100):
        state["calls"].append(address)
        if state["fail"]:
            raise state["fail"]
        return list(state["txns"].get(address, []))

    monkeypatch.setattr(alert_monitor, "fetch_transactions", fetch)
    monkeypatch.setattr(alert_monitor, "DELAY_BETWEEN_WALLETS_SECONDS", 0)
    return state


@pytest.fixture
def org(client):
    user = uuid.uuid4()
    org_id = create_org(client, user)
    return SimpleNamespace(id=org_id, user=user, headers=bearer(make_token(user)))


def add_watch(client, org, address=WATCHED, chain="eth", threshold=70):
    resp = client.post("/api/alerts/watch", headers=org.headers,
                       json={"address": address, "chain": chain, "label": "subject", "alert_threshold": threshold})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def check(client, org, watch_id):
    return client.post(f"/api/alerts/check-now/{watch_id}", headers=org.headers)


def db_alerts():
    db = database.SessionLocal()
    try:
        return db.query(Alert).order_by(Alert.id).all()
    finally:
        db.close()


# ── Watch list ───────────────────────────────────────────────────────────────

def test_add_watch_normalizes_and_lists_threshold(client, org):
    watch_id = add_watch(client, org, address=WATCHED.upper().replace("0X", "0x"), threshold=85)
    rows = client.get("/api/alerts/watched", headers=org.headers).json()
    assert [(r["id"], r["address"], r["alert_threshold"]) for r in rows] == [(watch_id, WATCHED, 85)]
    assert rows[0]["last_checked"].endswith("Z")


def test_add_watch_rejects_bad_address_and_chain(client, org):
    bad = client.post("/api/alerts/watch", headers=org.headers, json={"address": "0x123", "chain": "eth"})
    assert bad.status_code == 400
    chain = client.post("/api/alerts/watch", headers=org.headers, json={"address": WATCHED, "chain": "doge"})
    assert chain.status_code == 400


def test_watch_routes_need_an_organization(client):
    headers = bearer(make_token(uuid.uuid4()))  # signed in, no organization
    assert client.get("/api/alerts/watched", headers=headers).status_code == 403
    assert client.get("/api/alerts/feed", headers=headers).status_code == 403


# ── Checking for new transactions ────────────────────────────────────────────

def test_first_check_treats_old_history_as_baseline(client, org, explorer):
    explorer["txns"][WATCHED] = [tx("old2", PEER, WATCHED, ts=now_ts(-86400)),
                                 tx("old1", WATCHED, PEER, ts=now_ts(-2 * 86400))]
    watch_id = add_watch(client, org)

    resp = check(client, org, watch_id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["new_alerts"] == 0
    assert db_alerts() == []

    # A new transaction lands: exactly one alert, stored with the organization.
    explorer["txns"][WATCHED].insert(0, tx("new1", PEER, WATCHED, value=2.5))
    assert check(client, org, watch_id).json()["new_alerts"] == 1
    [alert] = db_alerts()
    assert str(alert.org_id) == org.id
    assert (alert.tx_hash, alert.alert_type, alert.value) == ("new1", "new_tx", 2.5)
    assert alert.message.startswith("Incoming transaction")

    # Nothing new: no duplicate.
    assert check(client, org, watch_id).json()["new_alerts"] == 0


def test_first_check_alerts_on_activity_since_watching(client, org, explorer):
    watch_id = add_watch(client, org)
    explorer["txns"][WATCHED] = [tx("fresh", WATCHED, PEER, value=1.0)]
    assert check(client, org, watch_id).json()["new_alerts"] == 1
    assert db_alerts()[0].message.startswith("Outgoing transaction")


def test_wallet_with_no_history_alerts_on_its_first_transaction(client, org, explorer):
    watch_id = add_watch(client, org)
    assert check(client, org, watch_id).json()["new_alerts"] == 0
    explorer["txns"][WATCHED] = [tx("first", PEER, WATCHED)]
    assert check(client, org, watch_id).json()["new_alerts"] == 1


def test_alert_types_darkweb_mixer_and_high_risk(client, org, explorer):
    bad = next(a for a, v in BAD_ADDRESSES.items() if a.startswith("0x") and a not in KNOWN_MIXERS)
    mixer = sorted(KNOWN_MIXERS)[0]
    risky = "0x" + "ef" * 20
    db = database.SessionLocal()
    try:
        db.add(WalletAnalysis(org_id=uuid.UUID(org.id), user_id=org.user, address=risky, chain="eth",
                              risk_score=90, risk_label="CRITICAL", flags=[]))
        db.commit()
    finally:
        db.close()

    watch_id = add_watch(client, org, threshold=70)
    explorer["txns"][WATCHED] = [
        tx("t_plain", WATCHED, PEER),
        tx("t_risky", risky, WATCHED),
        tx("t_mixer", WATCHED, mixer),
        tx("t_bad", bad, WATCHED),
    ]
    assert check(client, org, watch_id).json()["new_alerts"] == 4
    types = {a.tx_hash: a.alert_type for a in db_alerts()}
    assert types == {"t_plain": "new_tx", "t_risky": "high_risk", "t_mixer": "mixer", "t_bad": "darkweb"}


def test_high_risk_respects_threshold_and_organization(client, org, explorer):
    risky = "0x" + "ef" * 20
    other_org = uuid.uuid4()
    db = database.SessionLocal()
    try:
        db.add(WalletAnalysis(org_id=uuid.UUID(org.id), user_id=org.user, address=risky, chain="eth",
                              risk_score=60, risk_label="HIGH", flags=[]))
        db.add(WalletAnalysis(org_id=other_org, user_id=uuid.uuid4(), address=risky, chain="eth",
                              risk_score=99, risk_label="CRITICAL", flags=[]))
        db.commit()
    finally:
        db.close()

    watch_id = add_watch(client, org, threshold=70)  # 60 is below it; 99 is another org's analysis
    explorer["txns"][WATCHED] = [tx("t1", risky, WATCHED)]
    check(client, org, watch_id)
    assert db_alerts()[0].alert_type == "new_tx"


def test_bitcoin_rows_of_one_transaction_make_one_alert(client, org, explorer):
    peers = ["3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy", "bc1q" + "t" * 38]
    assert not any(p.lower() in BAD_ADDRESSES for p in peers)
    watch_id = add_watch(client, org, address=BTC_WATCHED, chain="btc")
    explorer["txns"][BTC_WATCHED] = [
        tx("btc1", BTC_WATCHED, peers[0], value=0.4, chain="btc"),
        tx("btc1", BTC_WATCHED, peers[1], value=0.1, chain="btc"),
    ]
    assert check(client, org, watch_id).json()["new_alerts"] == 1
    [alert] = db_alerts()
    assert alert.value == pytest.approx(0.5)
    assert alert.message == "Outgoing transaction: 0.500000 BTC"


def test_alerts_per_check_are_capped(client, org, explorer):
    watch_id = add_watch(client, org)
    explorer["txns"][WATCHED] = [tx(f"h{i}", PEER, WATCHED) for i in range(8)]
    assert check(client, org, watch_id).json()["new_alerts"] == alert_monitor.MAX_ALERTS_PER_CHECK
    # The newest hash is remembered, so the skipped ones don't come back later.
    assert check(client, org, watch_id).json()["new_alerts"] == 0


@pytest.mark.parametrize("rate_limited,status", [(False, 502), (True, 503)])
def test_explorer_failure_is_reported_and_changes_nothing(client, org, explorer, rate_limited, status):
    watch_id = add_watch(client, org)
    explorer["fail"] = BlockchainAPIError("explorer down", chain="eth", address=WATCHED, rate_limited=rate_limited)
    resp = check(client, org, watch_id)
    assert resp.status_code == status
    assert db_alerts() == []

    db = database.SessionLocal()
    try:
        assert db.get(WatchedAddress, watch_id).last_tx_hash == ""
    finally:
        db.close()


def test_readding_a_removed_watch_resets_its_baseline(client, org, explorer):
    explorer["txns"][WATCHED] = [tx("a", PEER, WATCHED, ts=now_ts(-86400))]
    watch_id = add_watch(client, org)
    check(client, org, watch_id)
    assert client.delete(f"/api/alerts/watch/{watch_id}", headers=org.headers).status_code == 200
    assert client.get("/api/alerts/watched", headers=org.headers).json() == []

    # Activity while unwatched (older than the slack window) is not alerted on.
    explorer["txns"][WATCHED].insert(0, tx("while_unwatched", PEER, WATCHED, ts=now_ts(-3600)))
    assert add_watch(client, org) == watch_id
    assert check(client, org, watch_id).json()["new_alerts"] == 0


# ── Feed, read state and organization isolation ──────────────────────────────

def test_feed_and_mark_read_are_scoped_to_the_organization(client, org, explorer):
    other_user = uuid.uuid4()
    other = SimpleNamespace(id=create_org(client, other_user, "Other"), user=other_user,
                            headers=bearer(make_token(other_user)))

    mine = add_watch(client, org)
    theirs = add_watch(client, other)
    assert mine != theirs  # same address, separate watches per org
    explorer["txns"][WATCHED] = [tx("shared", PEER, WATCHED)]
    check(client, org, mine)
    check(client, other, theirs)

    my_feed = client.get("/api/alerts/feed", headers=org.headers).json()
    their_feed = client.get("/api/alerts/feed", headers=other.headers).json()
    assert len(my_feed) == len(their_feed) == 1
    assert my_feed[0]["id"] != their_feed[0]["id"]
    assert my_feed[0]["created_at"].endswith("Z")

    # Marking both ids from my org only changes mine.
    resp = client.post("/api/alerts/read", headers=org.headers,
                       json={"alert_ids": [my_feed[0]["id"], their_feed[0]["id"]]})
    assert resp.status_code == 200 and resp.json()["updated"] == 1
    assert client.get("/api/alerts/feed", headers=org.headers).json()[0]["is_read"] is True
    assert client.get("/api/alerts/feed", headers=other.headers).json()[0]["is_read"] is False

    # Another org can't check or remove my watch.
    assert check(client, other, mine).status_code == 404
    assert client.delete(f"/api/alerts/watch/{mine}", headers=other.headers).status_code == 404


def test_mark_read_requires_alert_ids(client, org):
    resp = client.post("/api/alerts/read", headers=org.headers, json={"alert_id": "1"})
    assert resp.status_code == 422


# ── Background job ───────────────────────────────────────────────────────────

def test_background_check_continues_past_a_failing_wallet(client, org, explorer, monkeypatch):
    failing = "0x" + "99" * 20
    add_watch(client, org, address=failing)
    add_watch(client, org)
    explorer["txns"][WATCHED] = [tx("bg", PEER, WATCHED)]

    real_fetch = alert_monitor.fetch_transactions

    async def fetch(address, chain, limit=100):
        if address == failing:
            raise BlockchainAPIError("down", chain=chain, address=address)
        return await real_fetch(address, chain, limit)

    monkeypatch.setattr(alert_monitor, "fetch_transactions", fetch)

    db = database.SessionLocal()
    try:
        summary = asyncio.run(alert_monitor.check_all_watched_addresses(db))
    finally:
        db.close()
    assert summary == {"checked": 1, "failed": 1, "alerts": 1}
    assert [a.tx_hash for a in db_alerts()] == ["bg"]


def test_scheduler_registers_alert_job(monkeypatch):
    from services.background_jobs import BackgroundJobScheduler

    monkeypatch.setenv("ALERT_CHECK_INTERVAL_MINUTES", "7")
    sched = BackgroundJobScheduler(db_session_factory=database.SessionLocal)
    monkeypatch.setattr(sched.scheduler, "start", lambda: None)
    sched.start()
    job = sched.scheduler.get_job("watched_address_check")
    assert job is not None and job.trigger.interval.total_seconds() == 7 * 60

    monkeypatch.setenv("ALERT_CHECK_INTERVAL_MINUTES", "0")
    sched2 = BackgroundJobScheduler(db_session_factory=database.SessionLocal)
    monkeypatch.setattr(sched2.scheduler, "start", lambda: None)
    sched2.start()
    assert sched2.scheduler.get_job("watched_address_check") is None


# ── Live stream ──────────────────────────────────────────────────────────────

class FakeStreamRequest:
    """Enough of a Request for the stream endpoint: disconnects after N polls."""

    def __init__(self, org_id, polls):
        self.state = SimpleNamespace(organization_id=org_id)
        self._polls = polls

    async def is_disconnected(self):
        self._polls -= 1
        return self._polls < 0


def read_stream(org_id, polls, after_id=None, between_polls=None):
    async def run():
        response = await alerts_routes.alert_stream(FakeStreamRequest(org_id, polls), after_id=after_id)
        frames = []
        async for chunk in response.body_iterator:
            frames.append(chunk)
            if between_polls and chunk.startswith("retry:"):
                between_polls()
        return frames

    return asyncio.run(run())


def data_frames(frames):
    out = []
    for frame in frames:
        for line in frame.splitlines():
            if line.startswith("data: "):
                out.append(json.loads(line[6:]))
    return out


def test_stream_sends_only_alerts_created_after_it_opened(client, org, explorer, monkeypatch):
    monkeypatch.setattr(alerts_routes, "STREAM_POLL_SECONDS", 0)
    monkeypatch.setattr(alerts_routes, "STREAM_KEEPALIVE_SECONDS", 1000)
    watch_id = add_watch(client, org)
    explorer["txns"][WATCHED] = [tx("before", PEER, WATCHED)]
    check(client, org, watch_id)

    def new_alert_arrives():
        explorer["txns"][WATCHED].insert(0, tx("after", PEER, WATCHED))
        check(client, org, watch_id)

    events = data_frames(read_stream(org.id, polls=2, between_polls=new_alert_arrives))
    assert events[0]["type"] == "connected"
    alerts = [e for e in events if e["type"] == "alert"]
    assert [a["tx_hash"] for a in alerts] == ["after"]
    assert alerts[0]["alert_type"] == "new_tx"


def test_stream_resumes_after_id_and_ignores_other_orgs(client, org, explorer, monkeypatch):
    monkeypatch.setattr(alerts_routes, "STREAM_POLL_SECONDS", 0)
    other_user = uuid.uuid4()
    other = SimpleNamespace(id=create_org(client, other_user, "Other"), headers=bearer(make_token(other_user)))
    mine, theirs = add_watch(client, org), add_watch(client, other)
    explorer["txns"][WATCHED] = [tx("x1", PEER, WATCHED)]
    check(client, org, mine)
    check(client, other, theirs)

    events = data_frames(read_stream(org.id, polls=1, after_id=0))
    alerts = [e for e in events if e["type"] == "alert"]
    assert len(alerts) == 1 and alerts[0]["watched_id"] == mine


def test_stream_sends_keepalive_comments(org, monkeypatch):
    monkeypatch.setattr(alerts_routes, "STREAM_POLL_SECONDS", 0.0)
    monkeypatch.setattr(alerts_routes, "STREAM_KEEPALIVE_SECONDS", 0.0)
    frames = read_stream(org.id, polls=2)
    assert any(f.startswith(":") for f in frames)
    assert all(e["type"] == "connected" for e in data_frames(frames))


def test_stream_requires_an_organization(client):
    resp = client.get("/api/alerts/stream", headers=bearer(make_token(uuid.uuid4())))
    assert resp.status_code == 403
