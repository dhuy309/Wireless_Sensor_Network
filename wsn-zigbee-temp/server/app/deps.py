"""Dependencies FastAPI: DB, xác thực dashboard (JWT), xác thực gateway (X-Gateway-Key)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .db import get_db  # re-export
from .security import check_gateway_key, decode_token

_bearer = HTTPBearer(auto_error=False)

__all__ = ["get_db", "CurrentUser", "current_user", "require_admin", "gateway_auth"]


@dataclass
class CurrentUser:
    username: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def user_from_token(token: Optional[str]) -> Optional[CurrentUser]:
    if not token:
        return None
    payload = decode_token(token)
    if not payload or not payload.get("sub") or payload.get("role") not in ("admin", "viewer"):
        return None
    return CurrentUser(username=payload["sub"], role=payload["role"])


def current_user(
    cred: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> CurrentUser:
    user = user_from_token(cred.credentials if cred else None)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Chưa đăng nhập hoặc token không hợp lệ",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_admin(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cần quyền admin")
    return user


def gateway_auth(x_gateway_key: Optional[str] = Header(default=None)) -> None:
    if not check_gateway_key(x_gateway_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="X-Gateway-Key không hợp lệ")
