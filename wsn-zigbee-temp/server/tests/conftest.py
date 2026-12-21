from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["WATCHDOG_ENABLED"] = "false"
os.environ["GATEWAY_API_KEY"] = "test-gw-key-2026"
os.environ["JWT_SECRET"] = "test-jwt-secret-key-at-least-32-bytes-long"
os.environ["ADMIN_USER"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin123"
os.environ["VIEWER_USER"] = "viewer"
os.environ["VIEWER_PASSWORD"] = "viewer123"

from fastapi.testclient import TestClient  # noqa: E402

from app import db as app_db  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import Base, SessionLocal, make_engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    settings.gateway_api_key = "test-gw-key-2026"
    settings.jwt_secret = "test-jwt-secret-key-at-least-32-bytes-long"
    settings.admin_username = "admin"
    settings.admin_password = "admin123"
    settings.viewer_username = "viewer"
    settings.viewer_password = "viewer123"
    settings.watchdog_enabled = False
    settings.default_high_c = 35.0
    settings.default_low_c = 10.0
    settings.hysteresis_c = 0.5

    db_file = tmp_path / "test_wsn.db"
    test_engine = make_engine(f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setattr(app_db, "engine", test_engine)
    SessionLocal.configure(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    with TestClient(app) as tc:
        yield tc

    test_engine.dispose()


@pytest.fixture()
def gw_headers() -> dict[str, str]:
    return {"X-Gateway-Key": "test-gw-key-2026"}


@pytest.fixture()
def admin_token(client: TestClient) -> str:
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def viewer_token(client: TestClient) -> str:
    r = client.post("/api/v1/auth/login", json={"username": "viewer", "password": "viewer123"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def admin_headers(admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture()
def viewer_headers(viewer_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {viewer_token}"}
