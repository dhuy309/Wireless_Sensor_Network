from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from app.services import watchdog
from app.timeutil import utcnow


def test_idempotent_ingest_and_multihop_topology(
    client: TestClient,
    gw_headers: dict[str, str],
    admin_headers: dict[str, str],
):
    base_ms = 1765950000000
    payload = {
        "gw_id": "GW-C6-01",
        "gw_epoch_ms": base_ms + 1000,
        "uptime_s": 500,
        "wifi_rssi": -53,
        "zb": {"pan_id": 12345, "channel": 25, "permit_join_s": 0, "nodes_known": 2},
        "nodes": [
            {
                "node_id": 1,
                "ieee": "60:55:f9:ff:fe:10:00:01",
                "short_addr": 0x1101,
                "role": "relay",
                "parent_short": 0x0000,
                "hops": 1,
                "rssi": -52,
                "lqi": 230,
                "online": True,
                "last_seen_ms": base_ms,
                "report_period_s": 30,
            },
            {
                "node_id": 3,
                "ieee": "60:55:f9:ff:fe:20:00:03",
                "short_addr": 0x2203,
                "role": "leaf",
                "parent_short": 0x1101,
                "hops": 2,
                "rssi": -64,
                "lqi": 205,
                "online": True,
                "last_seen_ms": base_ms,
                "report_period_s": 30,
            },
        ],
        "readings": [
            {
                "node_id": 1,
                "boot_id": 1,
                "seq": 10,
                "temp_c": 26.5,
                "flags": 32,
                "hops": 1,
                "parent_short": 0,
                "rssi": -52,
                "lqi": 230,
                "gw_rx_ms": base_ms,
            },
            {
                "node_id": 3,
                "boot_id": 1,
                "seq": 50,
                "temp_c": 25.44,
                "flags": 0,
                "hops": 2,
                "parent_short": 0x1101,
                "rssi": -64,
                "lqi": 205,
                "gw_rx_ms": base_ms,
            },
        ],
    }

    r1 = client.post("/api/v1/gateway/sync", json=payload, headers=gw_headers)
    assert r1.status_code == 200
    assert r1.json()["accepted"]["readings"] == 2
    assert r1.json()["accepted"]["duplicates"] == 0

    # Gửi lặp lại chính lô dữ liệu đó + 1 bản tin mới -> 2 trùng được bỏ qua êm, 1 mới được lưu
    payload["readings"].append(
        {
            "node_id": 3,
            "boot_id": 1,
            "seq": 51,
            "temp_c": 25.60,
            "flags": 0,
            "hops": 2,
            "parent_short": 0x1101,
            "gw_rx_ms": base_ms + 30000,
        }
    )
    r2 = client.post("/api/v1/gateway/sync", json=payload, headers=gw_headers)
    assert r2.status_code == 200
    assert r2.json()["accepted"]["readings"] == 1
    assert r2.json()["accepted"]["duplicates"] == 2

    # Kiểm tra Topology phân giải parent_short 0x1101 -> parent_node_id = 1
    topo = client.get("/api/v1/topology", headers=admin_headers).json()
    assert topo["gateway"]["gw_id"] == "GW-C6-01"
    links = {(lk["child"], lk["parent"]) for lk in topo["links"]}
    assert (1, 0) in links
    assert (3, 1) in links


def test_temperature_alert_hysteresis_and_ack(
    client: TestClient,
    gw_headers: dict[str, str],
    admin_headers: dict[str, str],
):
    base_ms = 1765951000000

    def send_temp(seq: int, temp: float):
        res = client.post(
            "/api/v1/gateway/sync",
            headers=gw_headers,
            json={
                "gw_id": "GW-C6-01",
                "gw_epoch_ms": base_ms + seq * 1000,
                "readings": [
                    {
                        "node_id": 4,
                        "boot_id": 1,
                        "seq": seq,
                        "temp_c": temp,
                        "gw_rx_ms": base_ms + seq * 1000,
                    }
                ],
            },
        )
        assert res.status_code == 200

    # 1) 35.6°C >= 35.0°C -> mở 1 cảnh báo temp_high
    send_temp(1, 35.6)
    open_alerts = client.get("/api/v1/alerts?state=open", headers=admin_headers).json()["items"]
    assert len(open_alerts) == 1
    alert_id = open_alerts[0]["id"]
    assert open_alerts[0]["type"] == "temp_high"

    # 2) 36.2°C -> cập nhật peak value, KHÔNG mở cảnh báo thứ 2
    send_temp(2, 36.2)
    open_alerts = client.get("/api/v1/alerts?state=open", headers=admin_headers).json()["items"]
    assert len(open_alerts) == 1
    assert open_alerts[0]["value"] == 36.2

    # 3) 34.7°C (vẫn >= 35.0 - 0.5 = 34.5°C trong dải hysteresis) -> cảnh báo VẪN MỞ
    send_temp(3, 34.7)
    open_alerts = client.get("/api/v1/alerts?state=open", headers=admin_headers).json()["items"]
    assert len(open_alerts) == 1

    # Admin xác nhận (Ack) cảnh báo
    ack = client.post(f"/api/v1/alerts/{alert_id}/ack", headers=admin_headers)
    assert ack.status_code == 200
    assert ack.json()["acked"] is True
    assert ack.json()["acked_by"] == "admin"

    # 4) 34.2°C (< 34.5°C, thoát vùng hysteresis) -> tự động đóng cảnh báo
    send_temp(4, 34.2)
    open_alerts = client.get("/api/v1/alerts?state=open", headers=admin_headers).json()["items"]
    assert len(open_alerts) == 0

    all_alerts = client.get("/api/v1/alerts?state=all", headers=admin_headers).json()["items"]
    assert len(all_alerts) == 1
    assert all_alerts[0]["state"] == "closed"


def test_watchdog_relay_lost_and_recovery(
    client: TestClient,
    gw_headers: dict[str, str],
    admin_headers: dict[str, str],
):
    base_ms = 1765952000000
    client.post(
        "/api/v1/gateway/sync",
        headers=gw_headers,
        json={
            "gw_id": "GW-C6-01",
            "gw_epoch_ms": base_ms,
            "readings": [
                {
                    "node_id": 2,
                    "role": "relay",
                    "boot_id": 1,
                    "seq": 1,
                    "temp_c": 27.0,
                    "period_s": 20,
                    "hops": 1,
                    "gw_rx_ms": base_ms,
                }
            ],
        },
    )

    # Quá 3 * 20 + 15 = 75 giây không có tin mới -> watchdog đánh dấu offline + mở relay_lost
    future = utcnow() + timedelta(seconds=90)
    res = watchdog.run_once(now=future)
    assert res["offline"] == 1

    alerts = client.get("/api/v1/alerts?state=open", headers=admin_headers).json()["items"]
    types = {a["type"] for a in alerts if a["node_id"] == 2}
    assert "node_offline" in types
    assert "relay_lost" in types

    # Relay gửi dữ liệu trở lại -> tự đóng cả node_offline và relay_lost
    client.post(
        "/api/v1/gateway/sync",
        headers=gw_headers,
        json={
            "gw_id": "GW-C6-01",
            "gw_epoch_ms": base_ms + 95000,
            "readings": [
                {
                    "node_id": 2,
                    "role": "relay",
                    "boot_id": 1,
                    "seq": 2,
                    "temp_c": 27.1,
                    "period_s": 20,
                    "hops": 1,
                    "gw_rx_ms": base_ms + 95000,
                }
            ],
        },
    )
    alerts_after = client.get("/api/v1/alerts?state=open", headers=admin_headers).json()["items"]
    assert [a for a in alerts_after if a["node_id"] == 2] == []
