"""Router thống kê PDR mạng và RTT ping."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..deps import CurrentUser, current_user, get_db
from ..services.stats import compute_network_stats, compute_ping_stats

router = APIRouter(prefix="/api/v1/stats", tags=["stats"])


@router.get("/network")
def network_stats(
    from_ms: Optional[int] = Query(default=None),
    to_ms: Optional[int] = Query(default=None),
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_network_stats(db, from_ms_val=from_ms, to_ms_val=to_ms)


@router.get("/pings")
def ping_stats(
    node_id: Optional[int] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_ping_stats(db, node_id=node_id, limit=limit)
