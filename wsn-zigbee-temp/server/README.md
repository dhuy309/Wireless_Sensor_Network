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

---

## 7. Triển khai Online (Render / Aiven / Railway)

Server chạy hoàn toàn bằng Docker-less Python (uvicorn) nên triển khai được miễn phí. Firmware gateway đã hỗ trợ HTTPS (crt bundle `esp_crt_bundle_attach`), nên chỉ cần đặt URL server dạng `https://<domain>/api/v1/gateway/sync` trong menuconfig gateway.

### 7.1. Phương án khuyến nghị: App ở Render Free + CSDL PostgreSQL ở Aiven Free

Dùng `render.yaml` có sẵn ở thư mục gốc repo. Kiến trúc gọn nhất:

| Thành phần | Nơi chạy | Chi phí | Lưu ý |
|---|---|---|---|
| Web + Dashboard (FastAPI) | Render Web Service (free, Singapore) | $0 | Ngủ sau 15 phút không có request, tự thức ~1 phút; gateway poll 5 giây nên trong lúc chạy sẽ không ngủ |
| CSDL PostgreSQL | Aiven PostgreSQL Free (1 VM, 1GB) | $0 | Bền vững, không hết hạn 30 ngày; mật khẩu truy cập dùng ở biến `DATABASE_URL` |
| Firmware OTA | Lưu trong cột `firmware_images.data` (LONGBLOB) | — | Render Free có đĩa tạm thời, ảnh firmware mất khi redeploy/spin-down nên server đã lưu bản sao trong DB |

Các bước:

1. **Tạo database Aiven Free**: tạo project → tạo PostgreSQL service (plan Free) → copy URI dạng `postgresql://user:password@host:port/dbname`. Server tự đổi sang driver `psycopg` và tự thêm `sslmode=require`.
2. **Tạo service Render từ Blueprint**: repo phải nằm trên GitHub (cá nhân/ nhóm). Render Dashboard → New → Blueprint → chọn repo → Render đọc `render.yaml`, tạo web service `wsn-zigbee-server` (thư mục `wsn-zigbee-temp/server`) và database `wsn-zigbee-db`.
3. **Nhập biến môi trường khi tạo Blueprint**:
   - `GATEWAY_API_KEY`: phải trùng `CONFIG_WSN_GATEWAY_API_KEY` trong firmware gateway.
   - `ADMIN_PASSWORD`, `VIEWER_PASSWORD`: đổi khỏi mặc định.
   - `DATABASE_URL`: nếu dùng DB riêng của Render (free chỉ sống 30 ngày) thì để mặc định; nếu dùng Aiven thì dán URI Aiven vào đây (thì có thể xoá block `databases:` trong `render.yaml` hoặc xoá database tạo kèm).
4. **Sau khi deploy**: lấy domain `https://<ten>.onrender.com`; kiểm tra `https://<ten>.onrender.com/healthz` và mở dashboard.
5. **Cấu hình gateway** (menuconfig hoặc `gateway/sdkconfig.local.defaults`):
   - URL: `https://<ten>.onrender.com/api/v1/gateway/sync`
   - API key: trùng `GATEWAY_API_KEY`
   - Chỉ dùng cổng HTTPS 443; certificate đã xác thực bằng crt bundle của ESP-IDF.
6. **Nạp firmware OTA**: Dashboard → Firmware → upload file `.bin` → chọn node → Start OTA. Ảnh firmware lưu trong DB nên không sợ mất khi Render khởi động lại.

### 7.2. Phương án dùng chung 1 nền tảng: Railway Free

Railway cấp $5 credit miễn phí mỗi tháng (không cần thẻ): tạo project → Deploy from GitHub repo → Root Directory `wsn-zigbee-temp/server`, Start Command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, thêm biến môi trường như trên. Có thể thêm database PostgreSQL/MySQL ngay trong project. Lưu ý Railway cũng dùng đĩa tạm thời — firmware đã lưu trong DB nên chạy được; credit hết thì hibernate.

### 7.3. So sánh nhanh

| Tiêu chí | Render + Aiven | Railway | VPS (nếu có ngân sách) |
|---|---|---|---|
| Miễn phí | Có (giới hạn như bảng trên) | $5 credit/tháng | Không |
| CSDL bền | Aiven free lâu dài | Credit giới hạn dung lượng | Ổ đĩa cứng thật |
| Trải nghiệm đơn giản | render.yaml có sẵn | Deploy ít cấu hình | Tự cài systemd/nginx |
| HTTPS | Tự động | Tự động | Tự cấu hình |

**Lưu ý chung**: chế độ Free dùng đĩa tạm thời (ephemeral), nên mọi dữ liệu phải nằm trong DB (đã xử lý: firmware lưu DB, dữ liệu chính ở PostgreSQL/MySQL) hoặc trên volume trả phí. Siêu thị web bị ngủ khi không có request thì gateway poll sẽ giữ nó thức trong giờ làm việc.
### 7.4. Chạy ngay bằng Cloudflare Quick Tunnel (không cần tài khoản)

Khi cần một URL HTTPS công khai để gateway ESP32-C6 gọi ngay (ví dụ demo trong lab), chạy script có sẵn:

```powershell
cd .\wsn-zigbee-temp\server
.\start_online.ps1 -Restart
```

Script sẽ khởi động uvicorn (dùng `.env`, hiện trỏ tới Aiven PostgreSQL), mở Cloudflare Quick Tunnel và in ra URL dạng `https://<ten>.trycloudflare.com`. Cập nhật `CONFIG_WSN_SERVER_SYNC_URL` trong `gateway/sdkconfig.local.defaults` rồi build/nạp lại gateway.

Lưu ý: URL Quick Tunnel đổi mỗi lần chạy lại cloudflared và chỉ sống khi máy bật/tunnel còn chạy. Cần URL cố định 24/7 thì dùng Blueprint Render ở mục 7.1.
### 7.5. URL cố định đã triển khai: Render

Server đã được deploy bằng Render Blueprint từ fork `dhuy309/Wireless_Sensor_Network`:

- Dashboard công khai: https://wsn-zigbee-server.onrender.com/
- Health: https://wsn-zigbee-server.onrender.com/healthz
- Gateway sync: https://wsn-zigbee-server.onrender.com/api/v1/gateway/sync (header `X-Gateway-Key`)

Firmware gateway đã được cấu hình `CONFIG_WSN_SERVER_SYNC_URL` trỏ về URL trên. Gói Free sẽ ngủ sau 15 phút không có request; gateway poll mỗi ~4-5 giây nên khi gateway bật thì service luôn thức. Lần gọi đầu tiên sau khi ngủ có thể mất ~30-60 giây để khởi động lại.