"""
End-to-end tests for POST /api/analyze and /api/compare through the real app.

Explorer calls are stubbed at the fetch layer; the graph builder, pattern
detection, ML scoring and persistence all run for real.
"""
import uuid
from datetime import datetime, timedelta

import pytest

from e2e_support import *  # noqa: F401,F403  (environment, app, fixtures, helpers)
from services import graph
from services.blockchain import BlockchainAPIError

BTC_LEGACY = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
BTC_PEER = "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"
ETH_ADDR = "0x" + "ab" * 20


@pytest.fixture
def signed_in(client):
    user = uuid.uuid4()
    org = create_org(client, user)
    return bearer(make_token(user)), org


@pytest.fixture
def explorer(monkeypatch):
    """Record fetches; by default every wallet has one transfer to a peer."""
    state = {"calls": [], "fail": None}

    async def fetch(address, chain, limit=50):
        state["calls"].append(address)
        if state["fail"]:
            raise state["fail"]
        if address in (BTC_LEGACY, ETH_ADDR):
            peer = BTC_PEER if chain == "btc" else "0x" + "cd" * 20
            return [{"hash": "h1", "from": address, "to": peer, "value": 0.5,
                     "timestamp": "1700000000", "chain": chain, "is_error": False}]
        return []

    monkeypatch.setattr(graph, "fetch_transactions", fetch)
    return state


def stored_analyses(org):
    db = database.SessionLocal()
    try:
        return db.query(WalletAnalysis).filter(WalletAnalysis.org_id == uuid.UUID(org)).all()
    finally:
        db.close()


def test_upstream_failure_returns_502_and_saves_nothing(client, signed_in, explorer):
    headers, org = signed_in
    explorer["fail"] = BlockchainAPIError("Etherscan error: Invalid API Key", chain="eth")
    resp = client.post("/api/analyze", json={"address": ETH_ADDR, "chain": "eth"}, headers=headers)
    assert resp.status_code == 502
    assert "Invalid API Key" in resp.json()["detail"]
    assert stored_analyses(org) == []


def test_rate_limited_upstream_returns_503_with_retry_after(client, signed_in, explorer):
    headers, org = signed_in
    explorer["fail"] = BlockchainAPIError("ETH explorer rate limit reached", chain="eth", rate_limited=True)
    resp = client.post("/api/analyze", json={"address": ETH_ADDR, "chain": "eth"}, headers=headers)
    assert resp.status_code == 503
    assert resp.headers["retry-after"] == "60"
    assert stored_analyses(org) == []


def test_btc_analysis_keeps_address_case(client, signed_in, explorer):
    headers, org = signed_in
    resp = client.post("/api/analyze", json={"address": BTC_LEGACY, "chain": "btc", "hops": 1}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["address"] == BTC_LEGACY
    assert {n["id"] for n in body["graph"]["nodes"]} == {BTC_LEGACY, BTC_PEER}
    assert body["graph"]["stats"]["complete"] is True
    assert explorer["calls"][0] == BTC_LEGACY
    [row] = stored_analyses(org)
    assert row.address == BTC_LEGACY


def test_invalid_address_is_rejected_before_fetching(client, signed_in, explorer):
    headers, _ = signed_in
    resp = client.post("/api/analyze", json={"address": BTC_LEGACY.lower(), "chain": "eth"}, headers=headers)
    assert resp.status_code == 400
    assert explorer["calls"] == []


def test_recent_analysis_is_reused(client, signed_in, explorer):
    headers, org = signed_in
    seeded = seed_analysis(org, ETH_ADDR)
    resp = client.post("/api/analyze", json={"address": ETH_ADDR, "chain": "eth"}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == seeded
    assert explorer["calls"] == []


def test_stale_analysis_is_refetched(client, signed_in, explorer):
    headers, org = signed_in
    seeded = seed_analysis(org, ETH_ADDR)
    db = database.SessionLocal()
    try:
        row = db.get(WalletAnalysis, seeded)
        row.created_at = datetime.utcnow() - timedelta(hours=25)
        db.commit()
    finally:
        db.close()

    resp = client.post("/api/analyze", json={"address": ETH_ADDR, "chain": "eth", "hops": 1}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] != seeded
    assert explorer["calls"][0] == ETH_ADDR


def test_compare_validates_addresses(client, signed_in, explorer):
    headers, _ = signed_in
    resp = client.post("/api/compare", json={"address_a": ETH_ADDR, "chain_a": "eth",
                                             "address_b": "not-an-address", "chain_b": "eth"}, headers=headers)
    assert resp.status_code == 400
    assert explorer["calls"] == []


def test_compare_surfaces_upstream_failure(client, signed_in, explorer):
    headers, _ = signed_in
    explorer["fail"] = BlockchainAPIError("BlockCypher returned HTTP 500", chain="btc")
    resp = client.post("/api/compare", json={"address_a": ETH_ADDR, "chain_a": "eth",
                                             "address_b": BTC_LEGACY, "chain_b": "btc"}, headers=headers)
    assert resp.status_code == 502
