"""Giả lập Gateway ESP32-C6 đồng bộ với Server qua POST /api/v1/gateway/sync.

Mô hình mạng 5 nút chuẩn đề tài EE4552:
  - Node 1: Relay Router (ESP32-H2), 1-hop về Gateway (0x0000)
  - Node 2: Relay Router (ESP32-H2), 1-hop về Gateway (0x0000)
  - Node 3: Leaf Sleepy End Device (ESP32-H2), 2-hop qua Relay 1
  - Node 4: Leaf Sleepy End Device (ESP32-H2), 2-hop qua Relay 2
  - Node 5: Leaf Sleepy End Device (ESP32-H2), 2-hop qua Relay 2

Hỗ trợ:
  - Mất gói ngẫu nhiên (--loss) làm tăng seq trên node để kiểm thử PDR theo gap seq.
  - Kịch bản ngắt Relay (--kill-relay) mô phỏng đứt Relay & tự chữa lành định tuyến lại sang Relay còn sống (Bài T6).
  - Xử lý đầy đủ lệnh downlink từ Server (set_config, ping, permit_join, identify) và trả cmd_acks + pings.
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import load_dotenv

SERVER_DIR = Path(__file__).resolve().parent.parent
load_dotenv(SERVER_DIR / ".env")

FLAG_TEMP_HIGH = 1 << 0
FLAG_TEMP_LOW = 1 << 1
FLAG_SENSOR_ERR = 1 << 2
FLAG_HW_ALERT = 1 << 3
FLAG_LATE = 1 << 4
FLAG_IS_RELAY = 1 << 5


@dataclass
class SimNode:
    node_id: int
    role: str  # "relay" | "leaf"
    ieee: str
    short_addr: int
    parent_node_id: int  # 0 = gateway
    parent_short: int
    hops: int
    base_temp_c: float
    boot_id: int = 1
    seq: int = 0
    online: bool = True
    killed: bool = False
    report_period_s: int = 30
    sample_period_s: int = 10
    alert_high_c: float = 35.0
    alert_low_c: float = 10.0
    rssi: int = -56
    lqi: int = 228
    last_tx_mono: float = 0.0
    last_seen_ms: int = 0
    buffered_readings: list[dict[str, Any]] = field(default_factory=list)


def build_default_nodes(now_ms: int, sim_period_s: int) -> dict[int, SimNode]:
    return {
        1: SimNode(
            node_id=1,
            role="relay",
            ieee="60:55:f9:ff:fe:10:00:01",
            short_addr=0x1101,
            parent_node_id=0,
            parent_short=0x0000,
            hops=1,
            base_temp_c=27.2,
            rssi=-52,
            lqi=236,
            report_period_s=sim_period_s,
            last_seen_ms=now_ms,
        ),
        2: SimNode(
            node_id=2,
            role="relay",
            ieee="60:55:f9:ff:fe:10:00:02",
            short_addr=0x1102,
            parent_node_id=0,
            parent_short=0x0000,
            hops=1,
            base_temp_c=27.8,
            rssi=-55,
            lqi=228,
            report_period_s=sim_period_s,
            last_seen_ms=now_ms,
        ),
        3: SimNode(
            node_id=3,
            role="leaf",
            ieee="60:55:f9:ff:fe:20:00:03",
            short_addr=0x2203,
            parent_node_id=1,
            parent_short=0x1101,
            hops=2,
            base_temp_c=25.4,
            rssi=-63,
            lqi=206,
            report_period_s=sim_period_s,
            last_seen_ms=now_ms,
        ),
        4: SimNode(
            node_id=4,
            role="leaf",
            ieee="60:55:f9:ff:fe:20:00:04",
            short_addr=0x2204,
            parent_node_id=2,
            parent_short=0x1102,
            hops=2,
            base_temp_c=26.1,
            rssi=-65,
            lqi=198,
            report_period_s=sim_period_s,
            last_seen_ms=now_ms,
        ),
        5: SimNode(
            node_id=5,
            role="leaf",
            ieee="60:55:f9:ff:fe:20:00:05",
            short_addr=0x2205,
            parent_node_id=2,
            parent_short=0x1102,
            hops=2,
            base_temp_c=24.9,
            rssi=-68,
            lqi=190,
            report_period_s=sim_period_s,
            last_seen_ms=now_ms,
        ),
    }


def parse_kill_relay(spec: Optional[str]) -> Optional[tuple[int, float]]:
    """Chấp nhận '10' (tắt Relay 1 ở giây thứ 10) hoặc '2:15' (tắt Relay 2 ở giây thứ 15)."""
    if not spec:
        return None
    s = spec.strip()
    if ":" in s:
        nid_s, sec_s = s.split(":", 1)
        return int(nid_s), float(sec_s)
    return 1, float(s)


def sample_node_reading(node: SimNode, elapsed_s: float, now_ms: int, late: bool = False) -> dict[str, Any]:
    node.seq += 1
    wave = 1.4 * math.sin(elapsed_s / 18.0 + node.node_id)
    noise = random.uniform(-0.18, 0.18)
    temp_c = round(node.base_temp_c + wave + noise, 2)

    flags = FLAG_IS_RELAY if node.role == "relay" else 0
    if temp_c >= node.alert_high_c:
        flags |= FLAG_TEMP_HIGH | FLAG_HW_ALERT
    elif temp_c <= node.alert_low_c:
        flags |= FLAG_TEMP_LOW | FLAG_HW_ALERT
    if late:
        flags |= FLAG_LATE

    node.rssi = max(-88, min(-42, node.rssi + random.randint(-2, 2)))
    node.lqi = max(90, min(255, node.lqi + random.randint(-5, 5)))
    retry = 1 if random.random() < 0.14 else 0

    return {
        "node_id": node.node_id,
        "ieee": node.ieee,
        "short_addr": node.short_addr,
        "role": node.role,
        "boot_id": node.boot_id,
        "seq": node.seq,
        "node_uptime_ms": int(elapsed_s * 1000) + 10_000,
        "temp_c": temp_c,
        "flags": flags,
        "retry": retry,
        "period_s": max(5, node.report_period_s),
        "hops": node.hops,
        "parent_short": node.parent_short,
        "parent_node_id": node.parent_node_id,
        "rssi": node.rssi,
        "lqi": node.lqi,
        "gw_rx_ms": now_ms,
    }


def node_snapshot(node: SimNode) -> dict[str, Any]:
    return {
        "node_id": node.node_id,
        "ieee": node.ieee,
        "short_addr": node.short_addr,
        "role": node.role,
        "parent_short": node.parent_short,
        "parent_node_id": node.parent_node_id,
        "hops": node.hops,
        "lqi": node.lqi,
        "rssi": node.rssi,
        "online": node.online,
        "last_seen_ms": node.last_seen_ms,
        "report_period_s": max(5, node.report_period_s),
        "sample_period_s": max(2, node.sample_period_s),
        "alert_high_c": node.alert_high_c,
        "alert_low_c": node.alert_low_c,
        "fw": "1.0.0-sim",
    }


def run_simulator(args: argparse.Namespace) -> int:
    url = args.server.rstrip("/") + "/api/v1/gateway/sync"
    headers = {"X-Gateway-Key": args.key, "Content-Type": "application/json"}
    sim_period_int = max(5, int(round(args.period)))

    start_mono = time.monotonic()
    now_ms = int(time.time() * 1000)
    nodes = build_default_nodes(now_ms, sim_period_int)
    kill_spec = parse_kill_relay(args.kill_relay)
    kill_triggered = False
    reroute_done = False

    pending_events: list[dict[str, Any]] = [
        {"ts_ms": now_ms, "type": "gw_boot", "node_id": None, "detail": "ESP32-C6 Zigbee Coordinator booted"},
    ]
    for n in nodes.values():
        pending_events.append(
            {
                "ts_ms": now_ms,
                "type": "node_joined",
                "node_id": n.node_id,
                "detail": f"{n.role} joined via parent {n.parent_node_id} ({n.hops}-hop)",
            }
        )

    pending_pings: list[dict[str, Any]] = []
    pending_acks: list[dict[str, Any]] = []
    permit_join_until = 0.0
    ping_token = 100
    cycle = 0

    print(
        f"[SIM] Bắt đầu giả lập Gateway {args.gw_id} -> {url} "
        f"(period={args.period}s, loss={args.loss:.1%}, duration={args.duration}s, kill_relay={args.kill_relay})"
    )

    session = requests.Session()
    try:
        while True:
            cycle += 1
            mono = time.monotonic()
            elapsed = mono - start_mono
            now_ms = int(time.time() * 1000)

            # 1. Xử lý kịch bản ngắt Relay (T6: tự định tuyến lại sang Relay còn sống)
            if kill_spec is not None:
                kill_nid, kill_at_s = kill_spec
                target_relay = nodes.get(kill_nid)
                if target_relay and not kill_triggered and elapsed >= kill_at_s:
                    kill_triggered = True
                    target_relay.killed = True
                    target_relay.online = False
                    print(f"[SIM] >>> NGẮT RELAY Node #{kill_nid} tại t={elapsed:.1f}s!")
                    pending_events.append(
                        {
                            "ts_ms": now_ms,
                            "type": "relay_lost",
                            "node_id": kill_nid,
                            "detail": f"Relay #{kill_nid} mất nguồn / mất kết nối vô tuyến",
                        }
                    )
                    # Các nút Leaf con của Relay bị ngắt lưu đệm 1 bản tin trước khi chuyển sang Relay kia
                    for child in nodes.values():
                        if child.role == "leaf" and child.parent_node_id == kill_nid and not child.killed:
                            pkt = sample_node_reading(child, elapsed, now_ms, late=True)
                            child.buffered_readings.append(pkt)

                # Ở chu kỳ kế tiếp sau khi mất Relay, Leaf tự động tìm Relay còn sống (hoặc về thẳng GW nếu hết Relay)
                if kill_triggered and not reroute_done and elapsed >= kill_at_s + max(0.5, args.period * 0.8):
                    reroute_done = True
                    alt_relay = next(
                        (r for r in nodes.values() if r.role == "relay" and not r.killed and r.online),
                        None,
                    )
                    for child in nodes.values():
                        if child.role == "leaf" and child.parent_node_id == kill_nid and not child.killed:
                            old_p = child.parent_node_id
                            if alt_relay is not None:
                                child.parent_node_id = alt_relay.node_id
                                child.parent_short = alt_relay.short_addr
                                child.hops = 2
                                child.rssi = max(-85, child.rssi - 4)
                            else:
                                child.parent_node_id = 0
                                child.parent_short = 0x0000
                                child.hops = 1
                            detail = (
                                f"tự chữa lành Zigbee Mesh: chuyển parent #{old_p} -> #{child.parent_node_id} "
                                f"({child.hops}-hop)"
                            )
                            print(f"[SIM] >>> REROUTE Node #{child.node_id}: {detail}")
                            pending_events.append(
                                {
                                    "ts_ms": now_ms,
                                    "type": "route_changed",
                                    "node_id": child.node_id,
                                    "detail": detail,
                                }
                            )

            # 2. Thu thập bản tin nhiệt độ của các node đang sống
            batch_readings: list[dict[str, Any]] = []
            for n in nodes.values():
                if n.killed or not n.online:
                    continue
                parent_dead = (
                    n.parent_node_id != 0
                    and nodes.get(n.parent_node_id) is not None
                    and not nodes[n.parent_node_id].online
                )
                if parent_dead:
                    continue

                # Xả các bản tin lưu đệm (LATE) sau khi đã chuyển tuyến thành công
                if n.buffered_readings:
                    for b_pkt in n.buffered_readings:
                        b_pkt["parent_short"] = n.parent_short
                        b_pkt["parent_node_id"] = n.parent_node_id
                        b_pkt["hops"] = n.hops
                        batch_readings.append(b_pkt)
                    n.buffered_readings.clear()

                pkt = sample_node_reading(n, elapsed, now_ms, late=False)
                n.last_seen_ms = now_ms
                # Mô phỏng rớt gói vô tuyến (seq đã tăng nhưng gói không tới Gateway)
                if args.loss > 0 and random.random() < args.loss:
                    continue
                batch_readings.append(pkt)

            pj_rem = max(0, int(round(permit_join_until - mono)))
            payload = {
                "gw_id": args.gw_id,
                "gw_epoch_ms": now_ms,
                "uptime_s": int(elapsed) + 60,
                "wifi_rssi": random.randint(-58, -48),
                "zb": {
                    "pan_id": 0x3039,
                    "channel": 25,
                    "permit_join_s": pj_rem,
                    "nodes_known": len(nodes),
                },
                "readings": batch_readings,
                "nodes": [node_snapshot(n) for n in nodes.values()],
                "events": pending_events,
                "pings": pending_pings,
                "cmd_acks": pending_acks,
            }

            try:
                resp = session.post(url, json=payload, headers=headers, timeout=10)
                resp.raise_for_status()
                body = resp.json()
            except Exception as exc:
                print(f"[SIM] Lỗi kết nối tới Server ({exc}) — sẽ thử lại ở chu kỳ sau", file=sys.stderr)
                body = None

            if body is not None:
                pending_events = []
                pending_pings = []
                pending_acks = []
                acc = body.get("accepted", {})
                cmds = body.get("commands", [])
                print(
                    f"[SIM] Cycle #{cycle:03d} | t={elapsed:5.1f}s | sent_readings={len(batch_readings)} "
                    f"| accepted={acc.get('readings', 0)} dup={acc.get('duplicates', 0)} | cmds={len(cmds)}"
                )

                # 3. Thực thi các lệnh downlink từ Server
                ack_ts_ms = int(time.time() * 1000)
                for cmd in cmds:
                    cid = cmd.get("cmd_id")
                    ctype = cmd.get("type")
                    cnid = cmd.get("node_id")
                    params = cmd.get("params") or {}
                    print(f"[SIM]   <- Nhận lệnh #{cid}: type={ctype} node_id={cnid} params={params}")

                    if ctype == "permit_join":
                        secs = int(params.get("seconds", 120))
                        target = params.get("target", "gateway")
                        if target == "node" and cnid in nodes and nodes[cnid].killed:
                            pending_acks.append(
                                {"cmd_id": cid, "status": "fail", "detail": f"Relay #{cnid} không phản hồi"}
                            )
                            continue
                        permit_join_until = time.monotonic() + secs
                        pending_events.append(
                            {
                                "ts_ms": ack_ts_ms,
                                "type": "permit_join",
                                "node_id": cnid,
                                "detail": f"Mở permit_join {secs}s tại {target}" + (f" #{cnid}" if cnid else ""),
                            }
                        )
                        pending_acks.append({"cmd_id": cid, "status": "ok", "detail": f"permit_join={secs}s"})

                    elif ctype == "set_config":
                        target_node = nodes.get(cnid) if cnid is not None else None
                        if target_node is None or target_node.killed or not target_node.online:
                            pending_acks.append(
                                {"cmd_id": cid, "status": "fail", "detail": f"Node #{cnid} offline"}
                            )
                            continue
                        for k in ("report_period_s", "sample_period_s", "alert_high_c", "alert_low_c"):
                            if params.get(k) is not None:
                                setattr(target_node, k, params[k])
                        pending_acks.append({"cmd_id": cid, "status": "ok", "detail": "ZCL config updated"})

                    elif ctype == "ping":
                        target_node = nodes.get(cnid) if cnid is not None else None
                        cnt = max(1, min(50, int(params.get("count", 5))))
                        if target_node is None or target_node.killed or not target_node.online:
                            for i in range(cnt):
                                ping_token += 1
                                pending_pings.append(
                                    {
                                        "ts_ms": ack_ts_ms + i * 20,
                                        "node_id": cnid or 0,
                                        "token": ping_token,
                                        "rtt_ms": None,
                                        "aps_ack_ms": None,
                                        "hops": target_node.hops if target_node else None,
                                        "ok": False,
                                    }
                                )
                            pending_acks.append(
                                {"cmd_id": cid, "status": "fail", "detail": f"Node #{cnid} timeout"}
                            )
                        else:
                            for i in range(cnt):
                                ping_token += 1
                                lost = args.loss > 0 and random.random() < args.loss
                                base_rtt = 18.0 if target_node.hops == 1 else 39.5
                                rtt = None if lost else round(base_rtt + random.uniform(-3.5, 9.5), 1)
                                aps = None if lost else round(rtt * 0.46, 1)
                                pending_pings.append(
                                    {
                                        "ts_ms": ack_ts_ms + i * 25,
                                        "node_id": target_node.node_id,
                                        "token": ping_token,
                                        "rtt_ms": rtt,
                                        "aps_ack_ms": aps,
                                        "hops": target_node.hops,
                                        "ok": not lost,
                                    }
                                )
                            pending_acks.append(
                                {"cmd_id": cid, "status": "ok", "detail": f"sent {cnt} pings"}
                            )

                    elif ctype == "identify":
                        target_node = nodes.get(cnid) if cnid is not None else None
                        if target_node is None or target_node.killed or not target_node.online:
                            pending_acks.append(
                                {"cmd_id": cid, "status": "fail", "detail": f"Node #{cnid} offline"}
                            )
                        else:
                            secs = int(params.get("seconds", 10))
                            pending_events.append(
                                {
                                    "ts_ms": ack_ts_ms,
                                    "type": "info",
                                    "node_id": cnid,
                                    "detail": f"Identify nháy LED trong {secs}s",
                                }
                            )
                            pending_acks.append({"cmd_id": cid, "status": "ok", "detail": f"identify {secs}s"})
                    else:
                        pending_acks.append({"cmd_id": cid, "status": "fail", "detail": "unknown command"})

            if args.duration > 0 and (time.monotonic() - start_mono) >= args.duration:
                # Nếu vừa nhận lệnh ở chu kỳ cuối, gửi nốt 1 gói trả cmd_acks/pings trước khi thoát
                if pending_acks or pending_pings or pending_events:
                    final_ms = int(time.time() * 1000)
                    try:
                        session.post(
                            url,
                            json={
                                "gw_id": args.gw_id,
                                "gw_epoch_ms": final_ms,
                                "uptime_s": int(time.monotonic() - start_mono) + 61,
                                "wifi_rssi": -52,
                                "zb": {"pan_id": 0x3039, "channel": 25, "permit_join_s": 0, "nodes_known": len(nodes)},
                                "readings": [],
                                "nodes": [node_snapshot(n) for n in nodes.values()],
                                "events": pending_events,
                                "pings": pending_pings,
                                "cmd_acks": pending_acks,
                            },
                            headers=headers,
                            timeout=5,
                        )
                    except Exception:
                        pass
                print("[SIM] Hoàn tất thời lượng giả lập.")
                break

            time.sleep(max(0.2, args.period))
    except KeyboardInterrupt:
        print("\n[SIM] Dừng giả lập theo yêu cầu người dùng.")
    finally:
        session.close()
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Công cụ giả lập Gateway ESP32-C6 cho WSN Zigbee Server")
    p.add_argument(
        "--server",
        default=os.environ.get("WSN_SERVER_URL", "http://127.0.0.1:8000"),
        help="Địa chỉ HTTP của FastAPI Server (mặc định: http://127.0.0.1:8000)",
    )
    p.add_argument(
        "--key",
        default=os.environ.get("GATEWAY_API_KEY", "change-me-gateway-key"),
        help="Giá trị X-Gateway-Key khớp cấu hình server",
    )
    p.add_argument("--gw-id", default="GW-C6-01", help="Mã định danh Gateway")
    p.add_argument("--period", type=float, default=5.0, help="Chu kỳ đồng bộ tính bằng giây (mặc định: 5.0)")
    p.add_argument("--loss", type=float, default=0.03, help="Tỷ lệ rớt gói vô tuyến 0.0..1.0 (mặc định: 0.03)")
    p.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Tổng thời gian chạy (giây); 0 = chạy liên tục tới khi nhấn Ctrl+C",
    )
    p.add_argument(
        "--kill-relay",
        default=None,
        help="Mô phỏng ngắt Relay để demo tự chữa lành T6: truyền '10' (ngắt Relay 1 ở giây 10) hoặc '2:15' (ngắt Relay 2 ở giây 15)",
    )
    return p


if __name__ == "__main__":
    raise SystemExit(run_simulator(build_arg_parser().parse_args()))
