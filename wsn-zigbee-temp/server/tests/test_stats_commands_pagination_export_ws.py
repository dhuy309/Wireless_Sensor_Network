from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from starlette.websockets import WebSocketDisconnect


def test_pdr_seq_gaps_and_ping_stats(
    client: TestClient,
    gw_headers: dict[str, str],
    admin_headers: dict[str, str],
):
    base_ms = 1765953000000
    # Boot 1: seq = [10, 11, 14, 15, 18] -> expected=9 (10..18), received=5, gap_count=2 (11->14 và 15->18)
    # Boot 2: seq = [1, 2, 3] -> expected=3, received=3, gap_count=0
    # Tổng Node 3: expected=12, received=8, lost=4, gap_count=2, pdr_pct=66.67
    readings = [
        {"node_id": 3, "boot_id": 1, "seq": s, "temp_c": 25.0, "retry": 1, "hops": 2, "rssi": -60, "lqi": 200, "gw_rx_ms": base_ms + i * 1000}
        for i, s in enumerate([10, 11, 14, 15, 18])
    ] + [
        {"node_id": 3, "boot_id": 2, "seq": s, "temp_c": 25.5, "retry": 0, "hops": 2, "rssi": -62, "lqi": 210, "gw_rx_ms": base_ms + (10 + i) * 1000}
        for i, s in enumerate([1, 2, 3])
    ]

    pings = [
        {"ts_ms": base_ms + 100, "node_id": 3, "token": 1, "rtt_ms": 30.0, "aps_ack_ms": 14.0, "hops": 2, "ok": True},
        {"ts_ms": base_ms + 200, "node_id": 3, "token": 2, "rtt_ms": 40.0, "aps_ack_ms": 18.0, "hops": 2, "ok": True},
        {"ts_ms": base_ms + 300, "node_id": 3, "token": 3, "rtt_ms": 50.0, "aps_ack_ms": 22.0, "hops": 2, "ok": True},
        {"ts_ms": base_ms + 400, "node_id": 3, "token": 4, "rtt_ms": 80.0, "aps_ack_ms": 35.0, "hops": 2, "ok": True},
        {"ts_ms": base_ms + 500, "node_id": 3, "token": 5, "rtt_ms": None, "aps_ack_ms": None, "hops": 2, "ok": False},
    ]

    sync = client.post(
        "/api/v1/gateway/sync",
        headers=gw_headers,
        json={"gw_id": "GW-C6-01", "gw_epoch_ms": base_ms + 20000, "readings": readings, "pings": pings},
    )
    assert sync.status_code == 200

    net = client.get("/api/v1/stats/network", headers=admin_headers).json()
    n3 = next(n for n in net["nodes"] if n["node_id"] == 3)
    assert n3["expected"] == 12
    assert n3["received"] == 8
    assert n3["lost"] == 4
    assert n3["gap_count"] == 2
    assert n3["pdr_pct"] == 66.67
    assert n3["hops"] == 2

    ps = client.get("/api/v1/stats/pings?node_id=3&limit=20", headers=admin_headers).json()
    assert ps["n"] == 5
    assert ps["loss_pct"] == 20.0
    assert ps["avg"] == 50.0
    assert ps["p50"] == 45.0
    assert ps["max"] == 80.0
    assert len(ps["items"]) == 5


def test_downlink_command_queue_and_acks(
    client: TestClient,
    gw_headers: dict[str, str],
    admin_headers: dict[str, str],
):
    # Tạo trước node 3
    base_ms = 1765954000000
    client.post(
        "/api/v1/gateway/sync",
        headers=gw_headers,
        json={
            "gw_id": "GW-C6-01",
            "gw_epoch_ms": base_ms,
            "nodes": [{"node_id": 3, "role": "leaf", "online": True, "last_seen_ms": base_ms}],
        },
    )

    c1 = client.post(
        "/api/v1/nodes/3/config",
        headers=admin_headers,
        json={"report_period_s": 60, "sample_period_s": 15},
    )
    assert c1.status_code == 200
    cmd1_id = c1.json()["cmd_id"]

    c2 = client.post("/api/v1/nodes/3/ping", headers=admin_headers, json={"count": 4})
    assert c2.status_code == 200
    cmd2_id = c2.json()["cmd_id"]

    c3 = client.post(
        "/api/v1/network/permit-join",
        headers=admin_headers,
        json={"seconds": 120, "target": "node", "node_id": 1},
    )
    assert c3.status_code == 200
    cmd3_id = c3.json()["cmd_id"]

    # Lần sync 1: Gateway nhận đúng 3 lệnh (chuyển sang sent)
    s1 = client.post("/api/v1/gateway/sync", headers=gw_headers, json={"gw_id": "GW-C6-01"}).json()
    assert [c["cmd_id"] for c in s1["commands"]] == [cmd1_id, cmd2_id, cmd3_id]

    # Lần sync 2: Không trả trùng lệnh đã sent; đồng thời gửi cmd_acks cho cmd1 & cmd2
    s2 = client.post(
        "/api/v1/gateway/sync",
        headers=gw_headers,
        json={
            "gw_id": "GW-C6-01",
            "cmd_acks": [
                {"cmd_id": cmd1_id, "status": "ok", "detail": "applied"},
                {"cmd_id": cmd2_id, "status": "fail", "detail": "no ack"},
            ],
        },
    ).json()
    assert s2["commands"] == []

    cmds = {c["cmd_id"]: c for c in client.get("/api/v1/commands", headers=admin_headers).json()["items"]}
    assert cmds[cmd1_id]["status"] == "ok"
    assert cmds[cmd2_id]["status"] == "fail"
    assert cmds[cmd3_id]["status"] == "sent"

    # Node 3 đã được cập nhật report_period_s = 60 sau khi ACK ok
    n3 = client.get("/api/v1/nodes/3", headers=admin_headers).json()
    assert n3["report_period_s"] == 60
    assert n3["sample_period_s"] == 15


def test_cursor_pagination_series_downsample_and_exports(
    client: TestClient,
    gw_headers: dict[str, str],
    admin_headers: dict[str, str],
):
    base_ms = 1765955000000
    readings = [
        {
            "node_id": 5,
            "boot_id": 1,
            "seq": i + 1,
            "temp_c": round(24.0 + (i % 10) * 0.25, 2),
            "flags": 0,
            "hops": 2,
            "gw_rx_ms": base_ms + i * 1000,
        }
        for i in range(115)
    ]
    r = client.post(
        "/api/v1/gateway/sync",
        headers=gw_headers,
        json={
            "gw_id": "GW-C6-01",
            "gw_epoch_ms": base_ms + 120000,
            "readings": readings,
            "events": [{"ts_ms": base_ms, "type": "route_changed", "node_id": 5, "detail": "chuyển sang Relay 2"}],
        },
    )
    assert r.status_code == 200

    # Cursor pagination: 50 + 50 + 15 = 115, thứ tự giảm dần nghiêm ngặt theo id
    collected_ids: list[int] = []
    before_id = None
    pages = 0
    while True:
        pages += 1
        qs = "?limit=50" + (f"&before_id={before_id}" if before_id else "")
        res = client.get(f"/api/v1/nodes/5/readings{qs}", headers=admin_headers).json()
        page_ids = [it["id"] for it in res["items"]]
        collected_ids.extend(page_ids)
        before_id = res["next_before_id"]
        if before_id is None:
            break

    assert pages == 3
    assert len(collected_ids) == 115
    assert collected_ids == sorted(collected_ids, reverse=True)

    # Series downsampling <= max_points=25
    series = client.get("/api/v1/nodes/5/series?max_points=25", headers=admin_headers).json()
    assert len(series["points"]) <= 25
    assert sum(p["count"] for p in series["points"]) == 115
    for p in series["points"]:
        assert p["min_c"] <= p["avg_c"] <= p["max_c"]

    # Export CSV có UTF-8 BOM
    csv_res = client.get("/api/v1/export/readings.csv?node_id=5", headers=admin_headers)
    assert csv_res.status_code == 200
    assert csv_res.content.startswith(b"\xef\xbb\xbf")
    text = csv_res.content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == 115
    assert rows[0]["seq"] == "1"

    ev_csv = client.get("/api/v1/export/events.csv", headers=admin_headers)
    assert ev_csv.status_code == 200
    assert ev_csv.content.startswith(b"\xef\xbb\xbf")
    assert "chuyển sang Relay 2" in ev_csv.content.decode("utf-8-sig")

    # Export XLSX (openpyxl write_only)
    xlsx_res = client.get("/api/v1/export/readings.xlsx?node_id=5", headers=admin_headers)
    assert xlsx_res.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_res.content), read_only=True)
    ws = wb["Readings"]
    xlsx_rows = list(ws.iter_rows(values_only=True))
    assert len(xlsx_rows) == 116  # 1 dòng tiêu đề + 115 bản ghi
    wb.close()


def test_websocket_live_push(
    client: TestClient,
    gw_headers: dict[str, str],
    admin_token: str,
):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/live?token=invalid-jwt"):
            pass

    with client.websocket_connect(f"/ws/live?token={admin_token}") as ws:
        client.post(
            "/api/v1/gateway/sync",
            headers=gw_headers,
            json={
                "gw_id": "GW-C6-01",
                "gw_epoch_ms": 1765956000000,
                "readings": [
                    {
                        "node_id": 1,
                        "boot_id": 1,
                        "seq": 1,
                        "temp_c": 37.5,
                        "gw_rx_ms": 1765956000000,
                    }
                ],
            },
        )
        received_types = set()
        for _ in range(4):
            msg = ws.receive_json()
            received_types.add(msg["type"])
            if {"reading", "alert", "node"}.issubset(received_types):
                break
        assert "reading" in received_types
        assert "alert" in received_types
        assert "node" in received_types
