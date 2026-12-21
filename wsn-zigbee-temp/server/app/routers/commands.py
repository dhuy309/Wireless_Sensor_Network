"""Router điều khiển mạng (permit-join) và theo dõi hàng đợi lệnh downlink."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import CurrentUser, current_user, get_db, require_admin
from ..models import Command
from ..schemas import PermitJoinIn
from ..serializers import command_dict
from ..services import command_queue
from ..services.live_hub import Notifier, state_lock
from ..timeutil import utcnow

router = APIRouter(prefix="/api/v1", tags=["commands"])


@router.post("/network/permit-join")
def permit_join(
    body: PermitJoinIn,
    user: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cmd_node_id = body.node_id if body.target == "node" else None
    params = {"seconds": body.seconds, "target": body.target}
    now = utcnow()
    ctx = Notifier()
    with state_lock:
        cmd = command_queue.create_command(db, ctx, "permit_join", cmd_node_id, params, user.username, now)
        db.commit()
    ctx.flush()
    return command_dict(cmd)


@router.get("/commands")
def list_commands(
    limit: int = Query(default=50, ge=1, le=500),
    node_id: Optional[int] = Query(default=None),
    status_q: Optional[str] = Query(default=None, alias="status"),
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = select(Command)
    if node_id is not None:
        q = q.where(Command.node_id == node_id)
    if status_q:
        q = q.where(Command.status == status_q)
    q = q.order_by(Command.id.desc()).limit(limit)
    rows = db.execute(q).scalars().all()
    return {
        "items": [command_dict(c) for c in rows],
    }
