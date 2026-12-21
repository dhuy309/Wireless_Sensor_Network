"""Hub WebSocket: phát tin realtime tới các dashboard. publish() an toàn từ thread (ingest/watchdog)."""
from __future__ import annotations

import asyncio
import threading
from typing import Any, Optional

from sqlalchemy.orm import Session

# Khoá toàn cục cho các giao dịch ghi (ingest + watchdog + API ghi) — server chạy 1 tiến trình.
state_lock = threading.RLock()


class LiveHub:
    def __init__(self) -> None:
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._clients: set[asyncio.Queue] = set()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._clients.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._clients.discard(q)

    def _dispatch(self, msg: dict[str, Any]) -> None:
        for q in list(self._clients):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(msg)
                except Exception:
                    pass

    def publish(self, type_: str, data: Any) -> None:
        loop = self._loop
        if loop is None or loop.is_closed() or not self._clients:
            return
        msg = {"type": type_, "data": data}
        try:
            loop.call_soon_threadsafe(self._dispatch, msg)
        except RuntimeError:
            pass


hub = LiveHub()


class Notifier:
    """Gom thông báo trong một giao dịch, chỉ phát sau khi commit thành công."""

    def __init__(self) -> None:
        self._items: list[tuple[str, Any]] = []
        self._touched: dict[int, Any] = {}

    def push(self, type_: str, data: Any) -> None:
        self._items.append((type_, data))

    def touch(self, node) -> None:
        self._touched[node.node_id] = node

    def finalize(self, db: Session) -> None:
        """Serialize các node đã thay đổi (sau khi alert đã ổn định)."""
        from ..serializers import node_dict, open_alert_map

        if not self._touched:
            return
        db.flush()
        amap = open_alert_map(db, self._touched.keys())
        for nid, node in self._touched.items():
            self._items.append(("node", node_dict(node, amap.get(nid, []))))
        self._touched.clear()

    def flush(self) -> None:
        items, self._items = self._items, []
        for t, d in items:
            hub.publish(t, d)

    @property
    def items(self) -> list[tuple[str, Any]]:
        return list(self._items)
