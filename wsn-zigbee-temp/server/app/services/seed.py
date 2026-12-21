"""Khởi tạo dữ liệu mặc định (tài khoản admin/viewer và ngưỡng nhiệt mặc định)."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import session_scope
from ..models import Threshold, User
from ..security import hash_password
from ..timeutil import utcnow


def _seed_session(db: Session) -> dict[str, bool]:
    now = utcnow()
    created = {"admin": False, "viewer": False, "threshold": False}

    for key, username, password, role in (
        ("admin", settings.admin_username, settings.admin_password, "admin"),
        ("viewer", settings.viewer_username, settings.viewer_password, "viewer"),
    ):
        if not username:
            continue
        existing = db.execute(select(User).where(User.username == username).limit(1)).scalar_one_or_none()
        if existing is None:
            db.add(
                User(
                    username=username,
                    password_hash=hash_password(password),
                    role=role,
                    active=True,
                    created_at=now,
                )
            )
            created[key] = True

    default_th = db.execute(
        select(Threshold).where(Threshold.node_id.is_(None)).limit(1)
    ).scalar_one_or_none()
    if default_th is None:
        db.add(
            Threshold(
                node_id=None,
                high_c=settings.default_high_c,
                low_c=settings.default_low_c,
                updated_at=now,
                updated_by="system",
            )
        )
        created["threshold"] = True

    db.commit()
    return created


def seed_defaults(db: Optional[Session] = None) -> dict[str, bool]:
    """Seed tài khoản admin/viewer và ngưỡng chung nếu chưa tồn tại."""
    if db is not None:
        return _seed_session(db)
    with session_scope() as session:
        return _seed_session(session)
