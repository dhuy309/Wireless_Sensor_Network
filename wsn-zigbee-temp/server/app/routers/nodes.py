"""Router quản lý Node, lịch sử reading theo cursor, chuỗi thời gian downsample, và gửi lệnh xuống node."""
from __future__ import annotations

import math
from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..deps import CurrentUser, current_user, get_db, require_admin
from ..models import Node, Reading
from ..schemas import ConfigIn, IdentifyIn, PingCmdIn
from ..serializers import command_dict, node_dict, open_alert_map, reading_dict
from ..services import alert_engine, command_queue
from ..services.live_hub import Notifier, state_lock
from ..timeutil import from_ms, to_ms, utcnow

router = APIRouter(prefix="/api/v1/nodes", tags=["nodes"])


@router.get("")
def list_nodes(
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    nodes = db.execute(select(Node).order_by(Node.node_id.asc())).scalars().all()
    amap = open_alert_map(db, [n.node_id for n in nodes]) if nodes else {}
    return {
        "items": [node_dict(n, amap.get(n.node_id, [])) for n in nodes],
    }


@router.get("/{node_id}")
def get_node(
    node_id: int,
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Không tìm thấy node {node_id}")
    amap = open_alert_map(db, [node_id])
    eff_high, eff_low = alert_engine.effective_thresholds(db, node_id)
    out = node_dict(node, amap.get(node_id, []))
    out["effective_high_c"] = eff_high
    out["effective_low_c"] = eff_low
    return out


@router.get("/{node_id}/readings")
def get_node_readings(
    node_id: int,
    limit: int = Query(default=50, ge=1, le=500),
    before_id: Optional[int] = Query(default=None),
    from_ms_q: Optional[int] = Query(default=None, alias="from_ms"),
    to_ms_q: Optional[int] = Query(default=None, alias="to_ms"),
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = select(Reading).where(Reading.node_id == node_id)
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


@router.get("/{node_id}/series")
def get_node_series(
    node_id: int,
    from_ms_q: Optional[int] = Query(default=None, alias="from_ms"),
    to_ms_q: Optional[int] = Query(default=None, alias="to_ms"),
    max_points: int = Query(default=300, ge=10, le=2000),
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    filters = [Reading.node_id == node_id, Reading.temp_c.is_not(None)]
    if from_ms_q is not None:
        filters.append(Reading.gw_rx_at >= from_ms(from_ms_q))
    if to_ms_q is not None:
        filters.append(Reading.gw_rx_at <= from_ms(to_ms_q))

    min_dt, max_dt, total = db.execute(
        select(func.min(Reading.gw_rx_at), func.max(Reading.gw_rx_at), func.count(Reading.id)).where(*filters)
    ).one()

    total_cnt = int(total or 0)
    if total_cnt == 0 or min_dt is None or max_dt is None:
        return {
            "node_id": node_id,
            "from_ms": from_ms_q,
            "to_ms": to_ms_q,
            "bucket_ms": 0,
            "total_readings": 0,
            "points": [],
        }

    start_ms = from_ms_q if from_ms_q is not None else int(to_ms(min_dt) or 0)
    end_ms = to_ms_q if to_ms_q is not None else int(to_ms(max_dt) or start_ms)
    if end_ms < start_ms:
        start_ms, end_ms = end_ms, start_ms

    q = (
        select(Reading.gw_rx_at, Reading.temp_c)
        .where(*filters)
        .order_by(Reading.gw_rx_at.asc(), Reading.id.asc())
        .execution_options(yield_per=2000)
    )

    if total_cnt <= max_points:
        points = []
        for rx_at, temp_c in db.execute(q):
            val = round(float(temp_c), 2)
            points.append(
                {
                    "ts_ms": to_ms(rx_at),
                    "avg_c": val,
                    "min_c": val,
                    "max_c": val,
                    "count": 1,
                }
            )
        return {
            "node_id": node_id,
            "from_ms": start_ms,
            "to_ms": end_ms,
            "bucket_ms": 0,
            "total_readings": total_cnt,
            "points": points,
        }

    span_ms = max(1, end_ms - start_ms)
    bucket_ms = max(1, math.ceil((span_ms + 1) / max_points))

    # bucket_idx -> [sum_ts, sum_c, min_c, max_c, count]
    buckets: dict[int, list[float]] = {}
    for rx_at, temp_c in db.execute(q):
        t_ms = int(to_ms(rx_at) or start_ms)
        val = float(temp_c)
        idx = max(0, min(max_points - 1, (t_ms - start_ms) // bucket_ms))
        b = buckets.get(idx)
        if b is None:
            buckets[idx] = [float(t_ms), val, val, val, 1.0]
        else:
            b[0] += float(t_ms)
            b[1] += val
            if val < b[2]:
                b[2] = val
            if val > b[3]:
                b[3] = val
            b[4] += 1.0

    points = []
    for idx in sorted(buckets.keys()):
        sum_ts, sum_c, min_c, max_c, cnt = buckets[idx]
        c_int = int(cnt)
        points.append(
            {
                "ts_ms": int(round(sum_ts / cnt)),
                "avg_c": round(sum_c / cnt, 2),
                "min_c": round(min_c, 2),
                "max_c": round(max_c, 2),
                "count": c_int,
            }
        )

    return {
        "node_id": node_id,
        "from_ms": start_ms,
        "to_ms": end_ms,
        "bucket_ms": bucket_ms,
        "total_readings": total_cnt,
        "points": points,
    }


@router.post("/{node_id}/config")
def set_node_config(
    node_id: int,
    body: ConfigIn,
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if node_id < 1 or node_id > 65535:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="node_id không hợp lệ")
    params = {k: v for k, v in body.model_dump().items() if v is not None}
    now = utcnow()
    ctx = Notifier()
    with state_lock:
        cmd = command_queue.create_command(db, ctx, "set_config", node_id, params, user.username, now)
        db.commit()
    ctx.flush()
    return command_dict(cmd)


@router.post("/{node_id}/ping")
def ping_node(
    node_id: int,
    body: Optional[PingCmdIn] = Body(default=None),
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if node_id < 1 or node_id > 65535:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="node_id không hợp lệ")
    count = body.count if body is not None else 5
    now = utcnow()
    ctx = Notifier()
    with state_lock:
        cmd = command_queue.create_command(db, ctx, "ping", node_id, {"count": count}, user.username, now)
        db.commit()
    ctx.flush()
    return command_dict(cmd)


@router.post("/{node_id}/identify")
def identify_node(
    node_id: int,
    body: Optional[IdentifyIn] = Body(default=None),
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if node_id < 1 or node_id > 65535:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="node_id không hợp lệ")
    seconds = body.seconds if body is not None else 10
    now = utcnow()
    ctx = Notifier()
    with state_lock:
        cmd = command_queue.create_command(db, ctx, "identify", node_id, {"seconds": seconds}, user.username, now)
        db.commit()
    ctx.flush()
    return command_dict(cmd)
