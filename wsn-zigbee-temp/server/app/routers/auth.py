"""Router xác thực người dùng dashboard (JWT)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import CurrentUser, current_user, get_db
from ..models import User
from ..schemas import LoginIn
from ..security import create_access_token, verify_password
from ..timeutil import utcnow

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    user = db.execute(
        select(User).where(User.username == body.username.strip(), User.active.is_(True)).limit(1)
    ).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sai tên đăng nhập hoặc mật khẩu",
        )
    user.last_login_at = utcnow()
    db.commit()
    token, expires_in = create_access_token(user.username, user.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": user.username,
        "role": user.role,
        "expires_in": expires_in,
    }


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)) -> dict[str, Any]:
    return {
        "username": user.username,
        "role": user.role,
        "is_admin": user.is_admin,
    }
