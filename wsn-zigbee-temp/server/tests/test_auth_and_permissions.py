from __future__ import annotations

from fastapi.testclient import TestClient


def test_healthz_and_spa_assets(client: TestClient):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": True}

    idx = client.get("/")
    assert idx.status_code == 200
    assert "WSN Zigbee" in idx.text

    for asset in (
        "/css/app.css",
        "/js/app.js",
        "/js/views/overview.js",
        "/js/views/node_detail.js",
        "/js/views/topology.js",
        "/js/views/alerts.js",
        "/js/views/network.js",
        "/js/views/admin.js",
        "/lib/vendor/chart.umd.min.js",
    ):
        resp = client.get(asset)
        assert resp.status_code == 200, f"Asset {asset} failed: {resp.status_code}"


def test_login_and_role_permissions(
    client: TestClient,
    admin_headers: dict[str, str],
    viewer_headers: dict[str, str],
):
    bad = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad.status_code == 401

    unauth = client.get("/api/v1/nodes")
    assert unauth.status_code == 401

    me_admin = client.get("/api/v1/auth/me", headers=admin_headers)
    assert me_admin.status_code == 200
    assert me_admin.json()["role"] == "admin"

    me_viewer = client.get("/api/v1/auth/me", headers=viewer_headers)
    assert me_viewer.status_code == 200
    assert me_viewer.json()["role"] == "viewer"

    # Viewer đọc được các API giám sát
    for path in (
        "/api/v1/nodes",
        "/api/v1/readings",
        "/api/v1/alerts",
        "/api/v1/events",
        "/api/v1/topology",
        "/api/v1/thresholds",
        "/api/v1/commands",
        "/api/v1/stats/network",
        "/api/v1/stats/pings",
    ):
        resp = client.get(path, headers=viewer_headers)
        assert resp.status_code == 200, path

    # Viewer bị chặn 403 trên mọi API ghi/điều khiển
    assert client.post("/api/v1/nodes/1/config", json={"report_period_s": 60}, headers=viewer_headers).status_code == 403
    assert client.post("/api/v1/nodes/1/ping", json={"count": 3}, headers=viewer_headers).status_code == 403
    assert client.post("/api/v1/network/permit-join", json={"seconds": 60, "target": "gateway"}, headers=viewer_headers).status_code == 403
    assert client.put("/api/v1/thresholds", json={"high_c": 36.0, "low_c": 11.0}, headers=viewer_headers).status_code == 403
    assert client.post("/api/v1/alerts/1/ack", headers=viewer_headers).status_code == 403


def test_gateway_key_protection(client: TestClient):
    r_no_key = client.post("/api/v1/gateway/sync", json={"gw_id": "GW-01"})
    assert r_no_key.status_code == 401

    r_bad_key = client.post(
        "/api/v1/gateway/sync",
        json={"gw_id": "GW-01"},
        headers={"X-Gateway-Key": "wrong-key"},
    )
    assert r_bad_key.status_code == 401
