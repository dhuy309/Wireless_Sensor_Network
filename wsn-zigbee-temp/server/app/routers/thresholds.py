"""Router quản lý ngưỡng cảnh báo nhiệt độ (mặc định chung + riêng từng node)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..deps import CurrentUser, current_user, get_db, require_admin
from ..models import Node, Threshold
from ..schemas import ThresholdIn, ThresholdsPut
from ..services import command_queue
from ..services.live_hub import Notifier, state_lock
from ..timeutil import to_ms, utcnow

router = APIRouter(prefix="/api/v1/thresholds", tags=["thresholds"])


def _th_dict(t: Threshold) -> dict[str, Any]:
    return {
        "id": t.id,
        "node_id": t.node_id,
        "high_c": round(float(t.high_c), 2),
        "low_c": round(float(t.low_c), 2),
        "updated_ms": to_ms(t.updated_at),
        "updated_by": t.updated_by,
    }


def _list_payload(db: Session) -> dict[str, Any]:
    rows = db.execute(select(Threshold)).scalars().all()
    rows.sort(key=lambda r: (0 if r.node_id is None else 1, r.node_id or 0))
    common = next((r for r in rows if r.node_id is None), None)
    default_obj = (
        _th_dict(common)
        if common is not None
        else {
            "id": None,
            "node_id": None,
            "high_c": settings.default_high_c,
            "low_c": settings.default_low_c,
            "updated_ms": None,
            "updated_by": None,
        }
    )
    return {
        "default": default_obj,
        "items": [_th_dict(r) for r in rows],
    }


@router.get("")
def get_thresholds(
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _list_payload(db)


@router.put("")
def put_thresholds(
    body: ThresholdsPut,
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    entries: list[ThresholdIn] = []
    if body.items:
        entries = list(body.items)
    elif body.high_c is not None and body.low_c is not None:
        try:
            entries = [ThresholdIn(node_id=body.node_id, high_c=body.high_c, low_c=body.low_c)]
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cần truyền (high_c, low_c) hoặc danh sách items",
        )

    now = utcnow()
    ctx = Notifier()
    created_cmds: list[int] = []
    with state_lock:
        for item in entries:
            q = (
                select(Threshold).where(Threshold.node_id.is_(None))
                if item.node_id is None
                else select(Threshold).where(Threshold.node_id == item.node_id)
            )
            row = db.execute(q.limit(1)).scalar_one_or_none()
            if row is None:
                row = Threshold(
                    node_id=item.node_id,
                    high_c=item.high_c,
                    low_c=item.low_c,
                    updated_at=now,
                    updated_by=user.username,
                )
                db.add(row)
            else:
                row.high_c = item.high_c
                row.low_c = item.low_c
                row.updated_at = now
                row.updated_by = user.username
            db.flush()

            if body.push_to_nodes:
                params = {"alert_high_c": item.high_c, "alert_low_c": item.low_c}
                if item.node_id is not None:
                    cmd = command_queue.create_command(
                        db, ctx, "set_config", item.node_id, params, user.username, now
                    )
                    created_cmds.append(cmd.id)
                else:
                    override_nids = set(
                        db.execute(
                            select(Threshold.node_id).where(Threshold.node_id.is_not(None))
                        ).scalars().all()
                    )
                    all_nids = db.execute(select(Node.node_id).order_by(Node.node_id.asc())).scalars().all()
                    for nid in all_nids:
                        if nid not in override_nids:
                            cmd = command_queue.create_command(
                                db, ctx, "set_config", nid, params, user.username, now
                            )
                            created_cmds.append(cmd.id)

        db.commit()
        out = _list_payload(db)
        out["pushed_cmd_ids"] = created_cmds
    ctx.flush()
    return out


@router.delete("/{node_id}")
def delete_node_threshold(
    node_id: int,
    _user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    with state_lock:
        row = db.execute(select(Threshold).where(Threshold.node_id == node_id).limit(1)).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không có ngưỡng riêng cho node này")
        db.delete(row)
        db.commit()
        return _list_payload(db)
