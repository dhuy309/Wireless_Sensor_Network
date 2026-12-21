# Firmware ESP-IDF cho Hệ thống WSN Zigbee (EE4552)

Thư mục này chứa toàn bộ mã nguồn nhúng viết trên **ESP-IDF v5.5.x** + **ESP-Zigbee-SDK (`esp-zigbee-lib` ~1.6.9, `esp-zboss-lib` ~1.6.9)**, được tổ chức phân tách theo từng module/component độc lập để dễ bảo trì và mở rộng.

---

## 1. Kiến trúc Module Firmware

```text
firmware/
├── build_all.bat / build_all.ps1       # Script tự động build & nạp cho cả 5 Node + Gateway
├── components/                         # Component dùng chung cho cả Node & Gateway
│   ├── wsn_proto/                      # Khung tin nhị phân (39B Telemetry, ACK, Config, Ping, CRC-8)
│   └── wsn_backoff/                    # Tránh xung đột tầng ứng dụng: Periodic Jitter + Truncated BEB
├── node/                               # Firmware cho 5 Node Cảm biến (ESP32-H2-MINI-1-H4S + MCP9808)
│   ├── profiles/
│   │   ├── relay1.defaults             # Node 1: Zigbee Router (Relay #1, RX luôn bật)
│   │   ├── relay2.defaults             # Node 2: Zigbee Router (Relay #2, RX luôn bật)
│   │   ├── leaf3.defaults              # Node 3: Sleepy End Device (Leaf #1, Light Sleep + SHDN)
│   │   ├── leaf4.defaults              # Node 4: Sleepy End Device (Leaf #2, Light Sleep + SHDN)
│   │   └── leaf5.defaults              # Node 5: Sleepy End Device (Leaf #3, Light Sleep + SHDN)
│   ├── components/
│   │   ├── board/                      # HAL khớp schematic: LED=IO0, BOOT=IO9, I2C=IO10/11, ALERT=IO12, TX_PROBE=IO2
│   │   ├── mcp9808/                    # Driver MCP9808-E/MS (0x18): 0.0625°C, cửa sổ T_UPPER/T_LOWER, Shutdown 0.1µA
│   │   ├── node_store/                 # Lưu trữ bền vững NVS: boot_id tăng dần & cấu hình từ xa
│   │   ├── node_zb/                    # Quản lý Zigbee ZR/ZED, đọc Neighbor/Route Table (hops, parent, RSSI, LQI), Rejoin
│   │   └── node_app/                   # State machine lấy mẫu, lọc trung bình, Ring Buffer 16 gói chống mất mạng, BEB ACK
│   └── main/                           # Điểm vào app_main & Kconfig.projbuild
└── gateway/                            # Firmware cho Gateway ngoài (ESP32-C6 DevKit)
    ├── components/
    │   ├── gw_wifi/                    # Wi-Fi 6 STA + Đồng tồn tại RF Wi-Fi/802.15.4 (esp_coex_wifi_i154_enable)
    │   ├── gw_time/                    # Đồng bộ đồng hồ UTC qua SNTP + fallback server_epoch_ms từ FastAPI
    │   ├── gw_registry/                # Bảng quản lý 5 Node, LRU chống trùng (boot_id, seq), phát hiện mất Relay, hàng đợi RAM
    │   ├── gw_zb/                      # Zigbee 3.0 Coordinator (Ch.25), phản hồi ACK, đo RTT µs, Permit-Join riêng từng Relay
    │   ├── gw_cmd/                     # Bộ giải mã & thực thi lệnh downlink từ Server (set_config, ping, permit_join, identify)
    │   └── gw_uplink/                  # HTTP Client đồng bộ định kỳ POST /api/v1/gateway/sync (X-Gateway-Key)
    └── main/                           # Điểm vào app_main & Kconfig.projbuild
```

---

## 2. Cấu hình Wi-Fi & Địa chỉ Server cho Gateway ESP32-C6

Trước khi nạp `gateway`, mở file `firmware/gateway/main/Kconfig.projbuild` (hoặc chạy `idf.py -B build_gateway menuconfig` → mục **`WSN Zigbee-WiFi Gateway Configuration (EE4552)`**) để điền đúng thông tin mạng LAN của bạn:
- `WSN_WIFI_SSID`: Tên Wi-Fi 2.4 GHz (lưu ý ESP32-C6 dùng băng tần 2.4 GHz để chia sẻ cùng anten Zigbee).
- `WSN_WIFI_PASSWORD`: Mật khẩu Wi-Fi.
- `WSN_SERVER_SYNC_URL`: `http://<IP_MAY_TINH_CHAY_FASTAPI>:8000/api/v1/gateway/sync` (xem IP máy tính bằng lệnh `ipconfig`).
- `WSN_GATEWAY_API_KEY`: Phải trùng khớp với `GATEWAY_API_KEY` trong file `server/.env`.

---

## 3. Lệnh Build & Nạp (Flash) từng Thiết bị trên Windows

Script `build_all.bat` đã xử lý sẵn môi trường ESP-IDF 5.5 (kể cả trường hợp đường dẫn thư mục chứa dấu cách / dấu ngoặc đơn và giới hạn luồng biên dịch tránh tràn RAM):

```bat
cd firmware

REM 1. Build kiểm tra đồng loạt (gateway + relay1 + leaf3)
build_all.bat all build

REM 2. Nạp Gateway vào mạch ESP32-C6 (thay COM6 bằng cổng thực tế trong Device Manager)
build_all.bat gateway flash-monitor COM6

REM 3. Nạp 2 nút Relay Router (ESP32-H2-MINI-1-H4S PCB #1 và #2)
build_all.bat relay1 flash COM7
build_all.bat relay2 flash COM8

REM 4. Nạp 3 nút Leaf Sleepy End Device (ESP32-H2-MINI-1-H4S PCB #3, #4, #5)
build_all.bat leaf3 flash COM9
build_all.bat leaf4 flash COM10
build_all.bat leaf5 flash COM11
```

> **Mẹo sử dụng nút nhấn cứng `BOOT` (`SW2` - `IO9`) trên PCB**:
> - **Nhấn nhả nhanh (< 1 giây)**:
>   - Trên **Gateway**: Mở mạng `Permit-Join` toàn mạng trong `180 giây`.
>   - Trên **Relay 1 / Relay 2**: Mở `Permit-Join` cục bộ tại Relay đó trong `180 giây` và gửi ngay 1 bản tin nhiệt độ.
>   - Trên **Leaf 3 / 4 / 5**: Đánh thức nút khỏi Light Sleep và đo + gửi ngay 1 bản tin nhiệt độ tức thời.
> - **Nhấn giữ lâu (≥ 3–4 giây)**: Xóa cấu hình mạng Zigbee cũ trong phân vùng `zb_storage` (**Factory Reset**) và khởi động lại để ghép vào mạng mới (rất tiện khi chuyển đổi giữa bài thí nghiệm 1-hop T2 và 2-hop T3!).
