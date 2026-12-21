# Chương 1.2 – Hành trình Dữ liệu & Cách Toàn bộ Dự án Vận hành Từng Bước

Để hiểu thật sâu một hệ thống lớn, cách dễ nhất là **"đi theo bước chân của một gói dữ liệu"** từ đầu bên này sang đầu bên kia. Dưới đây là 5 kịch bản thực tế diễn ra bên trong hệ thống của cậu khi vận hành.

---

## Kịch bản 1: Lúc vừa Cấp điện Khởi động Toàn Hệ thống

### 1. Trên Server (`uvicorn app.main:app`)
1. Hàm `lifespan()` trong `server/app/main.py` chạy đầu tiên:
   - Gọi `init_db()` (`db.py`) kết nối tới MySQL 8.0 (hoặc SQLite) và tự tạo 9 bảng nếu chưa có.
   - Gọi `seed_defaults()` (`services/seed.py`) kiểm tra bảng `users` và `thresholds`: nếu trống sẽ băm mật khẩu (`PBKDF2-HMAC-SHA256`) tạo tài khoản `admin` / `viewer` và ngưỡng mặc định `10.0°C .. 35.0°C`.
   - Khởi động luồng chạy ngầm `watchdog.start()` (`services/watchdog.py`) cứ mỗi **10 giây** thức dậy quét xem có nút nào im lặng quá `3 × chu_kỳ + 15 giây` hay không.

### 2. Trên Gateway (`ESP32-C6` – `firmware/gateway/main/main.c`)
1. Hàm `app_main()` khởi tạo bộ nhớ Flash `nvs_flash_init()` và gọi `gw_registry_init()` tạo khóa `Mutex` bảo vệ 4 hàng đợi trên RAM.
2. Gọi `gw_wifi_start()`: bật Wi-Fi chế độ Station kết nối tới Router Wi-Fi trong tòa nhà, đồng thời gọi **`esp_coex_wifi_i154_enable()`** để chip `ESP32-C6` tự động chia khe thời gian anten 2.4 GHz cho cả Wi-Fi và Zigbee. Khi nhận được IP, callback tự gọi `gw_time_start_sntp()` lấy giờ chuẩn quốc tế UTC.
3. Gọi `gw_zb_start()`: tạo Task `zb_coord` chạy ngăn xếp **Zigbee 3.0 Coordinator** ở địa chỉ ngắn cố định `0x0000` trên **Kênh 25 (2475 MHz)**. Nếu là lần đầu bật máy (`factory_new`), nó lập mạng PAN mới và mở cửa cho phép thiết bị vào mạng (`Permit-Join`) trong `180 giây`.
4. Gọi `gw_uplink_start()`: tạo Task `gw_uplink` định kỳ mỗi `5 giây` đồng bộ với FastAPI.

### 3. Trên 5 Node Cảm biến (`ESP32-H2-MINI-1-H4S` – `firmware/node/main/main.c`)
1. `app_main()` gọi `node_app_start()`:
   - `board_init()`: cấu hình chân `GPIO0` (LED đỏ), `GPIO9` (nút BOOT), `GPIO12` (chân cảnh báo `ALERT` của MCP9808), `GPIO2` (chân đo xung TX). Trên 3 nút Leaf, đăng ký `GPIO9` và `GPIO12` làm nguồn đánh thức chip khỏi giấc ngủ `Light Sleep`.
   - `node_store_init_and_load()`: mở bộ nhớ không bay hơi `NVS`, đọc số lần khởi động `boot_id`, **cộng thêm 1** rồi lưu lại ngay (`boot_id = 1, 2, 3...`). Nhờ có `boot_id`, khi nút bị mất điện khởi động lại và `seq` quay về `1`, cặp `(node_id, boot_id, seq)` vẫn là **duy nhất tuyệt đối**, không bao giờ bị Server nhầm là gói cũ!
   - `mcp9808_init()`: mở bus I2C trên `GPIO10 (SDA)` và `GPIO11 (SCL)` tốc độ `100 kHz`, hỏi địa chỉ `0x18` kiểm tra mã nhà sản xuất Microchip (`0x0054`), cài độ phân giải cao nhất `0.0625°C`. Với 3 nút **Leaf**, cài xong đưa ngay cảm biến vào chế độ ngủ **Shutdown (`0.1 µA`)**.
   - `node_zb_start()`:
     + Trên **Node 1 & 2 (`Relay`)**: khởi tạo vai trò `ESP_ZB_DEVICE_TYPE_ROUTER`, luôn mở máy thu RF để sẵn sàng nhận con và chuyển tiếp gói tin.
     + Trên **Node 3, 4 & 5 (`Leaf`)**: bật quản lý năng lượng `esp_pm_configure(light_sleep_enable = true)` và `esp_zb_sleep_enable(true)`, khởi tạo vai trò `ESP_ZB_DEVICE_TYPE_ED` (Sleepy End Device), quét sóng tìm nút cha (`Relay 1` hoặc `Relay 2`) để xin gia nhập mạng đa chặng!

---

## Kịch bản 2: Hành trình của 1 Mẫu Nhiệt độ Đi Qua 2 Chặng Sóng lên tới Màn hình Dashboard

```mermaid
sequenceDiagram
    autonumber
    participant MCP as MCP9808 (0x18)
    participant L3 as Leaf #3 (ESP32-H2)
    participant R1 as Relay #1 (ESP32-H2)
    participant GW as Gateway (ESP32-C6)
    participant API as FastAPI + MySQL
    participant UI as Trình duyệt Dashboard

    Note over L3: Đang ngủ Light Sleep (~18 µA)\nĐến hẹn sample_period_s (10s) -> Tự thức dậy!
    L3->>MCP: I2C ghi CONFIG tắt bit SHDN (đánh thức cảm biến)
    Note over L3,MCP: vTaskDelay(260ms): MCP9808 đo nhiệt độ,\ntrong 260ms này CPU ESP32-H2 lại ngủ Light Sleep!
    L3->>MCP: I2C đọc 2 byte thanh ghi T_A (0x05) -> giải mã 26.44°C
    L3->>MCP: I2C ghi CONFIG bật lại SHDN=1 (MCP9808 về 0.1 µA)

    Note over L3: Đến hẹn report_period_s (30s +/- 10% jitter)\nĐọc Neighbor Table: parent=Relay1, hops=2, RSSI=-58dBm, LQI=215\nĐóng gói struct 39 bytes + tính CRC-8 -> đẩy vào Ring Buffer
    L3->>R1: Hop 1 (CSMA/CA CCA): Gửi WSN_CMD_TELEMETRY (seq=42, retry=0)
    R1->>GW: Hop 2 (Router AODV Forward): Chuyển tiếp về Coordinator 0x0000
    GW-->>R1: Phản hồi ngay WSN_CMD_TELEMETRY_ACK (boot_id, seq=42)
    R1-->>L3: Chuyển tiếp ACK về Leaf #3
    Note over L3: Nhận đúng ACK seq=42 -> Xóa khỏi Ring Buffer\nTắt radio -> Chìm vào Light Sleep!

    Note over GW: gw_registry kiểm tra không trùng seq=42\nÁnh xạ parent_short -> parent_node_id = 1\nIn dòng [CSV_RAW] ra USB + cất vào hàng đợi s_rq[]
    GW->>API: HTTP POST /api/v1/gateway/sync (X-Gateway-Key)\nJSON {readings:[{node_id:3, temp_c:26.44, hops:2,...}], nodes:[...]}
    Note over API: 1. INSERT readings vào MySQL\n2. Cập nhật bảng nodes\n3. alert_engine kiểm tra ngưỡng +/- 0.5°C\n4. Trả HTTP 200 OK -> Gateway mới Pop khỏi hàng đợi RAM
    API-->>UI: WebSocket /ws/live đẩy {"type":"reading","data":{...}}
    Note over UI: Thẻ Node #3 nhảy số 26.44°C tức thời không cần F5!
```

---

## Kịch bản 3: Hành trình Ngược chiều – Admin Đổi Chu kỳ Gửi Từ Xa cho Nút Leaf Đang Ngủ

Một câu hỏi rất hay trong WSN là: **"`Leaf #3` tắt bộ thu đi ngủ suốt 99.7% thời gian để tiết kiệm pin, vậy khi Admin bấm nút trên Web thì lệnh xuống tới `Leaf #3` bằng cách nào?"**

1. **Trên trình duyệt (`views/admin.js`)**: Admin chọn `Node #3`, gõ `report_period_s = 60`, bấm **Gửi cấu hình** $\rightarrow$ gọi `POST /api/v1/nodes/3/config` kèm JWT `Bearer <token>`.
2. **Trên FastAPI (`routers/nodes.py` $\rightarrow$ `services/command_queue.py`)**:
   - Dependency `require_admin` kiểm tra đúng quyền `admin` (nếu là `viewer` sẽ bị chặn `403 Forbidden`).
   - Tạo 1 bản ghi mới trong bảng `commands` của MySQL với `id = 15, type = "set_config", node_id = 3, status = "pending"`.
3. **Lần đồng bộ kế tiếp của Gateway (tối đa sau ≤ 5 giây)**:
   - Gateway gọi `POST /api/v1/gateway/sync`.
   - FastAPI thấy có lệnh `id = 15` đang `pending`, liền đính kèm vào mảng `commands[]` của phản hồi JSON và đổi trạng thái lệnh trong MySQL thành `"sent"` (bắt đầu đếm ngược timeout 60 giây).
4. **Trên Gateway (`gw_uplink.c` $\rightarrow$ `gw_cmd.c` $\rightarrow$ `gw_zb.c`)**:
   - `gw_cmd.c` đọc JSON `commands[]`, tra bảng `gw_registry` thấy `Node #3` có địa chỉ ngắn Zigbee hiện tại là `0x1234`, đóng gói khung nhị phân 17-byte `wsn_cfg_pkt_t` kèm `CRC-8` và phát qua Zigbee.
5. **Tại Nút Cha `Relay #1` (Cơ chế Truyền gián tiếp – Indirect Transmission)**:
   - Gói tin đi tới `Relay #1` (cha của `Leaf #3`). `Relay #1` biết đứa con `Leaf #3` của mình đang ngủ nên **không phát bừa ra không trung**, mà cất gói tin vào **Bộ đệm gián tiếp (Indirect Buffer)** của `Relay #1`!
6. **Tại `Leaf #3` (`keep_alive = 3000 ms`)**:
   - Cứ mỗi 3 giây, `Leaf #3` hé mắt thức dậy đúng **5.5 mili-giây** gửi một xung hỏi thăm cực ngắn (`MAC Data Request`) lên cha `Relay #1`: *"Cha ơi có thư cho con không?"*.
   - `Relay #1` bật cờ `Frame Pending = 1` và trao ngay gói `WSN_CMD_SET_CONFIG` cho `Leaf #3`!
   - Callback `on_zb_set_config()` trong `node_app.c` cập nhật `report_period_s = 60`, lưu bền vững vào Flash `NVS` (`node_store_save_cfg`), cập nhật ngưỡng phần cứng cho `MCP9808`, rồi bắn trả gói xác nhận `WSN_CMD_CONFIG_ACK (cmd_id = 15, status = 0)` về Gateway!
7. **Khép kín vòng lặp**: Gateway gửi `cmd_acks: [{"cmd_id": 15, "status": "ok"}]` lên FastAPI $\rightarrow$ MySQL đổi lệnh `#15` thành `"ok"` $\rightarrow$ WebSocket đẩy thông báo xanh **"Hoàn tất (OK)"** lên màn hình Admin!

---

## Kịch bản 4: Khi Cố ý Rút Nguồn `Relay #1` (Bài Kiểm thử Lỗi mạng & Phục hồi T6)

1. **Tại `t = 0s`**: Cậu rút dây nguồn của `Relay #1`.
2. **Trên `Leaf #3` (đang là con của `Relay #1`)**:
   - Đến kỳ gửi bản tin `seq = 101`, `Leaf #3` phát gói lên `Relay #1` nhưng không thấy trả lời.
   - Bộ lùi nhị phân `wsn_backoff` kiên nhẫn thử lại 3 lần ở các khoảng chờ ngẫu nhiên tăng dần (`~350 ms`, `~900 ms`, `~2100 ms`). Vẫn thất bại!
   - **Không vứt bỏ dữ liệu**: Bản tin `seq = 101` vẫn được giữ nguyên ở đầu **Ring Buffer `s_ring[16]`**. Các mẫu nhiệt độ kế tiếp (`seq = 102`...) tiếp tục được xếp nối đuôi vào Ring Buffer.
   - Sau 2 chu kỳ thất bại liên tiếp (`s_consecutive_tx_failures >= 2`), `node_app.c` gọi **`node_zb_request_rejoin()`** ra lệnh cho ngăn xếp Zigbee quét tìm cha mới!
3. **Chuyển tuyến tự động sang `Relay #2` (Self-Healing Reroute)**:
   - `Leaf #3` tìm thấy sóng của `Relay #2` còn sống, thực hiện `Trust Center Rejoin` làm con của `Relay #2`.
   - Ngay khi vào lại mạng, hàm `flush_tx_ring()` xả toàn bộ các gói đang ứ trong Ring Buffer (`seq = 101, 102...`) kèm cờ **`WSN_FLAG_LATE` (`bit 4`)** đi xuyên qua `Relay #2` về Gateway!
4. **Trên Gateway & Dashboard**:
   - Với `Node #3`: Gateway thấy `parent_short` đổi từ địa chỉ của `Relay #1` sang địa chỉ của `Relay #2`, lập tức phát sự kiện **`route_changed`** $\rightarrow$ sơ đồ SVG trên tab **Topology** tự động bẻ đường dây nối của `Leaf #3` sang `Relay #2`!
   - Với `Relay #1`: Sau `3 × period_s + 15s` không thấy gói tin nào từ `Relay #1`, cả `gw_registry_tick_liveness()` trên Gateway lẫn `watchdog.py` trên Server phát cảnh báo mức nghiêm trọng **`relay_lost`** tô đỏ nút `Relay #1` trên sơ đồ mạng!

---

## Kịch bản 5: Trình duyệt Vận hành 3 Tầng Lazy Loading Như Thế Nào?

1. **Lúc mới gõ `http://localhost:8000`**: Trình duyệt chỉ tải đúng khung HTML mỏng + CSS + `app.js` + `api.js` + `ws.js` (vài chục KB). Cả 6 file màn hình trong `views/` và thư viện vẽ đồ thị `chart.umd.min.js` (222 KB) **chưa hề được tải** $\rightarrow$ trang mở tức thì dưới 50 ms!
2. **Sau khi đăng nhập**: `app.js` gọi `await import('./views/overview.js')` (**Lazy Loading Tầng 1**) nạp riêng màn hình Tổng quan.
3. **Khi thẻ Node xuất hiện trên màn hình**: `overview.js` gắn `IntersectionObserver` vào từng thẻ node. Thẻ nào nằm trong khung nhìn màn hình thì callback mới gọi `loadChartJs()` (tải `chart.umd.min.js` đúng 1 lần duy nhất) và gọi `/api/v1/nodes/{id}/series?max_points=60` vẽ đường nhiệt độ mini (**Lazy Loading Tầng 2**).
4. **Khi bấm vào Chi tiết 1 Node và cuộn bảng lịch sử**: Ban đầu chỉ tải 50 bản ghi mới nhất (`?limit=50`). Khi thanh cuộn chạm tới vạch đánh dấu `<div class="scroll-sentinel">` ở cuối bảng, `IntersectionObserver` tự động lấy mã `next_before_id` gọi tiếp 50 dòng kế trước đó nối vào bảng (**Lazy Loading Tầng 3** – dù MySQL có 500.000 dòng thì trình duyệt vẫn mượt 60 FPS!).
