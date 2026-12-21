"""Động cơ cảnh báo: ngưỡng nhiệt có hysteresis, mất node/relay, cờ phần cứng.

Quy tắc: tối đa 1 alert `open` cho mỗi (node, loại); tự `closed` khi trở lại bình thường.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..constants import FLAG_HW_ALERT, FLAG_SENSOR_ERR
from ..models import Alert, Node, Threshold
from ..serializers import alert_dict
from .live_hub import Notifier

SEVERITY = {
    "temp_high": "high",
    "temp_low": "warning",
    "node_offline": "warning",
    "relay_lost": "critical",
    "hw_alert": "warning",
    "sensor_err": "warning",
}


def get_open(db: Session, node_id: int, type_: str) -> Optional[Alert]:
    return db.execute(
        select(Alert)
        .where(Alert.node_id == node_id, Alert.type == type_, Alert.state == "open")
        .order_by(Alert.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def effective_thresholds(db: Session, node_id: int) -> tuple[float, float]:
    """Ngưỡng riêng của node → fallback ngưỡng chung (NULL) → mặc định cấu hình."""
    rows = db.execute(
        select(Threshold).where((Threshold.node_id == node_id) | (Threshold.node_id.is_(None)))
    ).scalars().all()
    own = next((t for t in rows if t.node_id == node_id), None)
    common = next((t for t in rows if t.node_id is None), None)
    t = own or common
    if t is not None:
        return float(t.high_c), float(t.low_c)
    return settings.default_high_c, settings.default_low_c


def open_alert(
    db: Session,
    ctx: Notifier,
    node_id: int,
    type_: str,
    message: str,
    now: datetime,
    value: Optional[float] = None,
    threshold: Optional[float] = None,
    severity: Optional[str] = None,
) -> tuple[Alert, bool]:
    """Mở alert nếu chưa có. Trả (alert, mới_mở?)."""
    a = get_open(db, node_id, type_)
    if a is not None:
        return a, False
    a = Alert(
        node_id=node_id,
        type=type_,
        severity=severity or SEVERITY.get(type_, "warning"),
        state="open",
        message=message[:255],
        value=value,
        threshold=threshold,
        opened_at=now,
    )
    db.add(a)
    db.flush()
    ctx.push("alert", alert_dict(a))
    return a, True


def close_alert(db: Session, ctx: Notifier, node_id: int, type_: str, now: datetime) -> bool:
    a = get_open(db, node_id, type_)
    if a is None:
        return False
    a.state = "closed"
    a.closed_at = now
    db.flush()
    ctx.push("alert", alert_dict(a))
    return True


def evaluate_reading(
    db: Session,
    ctx: Notifier,
    node: Node,
    temp_c: Optional[float],
    flags: int,
    now: datetime,
) -> None:
    """Đánh giá 1 reading mới nhất của node."""
    nid = node.node_id
    hys = settings.hysteresis_c
    sensor_err = bool(flags & FLAG_SENSOR_ERR)

    # --- cờ phần cứng
    if flags & FLAG_HW_ALERT:
        open_alert(db, ctx, nid, "hw_alert", f"Node {nid}: cờ HW alert (comparator MCP9808)", now, value=temp_c)
    else:
        close_alert(db, ctx, nid, "hw_alert", now)
    if sensor_err:
        open_alert(db, ctx, nid, "sensor_err", f"Node {nid}: lỗi cảm biến nhiệt độ", now)
    else:
        close_alert(db, ctx, nid, "sensor_err", now)

    if temp_c is None or sensor_err:
        return
    high, low = effective_thresholds(db, nid)

    # --- quá nhiệt (hysteresis)
    a = get_open(db, nid, "temp_high")
    if temp_c >= high:
        if a is None:
            open_alert(
                db, ctx, nid, "temp_high",
                f"Node {nid}: {temp_c:.2f}°C vượt ngưỡng cao {high:.1f}°C", now,
                value=temp_c, threshold=high,
            )
        elif a.value is None or temp_c > a.value:
            a.value = temp_c
            a.threshold = high
            db.flush()
            ctx.push("alert", alert_dict(a))
    elif a is not None and temp_c < high - hys:
        close_alert(db, ctx, nid, "temp_high", now)

    # --- quá lạnh (hysteresis)
    a = get_open(db, nid, "temp_low")
    if temp_c <= low:
        if a is None:
            open_alert(
                db, ctx, nid, "temp_low",
                f"Node {nid}: {temp_c:.2f}°C dưới ngưỡng thấp {low:.1f}°C", now,
                value=temp_c, threshold=low,
            )
        elif a.value is None or temp_c < a.value:
            a.value = temp_c
            a.threshold = low
            db.flush()
            ctx.push("alert", alert_dict(a))
    elif a is not None and temp_c > low + hys:
        close_alert(db, ctx, nid, "temp_low", now)
