"""Router sơ đồ topology mạng Zigbee đa chặng (parent=0 là Gateway Coordinator)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..deps import CurrentUser, current_user, get_db
from ..models import Gateway, Node
from ..serializers import effective_period_s, open_alert_map
from ..timeutil import iso, to_ms, utcnow

router = APIRouter(prefix="/api/v1/topology", tags=["topology"])


@router.get("")
def get_topology(
    _user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    now = utcnow()
    gw = db.execute(
        select(Gateway).order_by(Gateway.last_seen_at.desc(), Gateway.id.desc()).limit(1)
    ).scalar_one_or_none()

    if gw is not None:
        gw_timeout = max(30, settings.offline_margin_s * 2)
        gw_online = gw.last_seen_at is not None and (now - gw.last_seen_at).total_seconds() <= gw_timeout
        gw_obj = {
            "gw_id": gw.gw_id,
            "online": gw_online,
            "last_seen_ms": to_ms(gw.last_seen_at),
            "last_seen_at": iso(gw.last_seen_at),
            "uptime_s": gw.uptime_s,
            "wifi_rssi": gw.wifi_rssi,
            "pan_id": gw.pan_id,
            "channel": gw.channel,
            "permit_join_s": gw.permit_join_s,
            "nodes_known": gw.nodes_known,
            "gw_epoch_ok": bool(gw.gw_epoch_ok),
        }
    else:
        gw_obj = {
            "gw_id": "GW-C6-01",
            "online": False,
            "last_seen_ms": None,
            "last_seen_at": None,
            "uptime_s": None,
            "wifi_rssi": None,
            "pan_id": None,
            "channel": None,
            "permit_join_s": 0,
            "nodes_known": 0,
            "gw_epoch_ok": False,
        }

    nodes = db.execute(select(Node).order_by(Node.node_id.asc())).scalars().all()
    amap = open_alert_map(db, [n.node_id for n in nodes]) if nodes else {}
    short_to_nid = {n.short_addr: n.node_id for n in nodes if n.short_addr is not None}

    topo_nodes: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []

    for n in nodes:
        parent: Optional[int] = n.parent_node_id
        if parent is None and n.parent_short is not None:
            if n.parent_short == 0:
                parent = 0
            else:
                parent = short_to_nid.get(n.parent_short)
        if parent is None and (n.hops == 1 or n.role == "relay"):
            parent = 0

        alerts = sorted(amap.get(n.node_id, []))
        topo_nodes.append(
            {
                "node_id": n.node_id,
                "ieee": n.ieee,
                "short_addr": n.short_addr,
                "role": n.role,
                "online": bool(n.online),
                "hops": n.hops,
                "parent_node_id": parent,
                "parent_short": n.parent_short,
                "lqi": n.lqi,
                "rssi": n.rssi,
                "last_temp_c": round(float(n.last_temp_c), 2) if n.last_temp_c is not None else None,
                "last_seen_ms": to_ms(n.last_seen_at),
                "period_s": effective_period_s(n),
                "open_alerts": alerts,
            }
        )
        if parent is not None:
            links.append(
                {
                    "child": n.node_id,
                    "parent": parent,
                    "rssi": n.rssi,
                    "lqi": n.lqi,
                    "hops": n.hops,
                    "online": bool(n.online),
                }
            )

    return {
        "gateway": gw_obj,
        "nodes": topo_nodes,
        "links": links,
    }
