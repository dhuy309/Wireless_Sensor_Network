"""Bảo mật: băm mật khẩu (PBKDF2-SHA256, chuẩn thư viện), JWT (PyJWT)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
from typing import Any, Optional

import jwt

from .config import settings

_ITER = 200_000
ALGO = "HS256"


def hash_password(password: str, iterations: int = _ITER) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations, base64.b64encode(salt).decode(), base64.b64encode(dk).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, it, salt_b64, dk_b64 = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(it))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def create_access_token(username: str, role: str) -> tuple[str, int]:
    expires_in = settings.jwt_expire_min * 60
    now = int(time.time())
    payload = {"sub": username, "role": role, "iat": now, "exp": now + expires_in}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGO), expires_in


def decode_token(token: str) -> Optional[dict[str, Any]]:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None


def check_gateway_key(key: Optional[str]) -> bool:
    if not key:
        return False
    return hmac.compare_digest(key.encode("utf-8"), settings.gateway_api_key.encode("utf-8"))
