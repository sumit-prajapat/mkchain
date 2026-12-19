"""
services/alert_monitor.py: checks watched addresses for new transactions and
records alerts.

Used by the "check now" endpoint and by the periodic background job. The live
stream endpoint only reads alerts that are already stored; it never calls the
block explorers itself.
"""
import asyncio
import logging
import os
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from models import Alert, WalletAnalysis, WatchedAddress
from services.blockchain import KNOWN_MIXERS, BlockchainAPIError, fetch_transactions, normalize_address
from services.darkweb import check_darkweb

logger = logging.getLogger(__name__)

# How many recent transactions to look at on each check.
CHECK_TX_LIMIT = 25
# At most this many alerts are written for one wallet in one check.
MAX_ALERTS_PER_CHECK = 5
# Explorers index blocks with some delay, so on a wallet's first check (or while
# it has no history yet) transactions slightly older than the cutoff still count.
INDEXING_SLACK = timedelta(minutes=15)
# Pause between wallets in the background job, to stay under explorer rate limits.
DELAY_BETWEEN_WALLETS_SECONDS = 0.5


def check_interval_minutes() -> int:
    """Minutes between background checks. 0 or less disables the job."""
    try:
        return int(os.getenv("ALERT_CHECK_INTERVAL_MINUTES", "5"))
    except ValueError:
        return 5


def _tx_time(tx: dict) -> Optional[datetime]:
    try:
        return datetime.utcfromtimestamp(int(tx.get("timestamp")))
    except (TypeError, ValueError, OverflowError):
        return None


def _group_by_hash(txns: list) -> list[dict]:
    """
    Collapse rows that belong to the same transaction (a Bitcoin transaction is
    split into one row per output), keeping the newest-first order.
    """
    grouped: dict[str, dict] = {}
    for tx in txns:
        tx_hash = tx.get("hash") or ""
        if not tx_hash:
            continue
        entry = grouped.get(tx_hash)
        if entry is None:
            entry = grouped[tx_hash] = {"hash": tx_hash, "rows": [], "value": 0.0, "time": _tx_time(tx)}
        entry["rows"].append(tx)
        try:
            entry["value"] += float(tx.get("value") or 0)
        except (TypeError, ValueError):
            pass
    return list(grouped.values())


def _counterparties(rows: list, own_address: str, chain: str) -> list[str]:
    """The addresses on the other side of these rows, excluding the watched wallet."""
    found = []
    for tx in rows:
        for key in ("from", "to"):
            raw = tx.get(key) or ""
            if not raw:
                continue
            addr = normalize_address(raw, chain)
            if addr != own_address and addr not in found:
                found.append(addr)
    return found


def _known_risky_counterparty(db: Session, watch: WatchedAddress, counterparties: list[str]) -> Optional[WalletAnalysis]:
    """An earlier analysis in this organization that scored a counterparty at or above the watch threshold."""
    threshold = watch.alert_threshold or 0
    if threshold <= 0 or not counterparties:
        return None
    return (
        db.query(WalletAnalysis)
        .filter(
            WalletAnalysis.org_id == watch.org_id,
            WalletAnalysis.chain == watch.chain,
            WalletAnalysis.address.in_(counterparties),
            WalletAnalysis.risk_score >= threshold,
        )
        .order_by(WalletAnalysis.risk_score.desc())
        .first()
    )


def _classify(db: Session, watch: WatchedAddress, tx: dict) -> tuple[str, str]:
    """Pick the alert type and message for one new transaction."""
    unit = watch.chain.upper()
    counterparties = _counterparties(tx["rows"], watch.address, watch.chain)

    for addr in counterparties:
        dw = check_darkweb(addr)
        if dw.get("is_known_bad"):
            return "darkweb", (
                f"Transaction with known bad address {addr}: "
                f"{dw.get('label', 'Unknown')} ({dw.get('category', '')})"
            )

    for addr in counterparties:
        if addr.lower() in KNOWN_MIXERS:
            return "mixer", f"Transaction with known mixer {addr}"

    risky = _known_risky_counterparty(db, watch, counterparties)
    if risky is not None:
        return "high_risk", (
            f"Transaction with {risky.address}, previously scored "
            f"{risky.risk_score:.0f}/100 (alert threshold {watch.alert_threshold:.0f})"
        )

    direction = "Outgoing" if any(normalize_address(r.get("from") or "", watch.chain) == watch.address for r in tx["rows"]) else "Incoming"
    return "new_tx", f"{direction} transaction: {tx['value']:.6f} {unit}"


async def check_watched_address(watch: WatchedAddress, db: Session) -> int:
    """
    Look for transactions newer than the last one seen and add an Alert for each
    (up to MAX_ALERTS_PER_CHECK). Returns how many alerts were added.

    The caller commits. Raises BlockchainAPIError when the explorer can't be
    reached, so a failed check is never mistaken for "no new activity".
    """
    previous_check = watch.last_checked or watch.created_at or datetime.utcnow()
    txns = await fetch_transactions(watch.address, watch.chain, limit=CHECK_TX_LIMIT)
    now = datetime.utcnow()
    grouped = _group_by_hash(txns)

    if watch.last_tx_hash:
        new = []
        for tx in grouped:
            if tx["hash"] == watch.last_tx_hash:
                break
            new.append(tx)
    else:
        # Never seen a transaction for this wallet: only what happened since
        # the previous check (or since it was added) is new. Older history is
        # the baseline, not an alert.
        cutoff = previous_check - INDEXING_SLACK
        new = [tx for tx in grouped if tx["time"] is not None and tx["time"] >= cutoff]

    created = 0
    for tx in new[:MAX_ALERTS_PER_CHECK]:
        alert_type, message = _classify(db, watch, tx)
        db.add(Alert(
            org_id=watch.org_id,
            watched_id=watch.id,
            address=watch.address,
            chain=watch.chain,
            tx_hash=tx["hash"],
            value=tx["value"],
            alert_type=alert_type,
            message=message,
        ))
        created += 1

    if len(new) > MAX_ALERTS_PER_CHECK:
        logger.info(
            "Watch %s had %d new transactions; alerted on the newest %d",
            watch.id, len(new), MAX_ALERTS_PER_CHECK,
        )

    if grouped:
        watch.last_tx_hash = grouped[0]["hash"]
    watch.last_checked = now
    return created


async def check_all_watched_addresses(db: Session) -> dict:
    """Check every active watch. One wallet failing doesn't stop the others."""
    watches = db.query(WatchedAddress).filter(WatchedAddress.is_active == True).all()  # noqa: E712
    summary = {"checked": 0, "failed": 0, "alerts": 0}
    for i, watch in enumerate(watches):
        if i:
            await asyncio.sleep(DELAY_BETWEEN_WALLETS_SECONDS)
        try:
            summary["alerts"] += await check_watched_address(watch, db)
            db.commit()
            summary["checked"] += 1
        except BlockchainAPIError as exc:
            db.rollback()
            summary["failed"] += 1
            logger.warning("Alert check failed for watch %s (%s): %s", watch.id, watch.chain, exc)
        except Exception:
            db.rollback()
            summary["failed"] += 1
            logger.exception("Alert check crashed for watch %s", watch.id)
    return summary
