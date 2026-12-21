"""Router sự kiện mạng (cursor pagination)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import CurrentUser, current_user, get_db
from ..models import Event
from ..serializers import event_dict

router = APIRouter(prefix="/api/v1/events", tags=["events"])


@router.get("")
def list_events(
    limit: int = Query(default=50, ge=1, le=500),
    before_id: Optional[int] = Query(default=None),
    node_id: Optional[int] = Query(default=None),
    type_: Optional[str] = Query(default=None, alias="type"),
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = select(Event)
    if node_id is not None:
        q = q.where(Event.node_id == node_id)
    if type_:
        q = q.where(Event.type == type_)
    if before_id is not None:
        q = q.where(Event.id < before_id)
    q = q.order_by(Event.id.desc()).limit(limit + 1)

    rows = db.execute(q).scalars().all()
    has_more = len(rows) > limit
    page = rows[:limit]
    next_before_id = page[-1].id if (has_more and page) else None
    return {
        "items": [event_dict(e) for e in page],
        "next_before_id": next_before_id,
    }
