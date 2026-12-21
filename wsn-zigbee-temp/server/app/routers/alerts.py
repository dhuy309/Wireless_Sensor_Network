"""Router cảnh báo: danh sách theo cursor pagination (open/all/closed) và xác nhận (ack)."""
from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import CurrentUser, current_user, get_db, require_admin
from ..models import Alert
from ..serializers import alert_dict
from ..services.live_hub import hub, state_lock
from ..timeutil import utcnow

router = APIRouter(prefix="/api/v1/alerts", tags=["alerts"])


@router.get("")
def list_alerts(
    state: Literal["open", "all", "closed"] = Query(default="open"),
    limit: int = Query(default=50, ge=1, le=500),
    before_id: Optional[int] = Query(default=None),
    node_id: Optional[int] = Query(default=None),
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = select(Alert)
    if state in ("open", "closed"):
        q = q.where(Alert.state == state)
    if node_id is not None:
        q = q.where(Alert.node_id == node_id)
    if before_id is not None:
        q = q.where(Alert.id < before_id)
    q = q.order_by(Alert.id.desc()).limit(limit + 1)

    rows = db.execute(q).scalars().all()
    has_more = len(rows) > limit
    page = rows[:limit]
    next_before_id = page[-1].id if (has_more and page) else None
    return {
        "items": [alert_dict(a) for a in page],
        "next_before_id": next_before_id,
    }


@router.post("/{alert_id}/ack")
def ack_alert(
    alert_id: int,
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    with state_lock:
        a = db.get(Alert, alert_id)
        if a is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy alert {alert_id}")
        a.acked = True
        a.acked_by = user.username
        a.acked_at = utcnow()
        db.commit()
        payload = alert_dict(a)
    hub.publish("alert", payload)
    return payload
