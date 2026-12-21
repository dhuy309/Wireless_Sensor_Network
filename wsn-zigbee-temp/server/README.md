# WSN Zigbee Multi-hop Temperature Server & Dashboard SPA

Hệ thống **Backend (FastAPI + SQLAlchemy 2.x + MySQL 8.0)** và **Frontend Dashboard SPA (3-Tier Lazy Loading + Realtime WebSocket)** phục vụ đề tài mạng cảm biến không dây Zigbee đa chặng (**1 Gateway Coordinator ESP32-C6** + **2 Relay Router ESP32-H2** + **3 Leaf Sleepy End Device ESP32-H2**).

---

## 1. Kiến trúc & Tính năng Nổi bật

- **Tuân thủ 100% Hợp đồng API (`docs/api_contract.md`)**:
  - Đồng bộ hai chiều Gateway `POST /api/v1/gateway/sync` (bảo vệ bằng `X-Gateway-Key`): tiếp nhận **idempotent** theo khóa duy nhất `(node_id, boot_id, seq)`, tự động phân giải quan hệ cha-con đa chặng, thu nhận sự kiện mạng & đo đạc Ping, đồng thời trả hàng đợi lệnh downlink (`set_config`, `ping`, `permit_join`, `identify`) và đối soát `cmd_acks`.
  - Động cơ cảnh báo tự động: `temp_high` / `temp_low` với **Hysteresis 0.5°C** (hỗ trợ ngưỡng riêng từng node và fallback ngưỡng chung), `hw_alert` (cờ comparator MCP9808), `sensor_err`, cùng tiến trình nền **Watchdog** (10 giây/lần) tự phát hiện `node_offline` và `relay_lost` khi quá `3 × period_s + 15s`.
  - Thống kê chất lượng mạng (`/api/v1/stats/network`, `/api/v1/stats/pings`): tính **PDR (%)** theo khoảng trống `seq` trong từng `boot_id` (`expected = max_seq - min_seq + 1`) và phân vị độ trễ RTT (`avg`, `p50`, `p95`, `max`, `loss_pct`).
  - Xuất báo cáo trực tiếp cho các bài đo kiểm T2–T7: `readings.csv`, `pings.csv`, `events.csv` (streaming có **UTF-8 BOM** mở chuẩn tiếng Việt trong Microsoft Excel) và `readings.xlsx` (`openpyxl` chế độ `write_only=True`).
- **Dashboard SPA Tiếng Việt với 3 Tầng Lazy Loading (Không phụ thuộc CDN ngoài)**:
  1. **Tầng 1 — Route/Tab Code-Splitting**: 6 phân hệ (`overview.js`, `node_detail.js`, `topology.js`, `alerts.js`, `network.js`, `admin.js`) chỉ nạp động qua `import()` khi người dùng chuyển tới tab đó lần đầu tiên.
  2. **Tầng 2 — Viewport & Component Lazy Loading**: Biểu đồ mini của từng thẻ Node và thư viện `chart.umd.min.js` chỉ được nạp khi thẻ cuộn vào khung nhìn (`IntersectionObserver`).
  3. **Tầng 3 — Cursor Pagination Infinite Scroll**: Bảng lịch sử nhiệt độ, cảnh báo và sự kiện tải từng trang 50 bản ghi theo con trỏ `next_before_id` (`WHERE id < before_id ORDER BY id DESC`), tuyệt đối không dùng `OFFSET`.

---

## 2. Khởi tạo Cơ sở dữ liệu MySQL 8.0

Đăng nhập MySQL 8.0 bằng tài khoản quản trị và tạo database + user cho ứng dụng:

```sql
CREATE DATABASE IF NOT EXISTS wsn_zigbee
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'wsn_user'@'127.0.0.1' IDENTIFIED BY 'wsn_pass';
CREATE USER IF NOT EXISTS 'wsn_user'@'localhost' IDENTIFIED BY 'wsn_pass';

GRANT ALL PRIVILEGES ON wsn_zigbee.* TO 'wsn_user'@'127.0.0.1';
GRANT ALL PRIVILEGES ON wsn_zigbee.* TO 'wsn_user'@'localhost';
FLUSH PRIVILEGES;
```

Nạp cấu trúc bảng và chỉ mục từ file `sql/schema.sql` (hoặc để FastAPI tự tạo qua SQLAlchemy khi khởi động):

```powershell
Get-Content .\sql\schema.sql -Encoding UTF8 | mysql -u wsn_user -p wsn_zigbee
```

---

## 3. Cài đặt Môi trường & Cấu hình `.env`

Tại thư mục `server/` trên Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
```

Mở file `.env` và kiểm tra các thông số quan trọng:
- `DATABASE_URL=mysql+pymysql://wsn_user:wsn_pass@127.0.0.1:3306/wsn_zigbee?charset=utf8mb4`
  *(Nếu muốn chạy thử nhanh trên máy chưa cấu hình MySQL, có thể đặt `DATABASE_URL=sqlite:///./wsn_dev.db` hoặc dùng cờ `-Sqlite` của `run.ps1`)*.
- `GATEWAY_API_KEY`: phải khớp với khóa cấu hình trong `menuconfig` của firmware Gateway ESP32-C6.
- `JWT_SECRET`: chuỗi bí mật tối thiểu 32 ký tự để ký JWT cho Dashboard.
- `ADMIN_USER` / `ADMIN_PASSWORD` và `VIEWER_USER` / `VIEWER_PASSWORD`: tài khoản được seed tự động lần đầu.

---

## 4. Khởi chạy Server & Mở Dashboard

### Chạy với cấu hình trong `.env` (MySQL 8.0):
```powershell
.\run.ps1 -Port 8000
```

### Chạy nhanh chế độ thử nghiệm cục bộ với SQLite:
```powershell
.\run.ps1 -Port 8000 -Sqlite
```

Hoặc gọi trực tiếp `uvicorn`:
```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```

- Mở trình duyệt truy cập Dashboard: **http://127.0.0.1:8000/**
- Kiểm tra sức khỏe hệ thống: **http://127.0.0.1:8000/healthz**
- Tài liệu OpenAPI (Swagger): **http://127.0.0.1:8000/docs**

---

## 5. Chạy Công cụ Giả lập Gateway 5 Node (`tools/simulator.py`)

Khi chưa cắm mạch phần cứng ESP32-C6/ESP32-H2, dùng `simulator.py` để bơm dữ liệu thời gian thực của 5 node (Node 1–2 `relay` 1-hop, Node 3 `leaf` 2-hop qua Relay 1, Node 4–5 `leaf` 2-hop qua Relay 2), phản hồi lệnh cấu hình/Ping từ Dashboard và mô phỏng đứt Relay tự định tuyến lại (Bài kiểm thử T6):

```powershell
# Chạy liên tục chu kỳ 2 giây, tỷ lệ rớt gói vô tuyến 3%
.\.venv\Scripts\python.exe .\tools\simulator.py --server http://127.0.0.1:8000 --key wsn-zigbee-gw-secret-key-2026 --period 2 --loss 0.03

# Demo Bài T6: Ngắt Relay 1 tại giây thứ 8 để quan sát cảnh báo relay_lost và Node 3 tự chuyển tuyến sang Relay 2
.\.venv\Scripts\python.exe .\tools\simulator.py --server http://127.0.0.1:8000 --key wsn-zigbee-gw-secret-key-2026 --period 2 --kill-relay 8 --duration 25
```

---

## 6. Chạy Bộ Kiểm thử Tự động (`pytest`)

Bộ test sử dụng SQLite cô lập nên không ảnh hưởng dữ liệu MySQL đang vận hành:

```powershell
.\.venv\Scripts\pytest.exe -v
```
