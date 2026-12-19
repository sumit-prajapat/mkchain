from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from database import get_db
from models import WalletAnalysis, Transaction, GraphNode, GraphEdge
from schemas import AnalyzeRequest, AnalysisResponse, AnalysisSummary
from services.blockchain import BlockchainAPIError, CHAIN_CONFIG, KNOWN_MIXERS, normalize_address, validate_address
from services.graph import build_hop_graph, compute_node_risks, detect_all_patterns, serialize_graph
from services.darkweb import check_darkweb, check_all_addresses, get_risk_boost
from ml.risk_scorer import apply_darkweb_floor, ml_risk_score, get_risk_explanation
from services.ai_summary import generate_ai_summary
from services.usage_tracker import get_usage_tracker
from datetime import datetime, timedelta
from typing import List
import os
import uuid
import logging

logger = logging.getLogger(__name__)

router = APIRouter()


def _cache_ttl() -> timedelta:
    """How long a stored analysis is reused before the wallet is re-fetched."""
    return timedelta(hours=float(os.getenv("ANALYSIS_CACHE_TTL_HOURS", "24")))


def blockchain_error_to_http(exc: BlockchainAPIError) -> HTTPException:
    """Upstream explorer failures: the wallet is unknown, so nothing is scored or stored."""
    if exc.rate_limited:
        return HTTPException(
            status_code=503,
            detail=f"{exc} Nothing was saved; try again in a minute.",
            headers={"Retry-After": "60"},
        )
    return HTTPException(status_code=502, detail=f"Blockchain API error: {exc}. Nothing was saved.")


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze_wallet(req: AnalyzeRequest, request: Request, db: Session = Depends(get_db)):
    """
    Full forensic analysis pipeline:
    1. Fetch transactions
    2. Build multi-hop graph (up to 3 hops)
    3. Detect patterns (mixer, peel chain, velocity, structuring...)
    4. Check dark web / OFAC database
    5. Score risk 0-100 with explainability
    6. Store to DB and return
    
    Multi-tenant: Filters by organization_id from JWT token.
    """
    # Extract organization_id and user_id from request.state (set by auth middleware)
    org_id = request.state.organization_id
    user_id = request.state.user_id
    
    if not org_id or not user_id:
        raise HTTPException(status_code=403, detail="No organization selected. Create or join an organization first.")
    
    chain   = req.chain.lower()
    if chain not in CHAIN_CONFIG:
        raise HTTPException(status_code=400, detail=f"Unsupported chain: {req.chain}")
    address = normalize_address(req.address, chain)   # BTC base58 keeps its case
    hops    = max(1, min(req.hops, 3))   # clamp 1-3

    if not validate_address(address, chain):
        raise HTTPException(status_code=400, detail=f"Invalid {chain.upper()} address format")

    # ── Return a recent cached result if one exists (filtered by organization) ─
    existing = db.query(WalletAnalysis).filter(
        WalletAnalysis.address == address,
        WalletAnalysis.chain   == chain,
        WalletAnalysis.org_id  == uuid.UUID(org_id),
        WalletAnalysis.created_at >= datetime.utcnow() - _cache_ttl(),
    ).order_by(WalletAnalysis.created_at.desc()).first()

    if existing:
        graph_nodes = db.query(GraphNode).filter(GraphNode.analysis_id == existing.id).all()
        graph_edges = db.query(GraphEdge).filter(GraphEdge.analysis_id == existing.id).all()
        graph = {
            "nodes": [{"id": n.node_id, "label": n.label, "node_type": n.node_type,
                       "is_root": n.node_id == address, "risk_score": n.risk_score,
                       "hop": 0, "chain": n.chain, "tx_count": 0,
                       "x": 0, "y": 0, "z": 0} for n in graph_nodes],
            "edges": [{"source": e.source, "target": e.target, "value": e.value,
                       "tx_count": 1, "edge_type": e.edge_type, "tx_hash": e.tx_hash,
                       "timestamp": e.timestamp} for e in graph_edges],
            "stats": {"total_nodes": len(graph_nodes), "total_edges": len(graph_edges),
                      "mixer_nodes": 0, "exchange_nodes": 0, "max_hops": hops, "density": 0},
        }
        risk_exp = get_risk_explanation(existing.risk_score, existing.flags or [], [], chain)
        
        # Track usage for cached analysis (non-blocking)
        try:
            usage_tracker = get_usage_tracker(db)
            await usage_tracker.increment_usage(
                org_id=uuid.UUID(org_id),
                metric_type="analysis",
                amount=1.0
            )
        except Exception as e:
            # Log error but don't fail the request
            logger.warning(f"Failed to track usage for cached analysis (org: {org_id}): {e}")
        
        return _build_response(existing, graph, risk_exp["factors"], [], existing.created_at)

    # ── Build multi-hop graph ────────────────────────────────────────────────
    try:
        G, hop_map, all_txns = await build_hop_graph(address, chain, max_hops=hops)
    except BlockchainAPIError as e:
        raise blockchain_error_to_http(e)

    root_txns = all_txns.get(address, [])

    # ── Detect patterns ──────────────────────────────────────────────────────
    flags = detect_all_patterns(G, address, root_txns, hop_map)

    # ── Dark web / OFAC check ────────────────────────────────────────────────
    all_addresses = list(set(
        [address] +
        [tx.get("to","")   for tx in root_txns] +
        [tx.get("from","") for tx in root_txns]
    ))
    darkweb_hits = check_all_addresses(all_addresses)
    if darkweb_hits or check_darkweb(address)["is_known_bad"]:
        if "darkweb_match" not in flags:
            flags.append("darkweb_match")

    # ── Risk scoring ─────────────────────────────────────────────────────────
    node_risks  = compute_node_risks(G, address)
    graph_data  = serialize_graph(G, node_risks, address)
    risk_score, risk_label, probabilities = ml_risk_score(root_txns, flags, graph_data)

    # ── Darkweb risk floor — if OFAC/darkweb match, score can't be below boost ──
    risk_score, risk_label = apply_darkweb_floor(risk_score, get_risk_boost(darkweb_hits))

    risk_exp = get_risk_explanation(risk_score, flags, root_txns, chain, probabilities)

    # ── Timeline + volume ────────────────────────────────────────────────────
    ts = sorted([tx.get("timestamp","") for tx in root_txns if tx.get("timestamp")])
    total_volume = sum(tx.get("value",0) for tx in root_txns)

    # ── Persist to DB (with organization context) ────────────────────────────
    analysis = WalletAnalysis(
        org_id       = uuid.UUID(org_id),
        user_id      = uuid.UUID(user_id),
        address      = address,
        chain        = chain,
        risk_score   = risk_score,
        risk_label   = risk_label,
        total_txns   = len(root_txns),
        total_volume = total_volume,
        first_seen   = ts[0]  if ts else None,
        last_seen    = ts[-1] if ts else None,
        flags        = flags,
        ai_summary   = generate_ai_summary(
            address      = address,
            chain        = chain,
            risk_score   = risk_score,
            risk_label   = risk_label,
            flags        = flags,
            total_txns   = len(root_txns),
            total_volume = total_volume,
            darkweb_hits = darkweb_hits,
            graph_stats  = graph_data.get("stats", {}),
        ),
    )
    db.add(analysis)
    db.flush()

    for node in graph_data["nodes"]:
        db.add(GraphNode(analysis_id=analysis.id, node_id=node["id"],
                         label=node["label"], node_type=node["node_type"],
                         risk_score=node["risk_score"], chain=node["chain"]))

    for edge in graph_data["edges"]:
        db.add(GraphEdge(analysis_id=analysis.id, source=edge["source"],
                         target=edge["target"], value=edge["value"],
                         tx_hash=edge["tx_hash"], timestamp=edge["timestamp"],
                         edge_type=edge["edge_type"]))

    for tx in root_txns[:50]:
        db.add(Transaction(
            analysis_id  = analysis.id,
            tx_hash      = tx.get("hash",""),
            chain        = chain,
            from_address = tx.get("from",""),
            to_address   = tx.get("to",""),
            value        = tx.get("value",0),
            timestamp    = tx.get("timestamp",""),
            is_mixer     = tx.get("to","").lower() in KNOWN_MIXERS,
            is_darkweb   = any(h["address"].lower() in (tx.get("to","").lower(), tx.get("from","").lower())
                               for h in darkweb_hits),
        ))

    db.commit()
    db.refresh(analysis)

    # Track usage for new analysis (non-blocking)
    try:
        usage_tracker = get_usage_tracker(db)
        await usage_tracker.increment_usage(
            org_id=uuid.UUID(org_id),
            metric_type="analysis",
            amount=1.0
        )
    except Exception as e:
        # Log error but don't fail the request
        logger.warning(f"Failed to track usage for new analysis (org: {org_id}): {e}")

    return _build_response(analysis, graph_data, risk_exp["factors"], darkweb_hits, analysis.created_at)


def _build_response(analysis, graph, risk_factors, darkweb_hits, created_at):
    return AnalysisResponse(
        id           = analysis.id,
        address      = analysis.address,
        chain        = analysis.chain,
        risk_score   = analysis.risk_score,
        risk_label   = analysis.risk_label,
        total_txns   = analysis.total_txns,
        total_volume = analysis.total_volume,
        first_seen   = analysis.first_seen,
        last_seen    = analysis.last_seen,
        flags        = analysis.flags or [],
        ai_summary   = analysis.ai_summary,
        graph        = graph,
        risk_factors = risk_factors,
        darkweb_hits = darkweb_hits,
        created_at   = created_at,
    )


@router.get("/analyses", response_model=List[AnalysisSummary])
async def list_analyses(request: Request, limit: int = 20, db: Session = Depends(get_db)):
    """
    List recent analyses for the current organization.
    
    Multi-tenant: Filters by organization_id from JWT token.
    """
    org_id = request.state.organization_id
    
    if not org_id:
        raise HTTPException(status_code=403, detail="No organization selected. Create or join an organization first.")
    
    # Track API call usage (non-blocking)
    try:
        usage_tracker = get_usage_tracker(db)
        await usage_tracker.increment_usage(
            org_id=uuid.UUID(org_id),
            metric_type="api_call",
            amount=1.0
        )
    except Exception as e:
        logger.warning(f"Failed to track API usage (org: {org_id}): {e}")
    
    return db.query(WalletAnalysis).filter(
        WalletAnalysis.org_id == uuid.UUID(org_id)
    ).order_by(WalletAnalysis.created_at.desc()).limit(limit).all()


@router.get("/analyses/{analysis_id}", response_model=AnalysisResponse)
async def get_analysis(analysis_id: int, request: Request, db: Session = Depends(get_db)):
    """
    Get specific analysis details by ID.
    
    Multi-tenant: Ensures the analysis belongs to the current organization.
    """
    org_id = request.state.organization_id
    
    if not org_id:
        raise HTTPException(status_code=403, detail="No organization selected. Create or join an organization first.")
    
    # Track API call usage (non-blocking)
    try:
        usage_tracker = get_usage_tracker(db)
        await usage_tracker.increment_usage(
            org_id=uuid.UUID(org_id),
            metric_type="api_call",
            amount=1.0
        )
    except Exception as e:
        logger.warning(f"Failed to track API usage (org: {org_id}): {e}")
    
    analysis = db.query(WalletAnalysis).filter(
        WalletAnalysis.id == analysis_id,
        WalletAnalysis.org_id == uuid.UUID(org_id)
    ).first()
    
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")

    graph_nodes = db.query(GraphNode).filter(GraphNode.analysis_id == analysis_id).all()
    graph_edges = db.query(GraphEdge).filter(GraphEdge.analysis_id == analysis_id).all()
    graph = {
        "nodes": [{"id": n.node_id, "label": n.label, "node_type": n.node_type,
                   "is_root": n.node_id == analysis.address, "risk_score": n.risk_score,
                   "hop": 0, "chain": n.chain, "tx_count": 0, "x": 0, "y": 0, "z": 0}
                  for n in graph_nodes],
        "edges": [{"source": e.source, "target": e.target, "value": e.value,
                   "tx_count": 1, "edge_type": e.edge_type, "tx_hash": e.tx_hash,
                   "timestamp": e.timestamp} for e in graph_edges],
        "stats": {"total_nodes": len(graph_nodes), "total_edges": len(graph_edges),
                  "mixer_nodes": 0, "exchange_nodes": 0, "max_hops": 2, "density": 0},
    }
    risk_exp = get_risk_explanation(analysis.risk_score, analysis.flags or [], [], analysis.chain)
    return _build_response(analysis, graph, risk_exp["factors"], [], analysis.created_at)


@router.delete("/analyses/{analysis_id}")
async def delete_analysis(analysis_id: int, request: Request, db: Session = Depends(get_db)):
    """
    Delete an analysis by ID.
    
    Multi-tenant: Ensures the analysis belongs to the current organization.
    """
    org_id = request.state.organization_id
    
    if not org_id:
        raise HTTPException(status_code=403, detail="No organization selected. Create or join an organization first.")
    
    # Track API call usage (non-blocking)
    try:
        usage_tracker = get_usage_tracker(db)
        await usage_tracker.increment_usage(
            org_id=uuid.UUID(org_id),
            metric_type="api_call",
            amount=1.0
        )
    except Exception as e:
        logger.warning(f"Failed to track API usage (org: {org_id}): {e}")
    
    analysis = db.query(WalletAnalysis).filter(
        WalletAnalysis.id == analysis_id,
        WalletAnalysis.org_id == uuid.UUID(org_id)
    ).first()
    
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    
    db.delete(analysis)
    db.commit()
    return {"message": "Deleted successfully"}
