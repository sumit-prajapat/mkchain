"""
MKChain — Blockchain Data Fetcher
Fetches transaction data from Etherscan (ETH + Polygon) and BlockCypher (BTC).

Upstream failures raise BlockchainAPIError. Callers must never treat a failed
fetch as an empty history: a wallet that could not be fetched is unknown, not
clean. No transaction data is ever generated locally.
"""

import asyncio
import logging
import os
import re
from datetime import datetime
from typing import Optional

import httpx
from dotenv import load_dotenv

logger = logging.getLogger(__name__)
load_dotenv()

ETHERSCAN_KEY   = os.getenv("ETHERSCAN_API_KEY", "")
BLOCKCYPHER_KEY = os.getenv("BLOCKCYPHER_TOKEN", "")

# Chain configs
CHAIN_CONFIG = {
    "eth":     {"chainid": 1,   "base": "https://api.etherscan.io/v2/api",     "symbol": "ETH",   "decimals": 1e18},
    "polygon": {"chainid": 137, "base": "https://api.etherscan.io/v2/api",     "symbol": "MATIC", "decimals": 1e18},
    "btc":     {"chainid": None,"base": "https://api.blockcypher.com/v1/btc/main", "symbol": "BTC", "decimals": 1e8},
}

# Rate-limited calls are retried after these delays (seconds) before giving up.
RATE_LIMIT_RETRY_DELAYS = (1.0, 2.0)

# Known mixer/tumbler/bridge addresses (public list), stored normalized
KNOWN_MIXERS = {
    # Ethereum Tornado Cash contracts
    "0x722122df12d4e14e13ac3b6895a86e84145b6967",
    "0xd90e2f925da726b50c4ed8d0fb90ad053324f31b",
    "0xd96f2b1c14db8458374d9aca76e26c3950113464",
    "0x4736dcf1b7a3d580672cce6e7c65cd5cc9cfba9d",
    "0x910cbd523d972eb0a6f4cae4618ad62622b39dbf",
    "0xa160cdab225685da1d56aa342ad8841c3b53f291",
    "0x47ce0c6ed5b0ce3d3a51fdb1c52dc66a7c3c2936",
    "0x23773e65ed146a459667f7bc90be37e829796f5b",
    "0x22aaa7720ddd5388a3c0a3333430953c68f1849b",
    "0x03893a7c7463ae47d46bc7f091665f1893656003",
    "0x2717c5e28cf931547b621a5dddb772ab6a35b701",
    "0x58e8dcc13be9780fc42e8723d8ead4cf46943df2",
    "0xd882cfc20f52f2599d84b8e8d58c7fb62cfe344b",
    "0x901bb9583b24d97e995513c6778dc6888ab6870e",
    "0xa7e5d5a720f06526557c513402f2e6b5fa20b008",
    "0x8589427373d6d84e98730d7795d8f6f8731fda16",
    # Bitcoin mixers (Wasabi, JoinMarket coordinators)
    "bc1qs604c7jv6amk4cxqlnvuxv26hv3e48cds4m0ew",
}

# Known exchange hot wallets (lower risk - just flag as exchange)
KNOWN_EXCHANGES = {
    "0x28c6c06298d514db089934071355e5743bf21d60",  # Binance
    "0x21a31ee1afc51d94c2efccaa2092ad1028285549",  # Binance 2
    "0xdfd5293d8e347dfe59e90efd55b2956a1343963d",  # Binance 3
    "0x3f5ce5fbfe3e9af3971dd833d26ba9b5c936f0be",  # Binance old
    "0xa910f92acdaf488fa6ef02174fb86208ad7722ba",  # Coinbase
    "0x71660c4005ba85c37ccec55d0c4493e66fe775d3",  # Coinbase 2
    "0x503828976d22510aad0201ac7ec88293211d23da",  # Coinbase 3
}

# Real wallet addresses with known activity, useful for manual testing
DEMO_WALLETS = {
    "eth": [
        "0x28c6c06298d514db089934071355e5743bf21d60",  # Binance hot wallet (lots of activity)
        "0xdac17f958d2ee523a2206206994597c13d831ec7",  # Tether contract
        "0xa910f92acdaf488fa6ef02174fb86208ad7722ba",  # Coinbase
    ],
    "btc": [
        "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",  # Satoshi's genesis wallet
        "bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh",  # Large holder
    ]
}

_ADDRESS_PATTERNS = {
    "eth":     re.compile(r"^0x[a-f0-9]{40}$"),
    "polygon": re.compile(r"^0x[a-f0-9]{40}$"),
    # Base58 legacy/P2SH (case-sensitive) or lowercase bech32/bech32m
    "btc":     re.compile(r"^[13][a-km-zA-HJ-NP-Z1-9]{25,34}$|^bc1[a-z0-9]{39,59}$"),
}


class BlockchainAPIError(Exception):
    """An upstream explorer call failed; the wallet's history is unknown."""

    def __init__(self, message: str, *, chain: str, address: str = "", rate_limited: bool = False):
        super().__init__(message)
        self.chain = chain
        self.address = address
        self.rate_limited = rate_limited


class _RetryableError(Exception):
    """Internal: rate-limited response that may succeed on retry."""


def normalize_address(address: str, chain: str) -> str:
    """
    Canonical form used for lookups, storage and graph node ids.

    EVM addresses are case-insensitive (lowercased). Bitcoin base58 addresses
    are case-sensitive and kept as-is; bech32 addresses are lowercased.
    """
    address = (address or "").strip()
    if chain == "btc":
        return address.lower() if address.lower().startswith("bc1") else address
    return address.lower()


def validate_address(address: str, chain: str) -> bool:
    pattern = _ADDRESS_PATTERNS.get(chain)
    return bool(pattern and pattern.match(normalize_address(address, chain)))


async def _with_rate_limit_retry(call, *, chain: str, address: str):
    """Run call(); retry rate-limited attempts, then raise BlockchainAPIError."""
    for attempt, delay in enumerate((*RATE_LIMIT_RETRY_DELAYS, None)):
        try:
            return await call()
        except _RetryableError as exc:
            if delay is None:
                raise BlockchainAPIError(
                    f"{chain.upper()} explorer rate limit reached: {exc}",
                    chain=chain, address=address, rate_limited=True,
                ) from exc
            logger.warning(f"Rate limited fetching {chain} {address}; retry {attempt + 1} in {delay}s")
            await asyncio.sleep(delay)
        except httpx.TimeoutException as exc:
            raise BlockchainAPIError(
                f"{chain.upper()} explorer timed out", chain=chain, address=address,
            ) from exc
        except httpx.HTTPError as exc:
            raise BlockchainAPIError(
                f"{chain.upper()} explorer unreachable: {exc}", chain=chain, address=address,
            ) from exc


def _json_or_error(resp: httpx.Response, chain: str, address: str) -> dict:
    try:
        return resp.json()
    except ValueError as exc:
        raise BlockchainAPIError(
            f"{chain.upper()} explorer returned an unreadable response (HTTP {resp.status_code})",
            chain=chain, address=address,
        ) from exc


async def fetch_eth_transactions(address: str, chain: str = "eth", limit: int = 100) -> list:
    """Fetch transactions for an ETH/Polygon address via Etherscan API V2."""
    cfg = CHAIN_CONFIG[chain]
    params = {
        "chainid":   cfg["chainid"],
        "module":    "account",
        "action":    "txlist",
        "address":   address,
        "startblock": 0,
        "endblock":  99999999,
        "page":      1,
        "offset":    limit,
        "sort":      "desc",
        "apikey":    ETHERSCAN_KEY,
    }

    async def call():
        async with httpx.AsyncClient(timeout=30) as client:
            logger.info(f"Fetching {chain} transactions for {address}")
            resp = await client.get(cfg["base"], params=params)
        if resp.status_code == 429:
            raise _RetryableError("HTTP 429")
        if resp.status_code != 200:
            raise BlockchainAPIError(
                f"{chain.upper()} explorer returned HTTP {resp.status_code}", chain=chain, address=address,
            )
        data = _json_or_error(resp, chain, address)
        if data.get("status") == "1":
            return data.get("result") or []

        message = str(data.get("message", ""))
        result = data.get("result")
        if message.lower().startswith("no transactions found"):
            return []
        detail = result if isinstance(result, str) and result else message or "unknown error"
        if "rate limit" in detail.lower():
            raise _RetryableError(detail)
        raise BlockchainAPIError(f"Etherscan error: {detail}", chain=chain, address=address)

    results = await _with_rate_limit_retry(call, chain=chain, address=address)
    logger.info(f"Found {len(results)} transactions for {address}")

    return [
        {
            "hash":       tx["hash"],
            "from":       (tx.get("from") or "").lower(),
            "to":         (tx.get("to") or "").lower(),  # empty for contract creation
            "value":      int(tx["value"]) / cfg["decimals"],
            "timestamp":  str(tx["timeStamp"]),
            "chain":      chain,
            "is_error":   tx.get("isError") == "1",
        }
        for tx in results
    ]


def _unix_timestamp(value: Optional[str]) -> str:
    """BlockCypher ISO-8601 time -> unix seconds string (the format used for ETH)."""
    if not value:
        return ""
    try:
        return str(int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()))
    except ValueError:
        return ""


def _first_address(entry: dict) -> str:
    addresses = entry.get("addresses") or []
    return addresses[0] if addresses else ""


def parse_blockcypher_transactions(txs: list, address: str) -> list:
    """
    Convert BlockCypher full transactions into directed transfers for `address`.

    - Outgoing (address funds an input): one transfer per output to another
      address, valued at that output. Change back to the address is ignored.
    - Incoming: the amount received by the address, attributed to the sending
      input addresses in proportion to their input values. Coinbase receipts
      have an empty sender.
    """
    transfers = []
    for tx in txs:
        inputs = tx.get("inputs") or []
        outputs = tx.get("outputs") or []
        timestamp = _unix_timestamp(tx.get("confirmed") or tx.get("received"))

        def transfer(src, dst, satoshis):
            return {
                "hash":      tx.get("hash", ""),
                "from":      src,
                "to":        dst,
                "value":     satoshis / 1e8,
                "timestamp": timestamp,
                "chain":     "btc",
                "is_error":  False,
            }

        if any(address in (i.get("addresses") or []) for i in inputs):
            for out in outputs:
                recipient = _first_address(out)
                if recipient != address:
                    transfers.append(transfer(address, recipient, out.get("value", 0)))
            continue

        received = sum(o.get("value", 0) for o in outputs if address in (o.get("addresses") or []))
        if received <= 0:
            continue

        senders: dict[str, int] = {}
        for inp in inputs:
            sender = _first_address(inp)
            if sender:
                senders[sender] = senders.get(sender, 0) + inp.get("output_value", 0)

        if not senders:  # coinbase
            transfers.append(transfer("", address, received))
            continue

        total_in = sum(senders.values())
        for sender, value in senders.items():
            share = received * value / total_in if total_in else received / len(senders)
            transfers.append(transfer(sender, address, share))

    return transfers


async def fetch_btc_transactions(address: str, limit: int = 50) -> list:
    """Fetch Bitcoin transactions via BlockCypher."""
    url = f"{CHAIN_CONFIG['btc']['base']}/addrs/{address}/full"
    params = {"limit": min(limit, 50)}
    if BLOCKCYPHER_KEY:
        params["token"] = BLOCKCYPHER_KEY

    async def call():
        async with httpx.AsyncClient(timeout=30) as client:
            logger.info(f"Fetching BTC transactions for {address}")
            resp = await client.get(url, params=params)
        if resp.status_code == 429:
            raise _RetryableError("HTTP 429")
        if resp.status_code != 200:
            detail = ""
            try:
                detail = resp.json().get("error", "")
            except ValueError:
                pass
            raise BlockchainAPIError(
                f"BlockCypher returned HTTP {resp.status_code}" + (f": {detail}" if detail else ""),
                chain="btc", address=address,
            )
        return _json_or_error(resp, "btc", address)

    data = await _with_rate_limit_retry(call, chain="btc", address=address)
    tx_list = data.get("txs") or []
    logger.info(f"Found {len(tx_list)} BTC transactions")
    return parse_blockcypher_transactions(tx_list, address)


async def fetch_wallet_balance(address: str, chain: str) -> dict:
    """Fetch wallet balance and basic info."""
    try:
        if chain == "btc":
            url = f"https://api.blockcypher.com/v1/btc/main/addrs/{address}/balance"
            params = {"token": BLOCKCYPHER_KEY}
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(url, params=params)
                if resp.status_code != 200:
                    logger.warning(f"Failed to fetch BTC balance: status={resp.status_code}")
                    return {"balance": 0, "total_sent": 0, "total_recv": 0, "tx_count": 0}
                data = resp.json()
            return {
                "balance":    data.get("balance", 0) / 1e8,
                "total_sent": data.get("total_sent", 0) / 1e8,
                "total_recv": data.get("total_received", 0) / 1e8,
                "tx_count":   data.get("n_tx", 0),
            }
        else:
            cfg = CHAIN_CONFIG[chain]
            params = {
                "chainid": cfg["chainid"],
                "module":  "account",
                "action":  "balance",
                "address": address,
                "tag":     "latest",
                "apikey":  ETHERSCAN_KEY,
            }
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(cfg["base"], params=params)
                data = resp.json()
            balance = int(data.get("result", 0)) / cfg["decimals"]
            return {"balance": balance, "total_sent": 0, "total_recv": 0, "tx_count": 0}
    except Exception as e:
        logger.error(f"Error fetching balance for {address}: {str(e)}")
        return {"balance": 0, "total_sent": 0, "total_recv": 0, "tx_count": 0}


def classify_address(address: str) -> str:
    """Classify an address as mixer, exchange, or normal wallet."""
    addr = address.lower()
    if addr in KNOWN_MIXERS:
        return "mixer"
    if addr in KNOWN_EXCHANGES:
        return "exchange"
    return "wallet"


def detect_mixer_interaction(txns: list) -> bool:
    """Check if any transaction involves a known mixer."""
    for tx in txns:
        if tx.get("to", "").lower() in KNOWN_MIXERS:
            return True
        if tx.get("from", "").lower() in KNOWN_MIXERS:
            return True
    return False


async def fetch_transactions(address: str, chain: str, limit: int = 100) -> list:
    """
    Unified transaction fetcher for all chains.

    Returns [] only when the explorer confirms the address has no history.
    Raises BlockchainAPIError when the history could not be fetched.
    """
    if chain not in CHAIN_CONFIG:
        raise BlockchainAPIError(f"Unsupported chain: {chain}", chain=chain, address=address)
    address = normalize_address(address, chain)
    logger.info(f"Fetching transactions: address={address}, chain={chain}, limit={limit}")

    if chain == "btc":
        return await fetch_btc_transactions(address, limit)
    return await fetch_eth_transactions(address, chain, limit)
