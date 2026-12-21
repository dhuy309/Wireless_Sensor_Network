"""Tác vụ nền: phát hiện node/relay mất kết nối (3×period_s + 15 s) và hết hạn lệnh."""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Optional

from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal
from ..models import Node
from ..timeutil import utcnow
from . import command_queue, node_state
from .live_hub import Notifier, state_lock

log = logging.getLogger("wsn.watchdog")


def run_once(now: Optional[datetime] = None, session_factory=None) -> dict[str, int]:
    """Một vòng kiểm tra. Có thể gọi trực tiếp trong test với `now` tuỳ ý."""
    now = now or utcnow()
    factory = session_factory or SessionLocal
    ctx = Notifier()
    went_offline = 0
    expired = 0
    db = factory()
    try:
        with state_lock:
            nodes = db.execute(select(Node).where(Node.online.is_(True))).scalars().all()
            for n in nodes:
                if node_state.is_stale(n, now):
                    silent = int((now - n.last_seen_at).total_seconds())
                    node_state.mark_offline(db, ctx, n, now, f"không có dữ liệu {silent} s")
                    went_offline += 1
            expired = command_queue.expire_commands(db, ctx, now)
            ctx.finalize(db)
            db.commit()
        ctx.flush()
    except Exception:
        db.rollback()
        log.exception("watchdog lỗi")
    finally:
        db.close()
    return {"offline": went_offline, "expired_cmds": expired}


class Watchdog:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="wsn-watchdog", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def _loop(self) -> None:
        while not self._stop.wait(settings.watchdog_interval_s):
            run_once()


watchdog = Watchdog()
