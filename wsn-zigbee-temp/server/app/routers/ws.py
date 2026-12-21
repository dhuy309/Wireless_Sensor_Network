"""WebSocket realtime (/ws/live?token=): đẩy reading, alert, node, event, command, ping tới dashboard."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from ..deps import user_from_token
from ..services.live_hub import hub

router = APIRouter(tags=["ws"])


@router.websocket("/ws/live")
async def ws_live(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
) -> None:
    if not token:
        auth_hdr = websocket.headers.get("authorization") or ""
        if auth_hdr.lower().startswith("bearer "):
            token = auth_hdr[7:].strip()

    user = user_from_token(token)
    if user is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    hub.bind_loop(asyncio.get_running_loop())
    await websocket.accept()
    q = hub.subscribe()

    async def _sender() -> None:
        while True:
            msg = await q.get()
            await websocket.send_json(msg)

    async def _receiver() -> None:
        try:
            while True:
                raw = await websocket.receive_text()
                if raw == "ping":
                    await websocket.send_json({"type": "pong", "data": {}})
        except WebSocketDisconnect:
            return

    send_task = asyncio.create_task(_sender())
    recv_task = asyncio.create_task(_receiver())
    try:
        done, pending = await asyncio.wait(
            {send_task, recv_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            exc = task.exception()
            if exc and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                pass
    finally:
        hub.unsubscribe(q)
