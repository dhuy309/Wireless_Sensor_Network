"""Router đồng bộ Gateway ESP32-C6 (uplink + downlink commands)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..deps import gateway_auth, get_db
from ..schemas import SyncIn
from ..services.ingest import ingest_sync

router = APIRouter(prefix="/api/v1/gateway", tags=["gateway"])


@router.post("/sync", dependencies=[Depends(gateway_auth)])
def gateway_sync(payload: SyncIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    return ingest_sync(db, payload)
