"""Chuyển trạng thái node online/offline + sinh sự kiện/cảnh báo tương ứng."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from ..models import Event, Node
from ..serializers import event_dict, offline_timeout_s
from . import alert_engine
from .live_hub import Notifier


def emit_event(
    db: Session,
    ctx: Notifier,
    type_: str,
    node_id: Optional[int],
    detail: str,
    ts: datetime,
    source: str = "server",
) -> Event:
    e = Event(ts=ts, type=type_[:32], node_id=node_id, detail=(detail or "")[:255], source=source)
    db.add(e)
    db.flush()
    ctx.push("event", event_dict(e))
    return e


def mark_offline(
    db: Session,
    ctx: Notifier,
    node: Node,
    now: datetime,
    detail: str = "",
    emit: bool = True,
) -> bool:
    """Đánh dấu node offline, mở alert node_offline (+ relay_lost nếu là relay). Trả True nếu có chuyển trạng thái."""
    changed = bool(node.online)
    if changed:
        node.online = False
        node.offline_since = now
        node.updated_at = now
        if emit:
            emit_event(db, ctx, "node_offline", node.node_id, detail or "mất kết nối", now)
            if node.role == "relay":
                emit_event(db, ctx, "relay_lost", node.node_id, detail or "relay mất kết nối", now)
        ctx.touch(node)
    nid = node.node_id
    alert_engine.open_alert(
        db, ctx, nid, "node_offline", f"Node {nid} offline" + (f" ({detail})" if detail else ""), now
    )
    if node.role == "relay":
        alert_engine.open_alert(
            db, ctx, nid, "relay_lost",
            f"Relay node {nid} mất kết nối — các nút con có thể mất đường về" + (f" ({detail})" if detail else ""),
            now,
        )
    return changed


def mark_online(
    db: Session,
    ctx: Notifier,
    node: Node,
    now: datetime,
    emit: bool = True,
) -> bool:
    """Node có dữ liệu trở lại: đóng alert offline/relay_lost. Trả True nếu có chuyển trạng thái."""
    changed = not node.online
    if changed:
        node.online = True
        node.offline_since = None
        node.updated_at = now
        if emit:
            emit_event(db, ctx, "node_online", node.node_id, "có dữ liệu trở lại", now)
            if node.role == "relay":
                emit_event(db, ctx, "relay_recovered", node.node_id, "relay hoạt động trở lại", now)
        ctx.touch(node)
    alert_engine.close_alert(db, ctx, node.node_id, "node_offline", now)
    if node.role == "relay":
        alert_engine.close_alert(db, ctx, node.node_id, "relay_lost", now)
    return changed


def is_stale(node: Node, now: datetime) -> bool:
    if node.last_seen_at is None:
        return False
    return (now - node.last_seen_at).total_seconds() > offline_timeout_s(node)
