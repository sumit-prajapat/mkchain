"""
routes/alerts.py: wallet watch list, alert feed and live alert stream.

New transactions are found by services.alert_monitor, either from the periodic
background job or from POST /alerts/check-now/{id}. The stream endpoint only
pushes alerts that are already stored, so open browser tabs never call the
block explorers themselves.
"""
import asyncio
import json
import uuid
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

import database
from database import get_db
from models import WatchedAddress, Alert
from services.alert_monitor import check_watched_address
from services.blockchain import CHAIN_CONFIG, BlockchainAPIError, normalize_address, validate_address
from services.usage_tracker import get_usage_tracker
from routes.analysis import blockchain_error_to_http

router = APIRouter()
logger = logging.getLogger(__name__)

NO_ORG_DETAIL = "No organization selected. Create or join an organization first."

# The stream looks for new stored alerts this often...
STREAM_POLL_SECONDS = 5.0
# ...and sends a comment line at least this often so proxies keep it open.
STREAM_KEEPALIVE_SECONDS = 25.0


class WatchRequest(BaseModel):
    address:         str
    chain:           str = "eth"
    label:           str = ""
    alert_threshold: float = Field(50.0, ge=0, le=100)


class MarkReadRequest(BaseModel):
    alert_ids: list[int]


def _org_uuid(request: Request) -> uuid.UUID:
    org_id = getattr(request.state, "organization_id", None)
    if not org_id:
        raise HTTPException(status_code=403, detail=NO_ORG_DETAIL)
    return org_id if isinstance(org_id, uuid.UUID) else uuid.UUID(str(org_id))


async def _track_api_call(db: Session, org_id: uuid.UUID) -> None:
    """Count the request against the plan (never blocks the request)."""
    try:
        await get_usage_tracker(db).increment_usage(org_id=org_id, metric_type="api_call", amount=1.0)
    except Exception as e:
        logger.warning(f"Failed to track API usage (org: {org_id}): {e}")


def _iso(dt: Optional[datetime]) -> Optional[str]:
    """Stored times are naive UTC; mark them as UTC for the browser."""
    return dt.isoformat() + "Z" if dt else None


def _alert_dict(a: Alert) -> dict:
    return {
        "id":         a.id,
        "watched_id": a.watched_id,
        "address":    a.address,
        "chain":      a.chain,
        "tx_hash":    a.tx_hash,
        "value":      a.value,
        "alert_type": a.alert_type,
        "message":    a.message,
        "is_read":    bool(a.is_read),
        "created_at": _iso(a.created_at),
    }


# ── CRUD ─────────────────────────────────────────────────────────────────────

@router.post("/alerts/watch")
async def add_watch(req: WatchRequest, request: Request, db: Session = Depends(get_db)):
    """Add a wallet to the organization's watch list (or re-activate it)."""
    org_id = _org_uuid(request)
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=403, detail=NO_ORG_DETAIL)

    if req.chain not in CHAIN_CONFIG:
        raise HTTPException(status_code=400, detail=f"Unsupported chain: {req.chain}")
    address = normalize_address(req.address, req.chain)
    if not validate_address(address, req.chain):
        raise HTTPException(status_code=400, detail=f"Invalid {req.chain.upper()} address")

    await _track_api_call(db, org_id)

    existing = db.query(WatchedAddress).filter(
        WatchedAddress.address == address,
        WatchedAddress.chain   == req.chain,
        WatchedAddress.org_id  == org_id,
    ).first()
    if existing:
        if not existing.is_active:
            # Start over: whatever happened while it was unwatched is history.
            existing.last_tx_hash = ""
            existing.last_checked = datetime.utcnow()
        existing.is_active       = True
        existing.alert_threshold = req.alert_threshold
        existing.label           = req.label or existing.label
        db.commit()
        return {"message": "Watch updated", "id": existing.id}

    watch = WatchedAddress(
        org_id          = org_id,
        user_id         = uuid.UUID(str(user_id)),
        address         = address,
        chain           = req.chain,
        label           = req.label,
        alert_threshold = req.alert_threshold,
        last_checked    = datetime.utcnow(),
    )
    db.add(watch)
    db.commit()
    db.refresh(watch)
    return {"message": "Now watching", "id": watch.id}


@router.get("/alerts/watched")
async def list_watched(request: Request, db: Session = Depends(get_db)):
    """List the organization's active watches."""
    org_id = _org_uuid(request)
    await _track_api_call(db, org_id)

    watches = db.query(WatchedAddress).filter(
        WatchedAddress.is_active == True,  # noqa: E712
        WatchedAddress.org_id == org_id,
    ).order_by(WatchedAddress.created_at.desc()).all()
    return [
        {
            "id":               w.id,
            "address":          w.address,
            "chain":            w.chain,
            "label":            w.label,
            "alert_threshold":  w.alert_threshold,
            "last_checked":     _iso(w.last_checked),
            "created_at":       _iso(w.created_at),
            "alert_count":      len(w.alerts),
            "unread_count":     len([a for a in w.alerts if not a.is_read]),
        }
        for w in watches
    ]


@router.delete("/alerts/watch/{watch_id}")
async def remove_watch(watch_id: int, request: Request, db: Session = Depends(get_db)):
    """Stop watching a wallet. Its past alerts are kept."""
    org_id = _org_uuid(request)
    await _track_api_call(db, org_id)

    watch = db.query(WatchedAddress).filter(
        WatchedAddress.id == watch_id,
        WatchedAddress.org_id == org_id,
    ).first()
    if not watch:
        raise HTTPException(404, "Watch not found")
    watch.is_active = False
    db.commit()
    return {"message": "Removed from watch list"}


@router.get("/alerts/feed")
async def get_alerts(request: Request, limit: int = 50, db: Session = Depends(get_db)):
    """Most recent alerts for the organization."""
    org_id = _org_uuid(request)
    await _track_api_call(db, org_id)

    limit = max(1, min(limit, 200))
    alerts = db.query(Alert).filter(Alert.org_id == org_id).order_by(Alert.id.desc()).limit(limit).all()
    return [_alert_dict(a) for a in alerts]


@router.post("/alerts/read")
async def mark_read(request: Request, req: MarkReadRequest, db: Session = Depends(get_db)):
    """Mark alerts as read. Ids from other organizations are ignored."""
    org_id = _org_uuid(request)
    await _track_api_call(db, org_id)

    if not req.alert_ids:
        return {"message": "Marked 0 as read", "updated": 0}
    updated = db.query(Alert).filter(
        Alert.id.in_(req.alert_ids),
        Alert.org_id == org_id,
    ).update({"is_read": True}, synchronize_session=False)
    db.commit()
    return {"message": f"Marked {updated} as read", "updated": updated}


@router.post("/alerts/check-now/{watch_id}")
async def check_now(watch_id: int, request: Request, db: Session = Depends(get_db)):
    """Check one watched wallet for new transactions right away."""
    org_id = _org_uuid(request)

    watch = db.query(WatchedAddress).filter(
        WatchedAddress.id == watch_id,
        WatchedAddress.is_active == True,  # noqa: E712
        WatchedAddress.org_id == org_id,
    ).first()
    if not watch:
        raise HTTPException(404, "Watch not found")

    try:
        new_alerts = await check_watched_address(watch, db)
    except BlockchainAPIError as exc:
        db.rollback()
        raise blockchain_error_to_http(exc)
    db.commit()
    return {"new_alerts": new_alerts, "checked_at": _iso(watch.last_checked)}


# ── Live stream (server-sent events) ─────────────────────────────────────────

def _latest_alert_id(org_id: uuid.UUID) -> int:
    with database.SessionLocal() as db:
        return db.query(func.max(Alert.id)).filter(Alert.org_id == org_id).scalar() or 0


def _alerts_after(org_id: uuid.UUID, after_id: int) -> list[dict]:
    with database.SessionLocal() as db:
        rows = (
            db.query(Alert)
            .filter(Alert.org_id == org_id, Alert.id > after_id)
            .order_by(Alert.id.asc())
            .limit(100)
            .all()
        )
        return [_alert_dict(a) for a in rows]


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@router.get("/alerts/stream")
async def alert_stream(request: Request, after_id: Optional[int] = None):
    """
    Server-sent events: one `{"type": "alert", ...}` frame per alert stored
    after the stream opened (or after `after_id`, when reconnecting).
    Keep-alives are SSE comment lines, which clients ignore.
    """
    org_id = _org_uuid(request)
    last_id = after_id if after_id is not None else await run_in_threadpool(_latest_alert_id, org_id)

    async def event_generator():
        nonlocal last_id
        yield "retry: 5000\n" + _sse({"type": "connected", "last_id": last_id})
        quiet = 0.0
        while not await request.is_disconnected():
            await asyncio.sleep(STREAM_POLL_SECONDS)
            try:
                alerts = await run_in_threadpool(_alerts_after, org_id, last_id)
            except Exception:
                logger.exception("Alert stream query failed (org %s)", org_id)
                alerts = []
            for alert in alerts:
                last_id = alert["id"]
                yield _sse({"type": "alert", **alert})
            quiet = 0.0 if alerts else quiet + STREAM_POLL_SECONDS
            if quiet >= STREAM_KEEPALIVE_SECONDS:
                quiet = 0.0
                yield ": keep-alive\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
