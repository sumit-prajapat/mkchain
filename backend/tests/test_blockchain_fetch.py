"""
Unit tests for the blockchain fetch layer and graph builder.

The HTTP client is faked: no network calls. The key guarantees:
- no transaction data is ever generated locally, demo mode or not
- an upstream failure raises instead of looking like an empty (clean) wallet
- Bitcoin addresses keep their case and transfers get the right direction
"""
import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from ml.risk_scorer import apply_darkweb_floor, risk_label_for_score
from services import blockchain, graph
from services.blockchain import (
    BlockchainAPIError,
    normalize_address,
    parse_blockcypher_transactions,
    validate_address,
)

ETH_ADDR = "0x" + "ab" * 20
BTC_LEGACY = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
BTC_BECH32 = "bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh"


class FakeExplorer:
    """Stands in for httpx.AsyncClient, replaying queued responses."""

    def __init__(self, monkeypatch, *responses):
        self.responses = list(responses)
        self.requests = []
        self.sleeps = []
        explorer = self

        class Client:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def get(self, url, params=None):
                explorer.requests.append((url, params))
                item = explorer.responses.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item

        async def fake_sleep(seconds):
            explorer.sleeps.append(seconds)

        monkeypatch.setattr(blockchain.httpx, "AsyncClient", Client)
        monkeypatch.setattr(blockchain.asyncio, "sleep", fake_sleep)


def etherscan(status, message, result):
    return httpx.Response(200, json={"status": status, "message": message, "result": result})


RATE_LIMITED = etherscan("0", "NOTOK", "Max calls per sec rate limit reached (3/sec)")

ETH_TX = {
    "hash": "0xabc", "from": ETH_ADDR.upper().replace("0X", "0x"), "to": "0xDEF" + "0" * 37,
    "value": str(2 * 10**18), "timeStamp": "1700000000", "isError": "0",
}


def run(coro):
    return asyncio.run(coro)


# --- Etherscan -------------------------------------------------------------------

def test_etherscan_transactions_are_parsed(monkeypatch):
    FakeExplorer(monkeypatch, etherscan("1", "OK", [ETH_TX]))
    [tx] = run(blockchain.fetch_transactions(ETH_ADDR, "eth"))
    assert tx["from"] == ETH_ADDR
    assert tx["to"] == "0xdef" + "0" * 37
    assert tx["value"] == 2.0
    assert tx["timestamp"] == "1700000000"


def test_confirmed_empty_history_returns_empty_list(monkeypatch):
    FakeExplorer(monkeypatch, etherscan("0", "No transactions found", []))
    assert run(blockchain.fetch_transactions(ETH_ADDR, "eth")) == []


@pytest.mark.parametrize("demo_mode", ["true", "false"])
def test_rate_limit_raises_and_never_fabricates_data(monkeypatch, demo_mode):
    monkeypatch.setenv("DEMO_MODE", demo_mode)
    explorer = FakeExplorer(monkeypatch, RATE_LIMITED, RATE_LIMITED, RATE_LIMITED)
    with pytest.raises(BlockchainAPIError) as err:
        run(blockchain.fetch_transactions(ETH_ADDR, "eth"))
    assert err.value.rate_limited
    assert len(explorer.requests) == 3
    assert explorer.sleeps == list(blockchain.RATE_LIMIT_RETRY_DELAYS)


def test_rate_limit_is_retried_until_it_succeeds(monkeypatch):
    explorer = FakeExplorer(monkeypatch, RATE_LIMITED, httpx.Response(429), etherscan("1", "OK", [ETH_TX]))
    assert len(run(blockchain.fetch_transactions(ETH_ADDR, "eth"))) == 1
    assert len(explorer.requests) == 3


def test_explorer_errors_are_not_retried(monkeypatch):
    explorer = FakeExplorer(monkeypatch, etherscan("0", "NOTOK", "Invalid API Key"))
    with pytest.raises(BlockchainAPIError, match="Invalid API Key") as err:
        run(blockchain.fetch_transactions(ETH_ADDR, "eth"))
    assert not err.value.rate_limited
    assert len(explorer.requests) == 1


@pytest.mark.parametrize("failure", [
    httpx.Response(500, text="oops"),
    httpx.Response(200, text="<html>not json</html>"),
    httpx.ConnectTimeout("timed out"),
    httpx.ConnectError("dns failure"),
])
def test_http_and_network_failures_raise(monkeypatch, failure):
    FakeExplorer(monkeypatch, failure)
    with pytest.raises(BlockchainAPIError):
        run(blockchain.fetch_transactions(ETH_ADDR, "eth"))


def test_unsupported_chain_raises():
    with pytest.raises(BlockchainAPIError):
        run(blockchain.fetch_transactions(ETH_ADDR, "solana"))


# --- Bitcoin ---------------------------------------------------------------------

def test_btc_address_case_is_preserved_in_the_request(monkeypatch):
    explorer = FakeExplorer(monkeypatch, httpx.Response(200, json={"txs": []}))
    assert run(blockchain.fetch_transactions(BTC_LEGACY, "btc")) == []
    url, _ = explorer.requests[0]
    assert url.endswith(f"/addrs/{BTC_LEGACY}/full")


def test_btc_http_errors_raise_with_reason(monkeypatch):
    FakeExplorer(monkeypatch, httpx.Response(400, json={"error": "Invalid address"}))
    with pytest.raises(BlockchainAPIError, match="Invalid address"):
        run(blockchain.fetch_transactions(BTC_LEGACY, "btc"))


def _io(address, value, key):
    return {"addresses": [address] if address else None, key: value}


def test_btc_outgoing_transfer_skips_change():
    tx = {
        "hash": "out", "confirmed": "2024-01-02T03:04:05Z",
        "inputs": [_io(BTC_LEGACY, 150_000_000, "output_value")],
        "outputs": [_io("1Recipient", 100_000_000, "value"), _io(BTC_LEGACY, 49_000_000, "value")],
    }
    [transfer] = parse_blockcypher_transactions([tx], BTC_LEGACY)
    assert (transfer["from"], transfer["to"], transfer["value"]) == (BTC_LEGACY, "1Recipient", 1.0)
    assert transfer["timestamp"] == str(int(datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc).timestamp()))


def test_btc_incoming_transfer_is_attributed_to_senders_proportionally():
    tx = {
        "hash": "in", "confirmed": "2024-01-02T03:04:05Z",
        "inputs": [_io("1SenderA", 300, "output_value"), _io("1SenderB", 100, "output_value"),
                   _io("1SenderA", 0, "output_value")],
        "outputs": [_io(BTC_LEGACY, 200, "value"), _io("1Change", 190, "value")],
    }
    transfers = parse_blockcypher_transactions([tx], BTC_LEGACY)
    assert {(t["from"], t["to"]) for t in transfers} == {("1SenderA", BTC_LEGACY), ("1SenderB", BTC_LEGACY)}
    by_sender = {t["from"]: t["value"] for t in transfers}
    assert by_sender["1SenderA"] == pytest.approx(150 / 1e8)
    assert by_sender["1SenderB"] == pytest.approx(50 / 1e8)
    assert sum(by_sender.values()) == pytest.approx(200 / 1e8)  # exactly what was received


def test_btc_coinbase_receipt_has_no_sender():
    tx = {"hash": "cb", "received": "2009-01-03T18:15:05Z", "inputs": [{"addresses": None}],
          "outputs": [_io(BTC_LEGACY, 5_000_000_000, "value")]}
    [transfer] = parse_blockcypher_transactions([tx], BTC_LEGACY)
    assert (transfer["from"], transfer["to"], transfer["value"]) == ("", BTC_LEGACY, 50.0)


def test_address_normalization_and_validation():
    assert normalize_address(f"  {BTC_LEGACY} ", "btc") == BTC_LEGACY
    assert normalize_address(BTC_BECH32.upper(), "btc") == BTC_BECH32
    assert normalize_address(ETH_ADDR.upper().replace("0X", "0x"), "eth") == ETH_ADDR
    assert validate_address(BTC_LEGACY, "btc")
    assert validate_address(BTC_BECH32.upper(), "btc")
    assert not validate_address(BTC_LEGACY.lower(), "btc")  # lowercased base58 is a different (invalid) address
    assert validate_address(ETH_ADDR.upper().replace("0X", "0x"), "polygon")
    assert not validate_address(ETH_ADDR, "btc")
    assert not validate_address(ETH_ADDR, "solana")


# --- graph builder ---------------------------------------------------------------

def test_root_fetch_failure_fails_the_graph(monkeypatch):
    async def failing(address, chain, limit=50):
        raise BlockchainAPIError("explorer down", chain=chain, address=address)

    monkeypatch.setattr(graph, "fetch_transactions", failing)
    with pytest.raises(BlockchainAPIError):
        run(graph.build_hop_graph(ETH_ADDR, "eth", max_hops=2))


def test_counterparty_fetch_failure_marks_graph_incomplete(monkeypatch):
    peer_ok, peer_down = "0x" + "11" * 20, "0x" + "22" * 20

    async def fetch(address, chain, limit=50):
        if address == ETH_ADDR:
            return [
                {"hash": "a", "from": ETH_ADDR, "to": peer_ok, "value": 1, "timestamp": "1"},
                {"hash": "b", "from": peer_down, "to": ETH_ADDR, "value": 2, "timestamp": "2"},
            ]
        if address == peer_down:
            raise BlockchainAPIError("rate limited", chain=chain, address=address, rate_limited=True)
        return []

    monkeypatch.setattr(graph, "fetch_transactions", fetch)
    G, hop_map, all_txns = run(graph.build_hop_graph(ETH_ADDR, "eth", max_hops=1))

    assert [f["address"] for f in G.graph["fetch_failures"]] == [peer_down]
    assert G.nodes[peer_down]["fetch_failed"] is True
    assert G.nodes[peer_ok]["fetch_failed"] is False
    stats = graph.serialize_graph(G, graph.compute_node_risks(G, ETH_ADDR), ETH_ADDR)["stats"]
    assert stats["complete"] is False
    assert stats["unfetched_addresses"] == 1


def test_btc_graph_keeps_case_sensitive_node_ids(monkeypatch):
    async def fetch(address, chain, limit=50):
        if address == BTC_LEGACY:
            return [{"hash": "a", "from": BTC_LEGACY, "to": "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy",
                     "value": 1, "timestamp": "1"}]
        return []

    monkeypatch.setattr(graph, "fetch_transactions", fetch)
    G, hop_map, _ = run(graph.build_hop_graph(BTC_LEGACY, "btc", max_hops=1))
    assert set(G.nodes) == {BTC_LEGACY, "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"}
    assert hop_map[BTC_LEGACY] == 0


# --- risk labels -----------------------------------------------------------------

@pytest.mark.parametrize("score,boost,expected_label", [
    (80, 20, "CRITICAL"),   # used to be relabelled HIGH by the dark-web boost
    (52, 60, "CRITICAL"),   # 60 + 52*0.3 = 75.6
    (30, 0, "MEDIUM"),
])
def test_darkweb_floor_never_downgrades_the_label(score, boost, expected_label):
    final, label = apply_darkweb_floor(score, boost)
    assert final >= score
    assert label == expected_label == risk_label_for_score(final)
