"""Tiện ích thời gian: toàn bộ DB lưu datetime *naive* theo UTC."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

EPOCH = datetime(1970, 1, 1)
_MS = timedelta(milliseconds=1)


def utcnow() -> datetime:
    """UTC hiện tại, naive, làm tròn đến mili-giây."""
    n = datetime.now(timezone.utc).replace(tzinfo=None)
    return n.replace(microsecond=(n.microsecond // 1000) * 1000)


def to_ms(dt: Optional[datetime]) -> Optional[int]:
    if dt is None:
        return None
    return int((dt - EPOCH) // _MS)


def from_ms(ms: int | float) -> datetime:
    return EPOCH + timedelta(milliseconds=int(ms))


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.isoformat(timespec="milliseconds") + "Z"


def now_ms() -> int:
    return to_ms(utcnow())
