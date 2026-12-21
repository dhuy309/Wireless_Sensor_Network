"""Router đọc luồng bản tin nhiệt độ toàn mạng (cursor pagination)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import CurrentUser, current_user, get_db
from ..models import Reading
from ..serializers import reading_dict
from ..timeutil import from_ms

router = APIRouter(prefix="/api/v1/readings", tags=["readings"])


@router.get("")
def list_readings(
    limit: int = Query(default=50, ge=1, le=500),
    before_id: Optional[int] = Query(default=None),
    node_id: Optional[int] = Query(default=None),
    from_ms_q: Optional[int] = Query(default=None, alias="from_ms"),
    to_ms_q: Optional[int] = Query(default=None, alias="to_ms"),
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = select(Reading)
    if node_id is not None:
        q = q.where(Reading.node_id == node_id)
    if before_id is not None:
        q = q.where(Reading.id < before_id)
    if from_ms_q is not None:
        q = q.where(Reading.gw_rx_at >= from_ms(from_ms_q))
    if to_ms_q is not None:
        q = q.where(Reading.gw_rx_at <= from_ms(to_ms_q))
    q = q.order_by(Reading.id.desc()).limit(limit + 1)

    rows = db.execute(q).scalars().all()
    has_more = len(rows) > limit
    page = rows[:limit]
    next_before_id = page[-1].id if (has_more and page) else None
    return {
        "items": [reading_dict(r) for r in page],
        "next_before_id": next_before_id,
    }
