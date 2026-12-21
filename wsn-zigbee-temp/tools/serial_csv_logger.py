#!/usr/bin/env python3
"""
EE4552 - Công cụ thu thập Log CSV thô trực tiếp từ cổng USB Serial của Gateway ESP32-C6
Phục vụ các bài kiểm thử hiện trường (T2, T3, T4, T5, T6) ngay cả khi không có Wi-Fi/Server.

Ví dụ:
  python tools/serial_csv_logger.py --port COM6 --baud 115200 --out test_T3_2hop.csv --duration 300
"""
from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict


def main() -> None:
    ap = argparse.ArgumentParser(description="Capture [CSV_RAW] & [CSV_PING] from Gateway Serial")
    ap.add_argument("--port", required=True, help="Cổng COM của ESP32-C6 Gateway (vd: COM6)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--out", default="gateway_raw_log.csv", help="File CSV đầu ra")
    ap.add_argument("--duration", type=int, default=0, help="Thời gian thu (giây, 0 = cho tới khi Ctrl+C)")
    args = ap.parse_args()

    try:
        import serial  # pyserial (có sẵn trong môi trường ESP-IDF hoặc pip install pyserial)
    except ImportError:
        print("Vui lòng cài đặt pyserial: pip install pyserial", file=sys.stderr)
        sys.exit(1)

    seqs_by_node_boot: dict[tuple[int, int], list[int]] = defaultdict(list)
    rows = 0
    t_start = time.time()

    with serial.Serial(args.port, args.baud, timeout=1.0) as ser, open(
        args.out, "w", encoding="utf-8-sig", newline=""
    ) as fout:
        fout.write(
            "gw_rx_ms,node_id,role,short_addr,boot_id,seq,temp_c,hops,parent_short,parent_node_id,rssi,lqi,retry,flags\n"
        )
        print(f"Đang ghi log từ {args.port} -> {args.out} (Nhấn Ctrl+C để kết thúc)...")
        try:
            while True:
                if args.duration > 0 and (time.time() - t_start) >= args.duration:
                    break
                raw = ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").strip()
                if line.startswith("[CSV_RAW],"):
                    payload = line[len("[CSV_RAW],") :]
                    fout.write(payload + "\n")
                    fout.flush()
                    rows += 1
                    parts = payload.split(",")
                    if len(parts) >= 14:
                        nid = int(parts[1])
                        bid = int(parts[4])
                        seq = int(parts[5])
                        seqs_by_node_boot[(nid, bid)].append(seq)
                    print(f"[{rows:04d}] {payload}")
                elif line:
                    print(f"  log | {line}")
        except KeyboardInterrupt:
            pass

    print(f"\n=== TỔNG KẾT ĐỘ TIN CẬY PDR ({rows} bản tin đã lưu vào {args.out}) ===")
    for (nid, bid), seqs in sorted(seqs_by_node_boot.items()):
        uniq = sorted(set(seqs))
        expected = uniq[-1] - uniq[0] + 1
        pdr = (len(uniq) / expected * 100.0) if expected > 0 else 100.0
        print(f"  Node #{nid} (boot={bid}): nhận={len(uniq)}/{expected} gói -> PDR = {pdr:.2f}%")


if __name__ == "__main__":
    main()
