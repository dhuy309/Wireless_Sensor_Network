#!/usr/bin/env python3
"""
EE4552 - Test T7: Мо hình hóa & Ước lượng Tiêu thụ Năng lượng WSN Node
Phần cứng theo mạch nguyên lý:
  - MCU + RF : ESP32-H2-MINI-1-H4S (IEEE 802.15.4 @ 2.4 GHz)
  - Cảm biến : Microchip MCP9808-E/MS (0.2 mA active, 0.1 uA shutdown)
  - Nguồn LDO: Richtek RT9080-33GJ5 (Iq = 2.0 uA) + P-MOSFET AO3401A
  - Điểm đo  : Header J5 (nối tiếp V_IN_BUS -> LDO_IN)

Chạy:
  python tools/energy_model.py --capacity-mah 2000 --csv energy_T7.csv
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass


@dataclass
class HardwareCurrentProfile:
    # Datasheet typical values @ 3.3V (có thể ghi đè bằng số đo thực tế trên Header J5)
    i_ldo_iq_ma: float = 0.0020        # RT9080-33G quiescent current: 2 uA
    i_mcp_active_ma: float = 0.2000    # MCP9808 converting: 200 uA
    i_mcp_shdn_ma: float = 0.0001      # MCP9808 SHDN=1: 0.1 uA
    i_mcu_sleep_ma: float = 0.0180     # ESP32-H2 light sleep (RTC + RAM retention): ~18 uA
    i_mcu_cpu_ma: float = 13.5000      # ESP32-H2 CPU active (radio off): ~13.5 mA
    i_rf_tx_ma: float = 28.0000        # ESP32-H2 802.15.4 TX @ +5..+8 dBm: ~28 mA
    i_rf_rx_ma: float = 21.5000        # ESP32-H2 802.15.4 RX / CCA / ACK wait: ~21.5 mA

    # Durations per event (seconds)
    t_mcp_conv_s: float = 0.250        # MCP9808 0.0625 C conversion (MCU stays in tickless sleep!)
    t_i2c_wake_s: float = 0.004        # MCU awake for I2C wake + read + shutdown (~4 ms)
    t_tx_frame_s: float = 0.0045       # CSMA/CA CCA + 802.15.4 TX 39B payload (~4.5 ms)
    t_rx_ack_s: float = 0.0180         # Poll + RX MAC/APS/App ACK window (~18 ms)
    t_zed_poll_s: float = 0.0055       # Periodic MAC Data Request keep-alive poll (~5.5 ms)


def evaluate_leaf_zed(
    hw: HardwareCurrentProfile,
    sample_period_s: float,
    report_period_s: float,
    poll_period_s: float = 3.0,
    avg_retries: float = 0.1,
    battery_mah: float = 2000.0,
    derating: float = 0.85,
) -> dict:
    """Tính dòng trung bình và tuổi thọ pin cho Leaf (Sleepy End Device)."""
    # 1. Nền tảng luôn tiêu thụ (LDO Iq + MCP9808 SHDN + ESP32-H2 Light Sleep)
    i_base_ma = hw.i_ldo_iq_ma + hw.i_mcp_shdn_ma + hw.i_mcu_sleep_ma

    # 2. Chi phí lấy mẫu MCP9808 mỗi sample_period_s
    # Trong 250 ms chuyển đổi, MCU ngủ Light Sleep, chỉ có MCP9808 tiêu thụ 200 uA
    q_sample_mas = (
        hw.i_mcp_active_ma * hw.t_mcp_conv_s
        + (hw.i_mcu_cpu_ma - hw.i_mcu_sleep_ma) * hw.t_i2c_wake_s
    )
    i_sample_ma = q_sample_mas / sample_period_s

    # 3. Chi phí truyền gói báo cáo + (1 + avg_retries) lần phát & chờ ACK
    attempts = 1.0 + avg_retries
    q_report_mas = attempts * (
        (hw.i_rf_tx_ma - hw.i_mcu_sleep_ma) * hw.t_tx_frame_s
        + (hw.i_rf_rx_ma - hw.i_mcu_sleep_ma) * hw.t_rx_ack_s
    )
    i_report_ma = q_report_mas / report_period_s

    # 4. Chi phí MAC Data Request keep-alive poll của ZED
    q_poll_mas = (hw.i_rf_tx_ma * 0.35 + hw.i_rf_rx_ma * 0.65 - hw.i_mcu_sleep_ma) * hw.t_zed_poll_s
    i_poll_ma = (q_poll_mas / poll_period_s) if poll_period_s > 0 else 0.0

    i_avg_ma = i_base_ma + i_sample_ma + i_report_ma + i_poll_ma

    t_active_per_s = (
        (hw.t_i2c_wake_s / sample_period_s)
        + (attempts * (hw.t_tx_frame_s + hw.t_rx_ack_s) / report_period_s)
        + ((hw.t_zed_poll_s / poll_period_s) if poll_period_s > 0 else 0.0)
    )
    duty_cycle_pct = min(100.0, t_active_per_s * 100.0)

    usable_mah = battery_mah * derating
    life_hours = usable_mah / i_avg_ma
    return {
        "role": "Leaf (ZED Light-Sleep)",
        "sample_s": sample_period_s,
        "report_s": report_period_s,
        "poll_s": poll_period_s,
        "duty_pct": round(duty_cycle_pct, 4),
        "i_avg_ma": round(i_avg_ma, 4),
        "i_avg_ua": round(i_avg_ma * 1000.0, 1),
        "life_hours": round(life_hours, 1),
        "life_days": round(life_hours / 24.0, 1),
    }


def evaluate_relay_zr(
    hw: HardwareCurrentProfile,
    sample_period_s: float,
    report_period_s: float,
    forwarded_pkts_per_min: float = 6.0,
    battery_mah: float = 2000.0,
    derating: float = 0.85,
) -> dict:
    """Tính dòng trung bình cho Relay Router (luôn bật RX để chuyển tiếp đa chặng)."""
    tx_rate_per_s = (1.0 / report_period_s) + (forwarded_pkts_per_min / 60.0)
    t_tx_per_s = tx_rate_per_s * hw.t_tx_frame_s
    i_avg_ma = (
        hw.i_ldo_iq_ma
        + hw.i_mcp_active_ma
        + hw.i_rf_rx_ma * (1.0 - t_tx_per_s)
        + hw.i_rf_tx_ma * t_tx_per_s
    )
    usable_mah = battery_mah * derating
    life_hours = usable_mah / i_avg_ma
    return {
        "role": "Relay (ZR Always-On RX)",
        "sample_s": sample_period_s,
        "report_s": report_period_s,
        "poll_s": 0.0,
        "duty_pct": 100.0,
        "i_avg_ma": round(i_avg_ma, 4),
        "i_avg_ua": round(i_avg_ma * 1000.0, 1),
        "life_hours": round(life_hours, 1),
        "life_days": round(life_hours / 24.0, 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="EE4552 Test T7 WSN Energy Calculator")
    ap.add_argument("--capacity-mah", type=float, default=2000.0, help="Dung lượng pin (mAh)")
    ap.add_argument("--csv", type=str, default="", help="Đường dẫn xuất file CSV kết quả")
    args = ap.parse_args()

    hw = HardwareCurrentProfile()
    scenarios = [
        evaluate_leaf_zed(hw, sample_period_s=5,  report_period_s=10,  poll_period_s=3.0, battery_mah=args.capacity_mah),
        evaluate_leaf_zed(hw, sample_period_s=10, report_period_s=30,  poll_period_s=3.0, battery_mah=args.capacity_mah),
        evaluate_leaf_zed(hw, sample_period_s=20, report_period_s=60,  poll_period_s=5.0, battery_mah=args.capacity_mah),
        evaluate_leaf_zed(hw, sample_period_s=60, report_period_s=300, poll_period_s=15.0, battery_mah=args.capacity_mah),
        evaluate_relay_zr(hw, sample_period_s=10, report_period_s=30,  battery_mah=args.capacity_mah),
    ]

    print(f"=== EE4552 TEST T7: SO SÁNH TIÊU THỤ NĂNG LƯỢNG (Pin {args.capacity_mah:.0f} mAh, hiệu suất 85%) ===")
    header = f"{'Vai trò':<24} | {'T_smp':>5} | {'T_rep':>5} | {'T_poll':>6} | {'Duty(%)':>8} | {'I_avg(mA)':>9} | {'Tuổi thọ (ngày)':>15}"
    print(header)
    print("-" * len(header))
    for r in scenarios:
        print(
            f"{r['role']:<24} | {r['sample_s']:>4.0f}s | {r['report_s']:>4.0f}s | "
            f"{r['poll_s']:>5.1f}s | {r['duty_pct']:>8.4f} | {r['i_avg_ma']:>9.4f} | "
            f"{r['life_days']:>9.1f} ngày ({r['life_hours']:.0f}h)"
        )

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(scenarios[0].keys()))
            w.writeheader()
            w.writerows(scenarios)
        print(f"\nĐã lưu bảng kết quả CSV tại: {args.csv}")


if __name__ == "__main__":
    main()
