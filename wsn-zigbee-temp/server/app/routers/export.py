"""Router xuất dữ liệu báo cáo: CSV (stream + UTF-8 BOM cho Excel) và Excel (.xlsx write_only)."""
from __future__ import annotations

import csv
import io
import tempfile
from typing import Iterator, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from openpyxl import Workbook
from sqlalchemy import select

from ..constants import (
    FLAG_HW_ALERT,
    FLAG_IS_RELAY,
    FLAG_LATE,
    FLAG_SENSOR_ERR,
    FLAG_TEMP_HIGH,
    FLAG_TEMP_LOW,
)
from ..db import session_scope
from ..deps import CurrentUser, user_from_token
from ..models import Event, Ping, Reading
from ..timeutil import from_ms, iso, to_ms

router = APIRouter(prefix="/api/v1/export", tags=["export"])
_bearer = HTTPBearer(auto_error=False)
_BATCH_SIZE = 1000


def _export_user(
    cred: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    token: Optional[str] = Query(default=None),
) -> CurrentUser:
    raw = cred.credentials if cred else token
    user = user_from_token(raw)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Chưa đăng nhập hoặc token không hợp lệ",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _flag_labels(flags: int) -> str:
    parts = []
    if flags & FLAG_TEMP_HIGH:
        parts.append("TEMP_HIGH")
    if flags & FLAG_TEMP_LOW:
        parts.append("TEMP_LOW")
    if flags & FLAG_SENSOR_ERR:
        parts.append("SENSOR_ERR")
    if flags & FLAG_HW_ALERT:
        parts.append("HW_ALERT")
    if flags & FLAG_LATE:
        parts.append("LATE")
    if flags & FLAG_IS_RELAY:
        parts.append("IS_RELAY")
    return "|".join(parts)


def _iter_readings(
    node_id: Optional[int],
    from_ms_val: Optional[int],
    to_ms_val: Optional[int],
) -> Iterator[list[Reading]]:
    last_id = 0
    while True:
        with session_scope() as db:
            q = select(Reading).where(Reading.id > last_id)
            if node_id is not None:
                q = q.where(Reading.node_id == node_id)
            if from_ms_val is not None:
                q = q.where(Reading.gw_rx_at >= from_ms(from_ms_val))
            if to_ms_val is not None:
                q = q.where(Reading.gw_rx_at <= from_ms(to_ms_val))
            q = q.order_by(Reading.id.asc()).limit(_BATCH_SIZE)
            rows = db.execute(q).scalars().all()
            if not rows:
                break
            last_id = rows[-1].id
            yield rows


@router.get("/readings.csv")
def export_readings_csv(
    node_id: Optional[int] = Query(default=None),
    from_ms_q: Optional[int] = Query(default=None, alias="from_ms"),
    to_ms_q: Optional[int] = Query(default=None, alias="to_ms"),
    _user: CurrentUser = Depends(_export_user),
) -> StreamingResponse:
    def _stream() -> Iterator[bytes]:
        buf = io.StringIO()
        writer = csv.writer(buf)
        # UTF-8 BOM để Microsoft Excel hiển thị đúng tiếng Việt
        buf.write("\ufeff")
        writer.writerow(
            [
                "id",
                "node_id",
                "boot_id",
                "seq",
                "gw_rx_at",
                "gw_rx_ms",
                "temp_c",
                "flags",
                "flag_names",
                "retry",
                "period_s",
                "hops",
                "parent_short",
                "rssi",
                "lqi",
                "node_uptime_ms",
            ]
        )
        yield buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate(0)

        for batch in _iter_readings(node_id, from_ms_q, to_ms_q):
            for r in batch:
                writer.writerow(
                    [
                        r.id,
                        r.node_id,
                        r.boot_id,
                        r.seq,
                        iso(r.gw_rx_at) or "",
                        to_ms(r.gw_rx_at) or "",
                        f"{r.temp_c:.2f}" if r.temp_c is not None else "",
                        r.flags,
                        _flag_labels(r.flags or 0),
                        r.retry if r.retry is not None else "",
                        r.period_s if r.period_s is not None else "",
                        r.hops if r.hops is not None else "",
                        r.parent_short if r.parent_short is not None else "",
                        r.rssi if r.rssi is not None else "",
                        r.lqi if r.lqi is not None else "",
                        r.node_uptime_ms if r.node_uptime_ms is not None else "",
                    ]
                )
            yield buf.getvalue().encode("utf-8")
            buf.seek(0)
            buf.truncate(0)

    fname = f"readings_node{node_id}.csv" if node_id is not None else "readings.csv"
    return StreamingResponse(
        _stream(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/readings.xlsx")
def export_readings_xlsx(
    node_id: Optional[int] = Query(default=None),
    from_ms_q: Optional[int] = Query(default=None, alias="from_ms"),
    to_ms_q: Optional[int] = Query(default=None, alias="to_ms"),
    _user: CurrentUser = Depends(_export_user),
) -> StreamingResponse:
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title="Readings")
    ws.append(
        [
            "ID",
            "Node ID",
            "Boot ID",
            "Seq",
            "Thời điểm nhận (UTC)",
            "Epoch (ms)",
            "Nhiệt độ (°C)",
            "Flags (số)",
            "Cờ chi tiết",
            "Retry",
            "Chu kỳ gửi (s)",
            "Số hop",
            "Parent Short",
            "RSSI (dBm)",
            "LQI",
            "Uptime Node (ms)",
        ]
    )

    for batch in _iter_readings(node_id, from_ms_q, to_ms_q):
        for r in batch:
            ws.append(
                [
                    r.id,
                    r.node_id,
                    r.boot_id,
                    r.seq,
                    iso(r.gw_rx_at),
                    to_ms(r.gw_rx_at),
                    round(float(r.temp_c), 2) if r.temp_c is not None else None,
                    r.flags,
                    _flag_labels(r.flags or 0),
                    r.retry,
                    r.period_s,
                    r.hops,
                    r.parent_short,
                    r.rssi,
                    r.lqi,
                    r.node_uptime_ms,
                ]
            )

    tmp = tempfile.SpooledTemporaryFile(max_size=5 * 1024 * 1024)
    wb.save(tmp)
    tmp.seek(0)

    def _stream_xlsx() -> Iterator[bytes]:
        try:
            while True:
                chunk = tmp.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            tmp.close()

    fname = f"readings_node{node_id}.xlsx" if node_id is not None else "readings.xlsx"
    return StreamingResponse(
        _stream_xlsx(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/pings.csv")
def export_pings_csv(
    node_id: Optional[int] = Query(default=None),
    from_ms_q: Optional[int] = Query(default=None, alias="from_ms"),
    to_ms_q: Optional[int] = Query(default=None, alias="to_ms"),
    _user: CurrentUser = Depends(_export_user),
) -> StreamingResponse:
    def _stream() -> Iterator[bytes]:
        buf = io.StringIO()
        writer = csv.writer(buf)
        buf.write("\ufeff")
        writer.writerow(["id", "ts", "ts_ms", "node_id", "token", "rtt_ms", "aps_ack_ms", "hops", "ok"])
        yield buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate(0)

        last_id = 0
        while True:
            with session_scope() as db:
                q = select(Ping).where(Ping.id > last_id)
                if node_id is not None:
                    q = q.where(Ping.node_id == node_id)
                if from_ms_q is not None:
                    q = q.where(Ping.ts >= from_ms(from_ms_q))
                if to_ms_q is not None:
                    q = q.where(Ping.ts <= from_ms(to_ms_q))
                q = q.order_by(Ping.id.asc()).limit(_BATCH_SIZE)
                rows = db.execute(q).scalars().all()
                if not rows:
                    break
                last_id = rows[-1].id
                for p in rows:
                    writer.writerow(
                        [
                            p.id,
                            iso(p.ts) or "",
                            to_ms(p.ts) or "",
                            p.node_id,
                            p.token if p.token is not None else "",
                            f"{p.rtt_ms:.2f}" if p.rtt_ms is not None else "",
                            f"{p.aps_ack_ms:.2f}" if p.aps_ack_ms is not None else "",
                            p.hops if p.hops is not None else "",
                            1 if p.ok else 0,
                        ]
                    )
            yield buf.getvalue().encode("utf-8")
            buf.seek(0)
            buf.truncate(0)

    fname = f"pings_node{node_id}.csv" if node_id is not None else "pings.csv"
    return StreamingResponse(
        _stream(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/events.csv")
def export_events_csv(
    node_id: Optional[int] = Query(default=None),
    from_ms_q: Optional[int] = Query(default=None, alias="from_ms"),
    to_ms_q: Optional[int] = Query(default=None, alias="to_ms"),
    _user: CurrentUser = Depends(_export_user),
) -> StreamingResponse:
    def _stream() -> Iterator[bytes]:
        buf = io.StringIO()
        writer = csv.writer(buf)
        buf.write("\ufeff")
        writer.writerow(["id", "ts", "ts_ms", "type", "node_id", "source", "detail"])
        yield buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate(0)

        last_id = 0
        while True:
            with session_scope() as db:
                q = select(Event).where(Event.id > last_id)
                if node_id is not None:
                    q = q.where(Event.node_id == node_id)
                if from_ms_q is not None:
                    q = q.where(Event.ts >= from_ms(from_ms_q))
                if to_ms_q is not None:
                    q = q.where(Event.ts <= from_ms(to_ms_q))
                q = q.order_by(Event.id.asc()).limit(_BATCH_SIZE)
                rows = db.execute(q).scalars().all()
                if not rows:
                    break
                last_id = rows[-1].id
                for e in rows:
                    writer.writerow(
                        [
                            e.id,
                            iso(e.ts) or "",
                            to_ms(e.ts) or "",
                            e.type,
                            e.node_id if e.node_id is not None else "",
                            e.source,
                            e.detail,
                        ]
                    )
            yield buf.getvalue().encode("utf-8")
            buf.seek(0)
            buf.truncate(0)

    fname = f"events_node{node_id}.csv" if node_id is not None else "events.csv"
    return StreamingResponse(
        _stream(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )
