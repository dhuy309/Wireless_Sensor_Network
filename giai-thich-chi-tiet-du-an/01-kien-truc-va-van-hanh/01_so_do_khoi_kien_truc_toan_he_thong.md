# Chương 1.1 – Sơ đồ Khối & Kiến trúc Tổng thể Toàn bộ Code của Dự án

Tài liệu này giúp cậu nhìn thấy **"bức tranh toàn cảnh từ trên cao xuống tận từng viên gạch"** trước khi đi vào từng dòng code. Dù dự án có hơn **70 file mã nguồn** viết bằng 4 ngôn ngữ (**C nhúng ESP-IDF**, **Python FastAPI**, **SQL MySQL 8.0**, **JavaScript/HTML/CSS**), toàn bộ hệ thống thực chất chỉ được lắp ghép từ **4 khối lớn** với ranh giới cực kỳ rõ ràng.

---

## 1. Bức tranh Tổng thể 4 Tầng của Hệ thống (End-to-End Block Diagram)

```mermaid
flowchart TB
    subgraph HW_WSN["TẦNG 1: MẠNG CẢM BIẾN ZIGBEE ĐA CHẶNG (5 Mạch PCB ESP32-H2 + MCP9808)"]
        direction TB
        L3["Leaf Node #3 (ESP32-H2)\nSleepy End Device + MCP9808\nNgủ Light Sleep ~18µA"]
        L4["Leaf Node #4 (ESP32-H2)\nSleepy End Device + MCP9808\nNgủ Light Sleep ~18µA"]
        L5["Leaf Node #5 (ESP32-H2)\nSleepy End Device + MCP9808\nNgủ Light Sleep ~18µA"]
        R1["Relay Node #1 (ESP32-H2)\nZigbee Router + MCP9808\nLuôn mở RX chuyển tiếp gói"]
        R2["Relay Node #2 (ESP32-H2)\nZigbee Router + MCP9808\nLuôn mở RX chuyển tiếp gói"]

        L3 -->|"Sóng Zigbee Ch.25 (2.475 GHz)\nKhung nhị phân 39 bytes (Hop 1)"| R1
        L4 -->|"Zigbee Ch.25 (Hop 1)"| R2
        L5 -->|"Zigbee Ch.25 (Hop 1)"| R2
        L3 -.->|"Tự động Reroute khi\nRelay #1 mất nguồn (Bài T6)"| R2
    end

    subgraph GW_SOC["TẦNG 2: GATEWAY ĐA GIAO THỨC (1 Mạch ESP32-C6 ở ngoài)"]
        direction LR
        GW_ZB["Module gw_zb\nZigbee 3.0 Coordinator (0x0000)\nNhận gói, bắn ACK, đo RTT"]
        GW_REG["Module gw_registry (Cầu nối RAM)\nBảng 16 Node + Lọc trùng LRU\n4 Hàng đợi vòng (128 readings)"]
        GW_UP["Module gw_uplink & gw_cmd\nHTTP Client + cJSON\nĐồng tồn tại Wi-Fi 6 + 802.15.4"]

        GW_ZB <-->|"Đọc/Ghi có khóa Mutex"| GW_REG
        GW_REG <-->|"Peek -> POST -> Pop"| GW_UP
    end

    subgraph BACKEND["TẦNG 3: SERVER BACKEND & CƠ SỞ DỮ LIỆU (Python FastAPI + MySQL 8.0)"]
        direction LR
        API_GW["Router /api/v1/gateway/sync\nXác thực X-Gateway-Key"]
        SVC["Tầng Services Nghiệp vụ\ningest | alert_engine | watchdog\ncommand_queue | stats | live_hub"]
        MYSQL[("MySQL 8.0 Database\n9 Bảng InnoDB utf8mb4\nUNIQUE(node_id,boot_id,seq)")]
        API_UI["11 Routers REST + WebSocket\nXác thực JWT (admin / viewer)"]

        API_GW --> SVC
        SVC <-->|"SQLAlchemy 2.x ORM"| MYSQL
        MYSQL <--> API_UI
        SVC -->|"Push tức thời"| API_UI
    end

    subgraph FRONTEND["TẦNG 4: WEB DASHBOARD SPA (JavaScript ES Modules - 3 Tầng Lazy Loading)"]
        direction LR
        SHELL["Khung vỏ SPA (index.html + app.js)\nĐăng nhập JWT + WebSocket Auto-Reconnect"]
        VIEWS["6 Màn hình nạp động import()\noverview | node_detail | topology\nalerts | network | admin"]
        SHELL -->|"Tầng 1: Dynamic import()\nTầng 2: IntersectionObserver Chart\nTầng 3: Cursor Infinite Scroll"| VIEWS
    end

    R1 -->|"Zigbee Ch.25 (Hop 2)"| GW_ZB
    R2 -->|"Zigbee Ch.25 (Hop 2)"| GW_ZB
    GW_UP <-->|"Wi-Fi HTTP POST JSON (5s/lần)\nChiều lên: readings, nodes, events, pings\nChiều xuống: commands[]"| API_GW
    API_UI <-->|"REST JSON + CSV/XLSX Stream\n+ WebSocket /ws/live"| SHELL
```

### Tại sao phải chia thành từng Module nhỏ thay vì viết chung vào 1 file?
Khi mới học lập trình, ta hay viết tất cả vào một file `main.c` hoặc `main.py` dài 3.000 dòng. Cách đó rất nhanh sụp đổ khi sửa lỗi vì:
- Đổi chân GPIO của đèn LED cũng dễ làm hỏng code sóng Zigbee.
- Không thể dùng lại code đóng gói bản tin giữa **Node (`ESP32-H2`)** và **Gateway (`ESP32-C6`)**.

Trong dự án này, ta áp dụng nguyên lý **Phân tách Trách nhiệm (Separation of Concerns)** và **Đóng gói Dữ liệu (Encapsulation)**:
- Trong C: Mỗi thư mục con trong `components/` có file **`.h` (Header – hợp đồng công khai bên ngoài được phép gọi)** và file **`.c` (Source – phần ruột bí mật bên trong, dùng từ khóa `static` để giấu biến nội bộ)**.
- Trong Python: Chia rõ `models.py` (cấu trúc bảng DB), `schemas.py` (khuôn kiểm tra JSON), `services/` (logic tính toán nghiệp vụ), `routers/` (cửa ngõ nhận HTTP request).

---

## 2. Sơ đồ Khối Kiến trúc Code Firmware Node Cảm biến (`firmware/node/` – ESP32-H2)

Cả **2 nút Relay (Node 1, 2)** và **3 nút Leaf (Node 3, 4, 5)** dùng chung **100% mã nguồn** trong `firmware/node/`, chỉ khác nhau file cấu hình lúc biên dịch (`profiles/relay1.defaults` bật `CONFIG_ZB_ZCZR=y` so với `profiles/leaf3.defaults` bật `CONFIG_ZB_ZED=y` + ngủ `Light Sleep`).

```mermaid
flowchart TB
    subgraph MAIN["main/main.c"]
        APP_MAIN["app_main()\n1. Khởi tạo NVS Flash\n2. Đọc cấu hình Kconfig\n3. Gọi node_app_start()"]
    end

    subgraph APP_LAYER["components/node_app (Trái tim điều phối - Task FreeRTOS: wsn_node_app)"]
        STATE["Máy trạng thái lấy mẫu & gửi gói\n- Bộ tích lũy trung bình nhiệt độ\n- Ring Buffer 16 gói (s_ring[]) lưu tạm khi mất mạng\n- Vòng lặp phát & chờ ACK (EventGroup s_ev)\n- Bảo vệ đa luồng bằng Mutex (s_lock)"]
    end

    subgraph SHARED["../components (Dùng chung với Gateway)"]
        PROTO["wsn_proto\n- Khung nhị phân packed 39B\n- Tính & kiểm tra mã CRC-8 (0x31)\n- Đổi địa chỉ IEEE 8B -> chuỗi"]
        BACKOFF["wsn_backoff\n- Jitter ngẫu nhiên +/-10% chu kỳ\n- Truncated Binary Exponential Backoff"]
    end

    subgraph DRIVERS["Các Module Phần cứng & Lưu trữ Nội bộ"]
        BOARD["components/board\n- LED Đỏ IO0 (esp_timer nháy 4Hz)\n- Nút BOOT IO9 (nhấn ngắn / giữ 3s)\n- Ngõ vào IO12_Alert đánh thức ngủ\n- Xung đo dao động ký IO2"]
        MCP["components/mcp9808\n- I2C Master 100kHz (IO10/IO11, đ/c 0x18)\n- Giải mã bù hai 13-bit -> 0.01°C\n- Lập trình cửa sổ T_UPPER/T_LOWER\n- Đóng/mở Shutdown 0.1µA"]
        STORE["components/node_store\n- Đọc/ghi NVS Flash phân vùng 'wsn_node'\n- Tăng tự động boot_id mỗi lần bật nguồn\n- Lưu chu kỳ & ngưỡng cảnh báo"]
    end

    subgraph ZIGBEE["components/node_zb (Task FreeRTOS riêng: zb_main)"]
        ZB_TASK["Ngăn xếp ZBOSS Zigbee 3.0\n- Endpoint 10, Cluster chuẩn 0x0402 + Custom 0xFF10\n- Đọc Neighbor & Routing Table (parent, hops, RSSI, LQI)\n- Tự phản hồi PING_REQ -> PING_RSP\n- Gọi esp_zb_sleep_now() khi rỗi (trên Leaf)"]
    end

    APP_MAIN --> STATE
    STATE --> PROTO
    STATE --> BACKOFF
    STATE --> BOARD
    STATE --> MCP
    STATE --> STORE
    STATE -->|"Gọi hàm gửi có khóa\nesp_zb_lock_acquire()"| ZB_TASK
    ZB_TASK -.->|"Gọi ngược qua Con trỏ hàm Callback:\non_telemetry_ack / on_set_config / on_identify"| STATE
    BOARD -.->|"Gọi ngược qua Con trỏ hàm Callback:\non_button_event(SHORT / LONG)"| STATE
```

> **Điểm cực hay trong kiến trúc C ở trên**:
> - Chiều mũi tên liền (`-->`) là **gọi hàm trực tiếp từ trên xuống dưới** (ví dụ `node_app` gọi `mcp9808_read(&smp)`).
> - Chiều mũi tên nét đứt (`-.->`) là **thông báo ngược từ dưới lên trên thông qua Con trỏ hàm (Function Pointer Callback)**! Nhờ kỹ thuật Callback này, module `board` và `node_zb` hoàn toàn độc lập, không hề bị phụ thuộc vòng tròn (`circular dependency`) vào `node_app`.

---

## 3. Sơ đồ Khối Kiến trúc Code Firmware Gateway (`firmware/gateway/` – ESP32-C6)

Trên Gateway `ESP32-C6`, có **3 tiến trình (FreeRTOS Task)** chạy song song:
1. **`zb_coord` (`gw_zb.c`)**: Chuyên phục vụ mạng cảm biến Zigbee thời gian thực (mili-giây).
2. **`gw_uplink` (`gw_uplink.c`)**: Chuyên đóng gói JSON gửi HTTP qua Wi-Fi (có thể tốn vài trăm ms đến vài giây nếu mạng LAN lag).
3. **`gw_btn` (`main.c`)**: Theo dõi nút bấm vật lý trên mạch Gateway.

Để task HTTP chậm không bao giờ làm nghẽn task Zigbee nhanh, module **`gw_registry`** đứng ở giữa đóng vai trò **"Nhà kho trung chuyển trên RAM"** được khóa bảo vệ bằng `Mutex (s_mtx)`:

```mermaid
flowchart LR
    subgraph SOUTH["Mặt Nam: Sóng Zigbee 802.15.4 (Ch.25)"]
        ZB["gw_zb.c (Task: zb_coord)\n- Coordinator 0x0000\n- APS Observer bắt LQI\n- Trả TELEMETRY_ACK tức thì\n- Task con zb_ping đo RTT µs\n- Mở Permit-Join riêng từng Relay"]
    end

    subgraph CENTER["Trung tâm: Bộ nhớ Đệm RAM (gw_registry.c)"]
        REG["gw_registry (Bảo vệ bởi Mutex s_mtx)\n1. Bảng s_nodes[16]: trạng thái, ánh xạ parent_short -> parent_node_id\n2. Bộ lọc trùng LRU: recent_seqs[8] mỗi node\n3. Hàng đợi vòng s_rq[128] (Readings)\n4. Hàng đợi vòng s_eq[64] (Events)\n5. Hàng đợi vòng s_pq[64] (Pings)\n6. Hàng đợi vòng s_aq[32] (Cmd ACKs)"]
    end

    subgraph NORTH["Mặt Bắc: Sóng Wi-Fi 6 TCP/IP"]
        WIFI["gw_wifi.c\n- Kết nối WPA2 STA\n- esp_coex_wifi_i154_enable()"]
        TIME["gw_time.c\n- Đồng bộ giờ SNTP\n- Bù lệch giờ từ server_epoch_ms"]
        UP["gw_uplink.c (Task: gw_uplink)\n1. Peek (xem trước) dữ liệu từ gw_registry\n2. Dựng cây cJSON & POST /api/v1/gateway/sync\n3. Chỉ khi HTTP 200 OK mới Pop (xóa khỏi hàng đợi)!\n4. Chuyển mảng commands[] cho gw_cmd"]
        CMD["gw_cmd.c\nGiải mã JSON commands[]\nset_config | ping | permit_join | identify"]
    end

    ZB -->|"gw_registry_ingest_telemetry()\ngw_registry_push_ping/cmd_ack()"| REG
    UP -->|"1. Peek lô dữ liệu\n3. Pop sau khi HTTP 200"| REG
    UP -->|"2. Đọc trạng thái IP/RSSI"| WIFI
    UP <-->|"Lấy/Cập nhật giờ UTC ms"| TIME
    UP -->|"4. gw_cmd_dispatch_array()"| CMD
    CMD -->|"Bắn lệnh Zigbee xuống Node"| ZB
    CMD -->|"Báo kết quả ngay nếu lỗi"| REG
```

---

## 4. Sơ đồ Khối Kiến trúc Backend FastAPI & Sơ đồ Quan hệ Bảng MySQL (`server/`)

### 4.1. Kiến trúc Phân tầng trong `server/app/`

```mermaid
flowchart TB
    subgraph ENTRY["Cửa ngõ HTTP & WebSocket (app/main.py)"]
        LIFE["lifespan(): Khởi tạo bảng DB -> Seed admin/viewer & ngưỡng -> Bật luồng nền Watchdog"]
    end

    subgraph ROUTERS["Tầng Giao vận API (app/routers/*.py - 12 modules)"]
        R_GW["gateway.py\nPOST /gateway/sync"]
        R_AUTH["auth.py\nPOST /auth/login, GET /me"]
        R_DATA["nodes.py | readings.py | topology.py\nstats.py | export.py (CSV/XLSX Stream)"]
        R_CTRL["alerts.py | events.py\nthresholds.py | commands.py"]
        R_WS["ws.py\nWS /ws/live?token="]
    end

    subgraph GUARD["Tầng Bảo vệ & Chuẩn hóa (deps.py | security.py | schemas.py | serializers.py)"]
        DEPS["Dependency Injection (Depends):\n- require_gateway_key (X-Gateway-Key)\n- get_current_user (JWT Bearer)\n- require_admin (chặn viewer -> 403)\n- get_db (cấp & tự đóng SQLAlchemy Session)"]
    end

    subgraph SERVICES["Tầng Nghiệp vụ Lõi (app/services/*.py - 8 modules)"]
        ING["ingest.py\nLưu reading chống trùng\nCập nhật node, event, ping, ack"]
        ALR["alert_engine.py\nSo ngưỡng + Hysteresis 0.5°C\nTự mở / tự đóng cảnh báo"]
        CMDQ["command_queue.py\nHàng đợi lệnh downlink\npending -> sent -> ok/fail/timeout"]
        WD["watchdog.py (Thread chạy nền 10s/lần)\nPhát hiện node_offline & relay_lost\n(> 3 * period_s + 15s)"]
        ST["stats.py\nTính PDR theo khoảng trống seq\nTính phân vị RTT p50, p95"]
        HUB["live_hub.py\nPhát sóng JSON realtime\ntới mọi trình duyệt đang mở"]
    end

    subgraph DB_LAYER["Tầng Lưu trữ (db.py | models.py | sql/schema.sql)"]
        DB[("MySQL 8.0 / SQLite\nSQLAlchemy 2.x Engine")]
    end

    ROUTERS --> DEPS
    R_GW --> ING
    ING --> ALR
    ING --> CMDQ
    ING --> HUB
    WD --> ALR
    WD --> HUB
    R_DATA --> ST
    R_CTRL --> CMDQ
    R_WS <--> HUB
    SERVICES <--> DB
    ROUTERS <--> DB
```

### 4.2. Sơ đồ Thực thể – Liên kết 9 Bảng Cơ sở dữ liệu MySQL (`erDiagram`)

```mermaid
erDiagram
    GATEWAYS {
        int id PK
        varchar gw_id UK
        datetime3 last_seen_at
        bigint uptime_s
        smallint wifi_rssi
        int pan_id
        smallint channel
    }

    NODES {
        int node_id PK "1..5"
        varchar ieee
        int short_addr
        varchar role "relay | leaf"
        int parent_short
        int parent_node_id "0=GW, 1..2=Relay"
        smallint hops
        smallint rssi
        smallint lqi
        bool online
        float last_temp_c
    }

    READINGS {
        bigint id PK
        int node_id FK
        bigint boot_id "UK(node_id,boot_id,seq)"
        bigint seq "UK(node_id,boot_id,seq)"
        datetime3 gw_rx_at
        float temp_c
        int flags
        smallint retry
        smallint hops
        smallint rssi
        smallint lqi
    }

    ALERTS {
        bigint id PK
        int node_id FK
        varchar type "temp_high|temp_low|node_offline|relay_lost|hw_alert"
        varchar severity
        varchar state "open | closed"
        float value
        float threshold
        bool acked
    }

    THRESHOLDS {
        int id PK
        int node_id UK "NULL = mặc định toàn mạng"
        float high_c
        float low_c
    }

    COMMANDS {
        bigint id PK
        varchar type "set_config|ping|permit_join|identify"
        int node_id
        json params
        varchar status "pending|sent|ok|fail|timeout"
        datetime3 created_at
    }

    EVENTS {
        bigint id PK
        datetime3 ts
        varchar type
        int node_id
        varchar detail
    }

    PINGS {
        bigint id PK
        datetime3 ts
        int node_id
        float rtt_ms
        bool ok
    }

    USERS {
        int id PK
        varchar username UK
        varchar password_hash "PBKDF2-SHA256"
        varchar role "admin | viewer"
    }

    NODES ||--o{ READINGS : "có nhiều bản ghi lịch sử"
    NODES ||--o{ ALERTS : "phát sinh cảnh báo"
    NODES ||--o| THRESHOLDS : "có thể có ngưỡng riêng"
    NODES ||--o{ PINGS : "được đo độ trễ RTT"
    NODES ||--o{ COMMANDS : "nhận lệnh điều khiển"
    NODES ||--o{ EVENTS : "ghi nhận sự kiện mạng"
```

---

## 5. Sơ đồ Khối Kiến trúc Frontend SPA & 3 Tầng Lazy Loading (`server/app/static/`)

```mermaid
flowchart TB
    HTML["index.html\nChỉ nạp khung giao diện nhẹ + css/app.css + js/app.js\n(KHÔNG nạp sẵn 6 màn hình, KHÔNG nạp sẵn Chart.js 222KB!)"]
    APP["js/app.js (Bộ điều phối Router & Auth)"]
    API["js/api.js\nWrapper fetch() tự đính kèm JWT Bearer\n+ Singleton loadChartJs() chỉ tải Chart.js khi cần"]
    WS["js/ws.js\nKết nối WebSocket /ws/live\nTự động Reconnect khi rớt mạng"]

    HTML --> APP
    APP --> API
    APP --> WS

    subgraph TIER1["LAZY LOADING TẦNG 1: Dynamic ES Module import() theo Tab"]
        V1["views/overview.js"]
        V2["views/node_detail.js"]
        V3["views/topology.js"]
        V4["views/alerts.js"]
        V5["views/network.js"]
        V6["views/admin.js"]
    end

    APP -->|"Chỉ tải file .js khi click mở tab"| TIER1

    subgraph TIER2["LAZY LOADING TẦNG 2: Viewport IntersectionObserver"]
        IO_CHART["Thẻ Node cuộn lọt vào màn hình\n-> mới gọi loadChartJs() & GET /nodes/{id}/series"]
    end

    subgraph TIER3["LAZY LOADING TẦNG 3: Cursor Infinite Scroll"]
        IO_SCROLL["Cuộn chạm đáy bảng (<div sentinel>)\n-> gọi GET /readings?limit=50&before_id=...\n(Không bao giờ tải toàn bộ DB 1 lần!)"]
    end

    V1 --> IO_CHART
    V2 --> IO_SCROLL
    V4 --> IO_SCROLL
```
