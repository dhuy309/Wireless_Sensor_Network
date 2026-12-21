# Bộ Tài liệu Giải thích Chi tiết Kiến trúc & Từng Dòng Code Toàn Dự án WSN Zigbee (EE4552)

Chào mừng cậu đến với **Bộ Sách Hướng dẫn Đọc Hiểu Toàn bộ Mã nguồn** của dự án `wsn-zigbee-temp`. Bộ tài liệu này được biên soạn theo phong cách **dành cho người mới bắt đầu học lập trình**, đi từ bức tranh kiến trúc tổng thể, sơ đồ khối, hành trình vận hành của gói tin, cẩm nang con trỏ / cấu trúc / con trỏ hàm, cho đến **giải thích chi tiết từng dòng code của tất cả các file** trong dự án.

---

## Lộ trình Đọc Đề xuất (Từ Chưa Biết Gì Đến Nắm Trọn Toàn Hệ thống)

1. **Bước 1 – Nắm bức tranh lớn & nền tảng cú pháp** (đọc Chương `01` trước tiên — khoảng 25 phút):
   - Nhìn sơ đồ khối biết toàn dự án có những mảnh ghép nào và chúng nói chuyện với nhau ra sao.
   - Đọc *Cẩm nang nền tảng* để hiểu rõ con trỏ `*`, lấy địa chỉ `&`, mũi tên con trỏ cấu trúc `->`, con trỏ hàm `Callback`, `static`/`volatile`, bitmask `1U << n`, FreeRTOS Task/Mutex trước khi mở code C.
2. **Bước 2 – Đọc phần Giao thức Dùng chung** (Chương `02`): Hiểu chiếc phong bì nhị phân 39-byte bay trong không trung và thuật toán lùi tránh đụng độ gói tin.
3. **Bước 3 – Đọc Firmware Mạch Cảm biến `ESP32-H2` + `MCP9808`** (Chương `03`): Hiểu cách vi điều khiển điều khiển chân GPIO theo mạch nguyên lý Altium, giao tiếp I2C đọc nhiệt độ và gửi đa chặng qua Zigbee.
4. **Bước 4 – Đọc Firmware Gateway `ESP32-C6`** (Chương `04`): Hiểu cách một con chip vừa thu sóng Zigbee vừa đẩy JSON qua Wi-Fi lên Server mà không mất gói.
5. **Bước 5 – Đọc Backend `FastAPI` + `MySQL 8.0`** (Chương `05`): Hiểu cách Server cất dữ liệu vào CSDL, tự phát hiện đứt Relay, tính PDR/RTT và xuất Excel.
6. **Bước 6 – Đọc Web Dashboard `3-Tier Lazy Loading` & Bộ Công cụ Test** (Chương `06`): Hiểu cách trình duyệt vẽ sơ đồ cây SVG thời gian thực và tải lười 3 tầng mượt mà.

---

## Mục lục Toàn bộ 22 Tài liệu Giải thích Chi tiết

### Chương 01 – Kiến trúc Tổng thể, Luồng Vận hành & Cẩm nang Cú pháp Nền tảng
1. [01_so_do_khoi_kien_truc_toan_he_thong.md](./01-kien-truc-va-van-hanh/01_so_do_khoi_kien_truc_toan_he_thong.md)  
   *Sơ đồ khối toàn bộ 4 tầng hệ thống, sơ đồ phụ thuộc module của Firmware Node, Firmware Gateway, Backend FastAPI, sơ đồ ER 9 bảng MySQL và sơ đồ 3 tầng Lazy Loading.*
2. [02_hanh_trinh_du_lieu_va_cach_du_an_van_hanh.md](./01-kien-truc-va-van-hanh/02_hanh_trinh_du_lieu_va_cach_du_an_van_hanh.md)  
   *Theo chân từng mili-giây vận hành thực tế qua 5 kịch bản: Khởi động, Gửi nhiệt độ 2-hop lên Web, Gửi lệnh cấu hình ngược xuống nút đang ngủ, Rút nguồn Relay tự động Reroute, và Cuộn trang Lazy Loading.*
3. [03_cam_nang_nen_tang_cho_nguoi_moi_hoc_code.md](./01-kien-truc-va-van-hanh/03_cam_nang_nen_tang_cho_nguoi_moi_hoc_code.md)  
   *Giải mã từ gốc: quy ước đặt tên (`s_`, `g_`, `_t`, `_c100`), kiểu số `<stdint.h>`, `static`/`const`/`volatile`, con trỏ `*` & `&`, `.` vs `->`, `void *`, Con trỏ hàm Callback, phép toán bit, `__attribute__((packed))`, và FreeRTOS Task/Mutex/EventGroup.*

---

### Chương 02 – Hệ thống Build ESP-IDF & Các Module Giao thức Dùng chung
4. [01_he_thong_build_cmake_kconfig_partitions.md](./02-firmware-dung-chung-va-build/01_he_thong_build_cmake_kconfig_partitions.md)  
   *Giải thích từng dòng: `CMakeLists.txt`, `idf_component.yml`, bảng chia ô nhớ Flash `partitions.csv`, `sdkconfig.defaults`, 5 file profile `relay1..leaf5.defaults`, menu cấu hình `Kconfig.projbuild`, và script `build_all.bat` / `build_all.ps1`.*
5. [02_wsn_proto_giao_thuc_khung_tin_va_crc8.md](./02-firmware-dung-chung-va-build/02_wsn_proto_giao_thuc_khung_tin_va_crc8.md)  
   *Giải thích từng dòng: `wsn_proto.h` & `wsn_proto.c` — toàn bộ 7 cấu trúc gói tin nhị phân, cờ bit `WSN_FLAG_*`, thuật toán kiểm lỗi đa thức CRC-8 `0x31`, và hàm đổi địa chỉ IEEE EUI-64.*
6. [03_wsn_backoff_tranh_xung_dot_beb_jitter.md](./02-firmware-dung-chung-va-build/03_wsn_backoff_tranh_xung_dot_beb_jitter.md)  
   *Giải thích từng dòng: `wsn_backoff.h` & `wsn_backoff.c` — cơ chế chống đồng bộ va chạm Jitter $\pm 10\%$ và thuật toán lùi mũ nhị phân có cắt ngọn (Truncated BEB).*

---

### Chương 03 – Firmware 5 Node Cảm biến (`ESP32-H2-MINI-1-H4S` + `MCP9808-E/MS`)
7. [01_main_va_node_store_nvs.md](./03-firmware-node-esp32h2/01_main_va_node_store_nvs.md)  
   *Giải thích từng dòng: `node/main/main.c`, `node_store.h` & `node_store.c` (khởi tạo Flash NVS, tự tăng `boot_id` và lưu cấu hình không mất khi tắt điện).*
8. [02_board_hal_chan_gpio_nut_nhan_led.md](./03-firmware-node-esp32h2/02_board_hal_chan_gpio_nut_nhan_led.md)  
   *Giải thích từng dòng: `board.h` & `board.c` (đối chiếu schematic Altium, LED `IO0`, chống dội nút `BOOT IO9` nhấn ngắn/giữ 3s qua con trỏ hàm Callback, chân cảnh báo `IO12_Alert` đánh thức ngủ Light Sleep).*
9. [03_mcp9808_driver_cam_bien_i2c.md](./03-firmware-node-esp32h2/03_mcp9808_driver_cam_bien_i2c.md)  
   *Giải thích từng dòng: `mcp9808.h` & `mcp9808.c` (giao tiếp I2C Master `IO10/IO11` địa chỉ `0x18`, đọc thanh ghi 16-bit Big-Endian, giải mã số bù hai 13-bit sang `0.01°C`, cửa sổ cảnh báo phần cứng và chế độ ngủ `0.1 µA`).*
10. [04_node_zb_stack_zigbee_router_va_sleepy_ed.md](./03-firmware-node-esp32h2/04_node_zb_stack_zigbee_router_va_sleepy_ed.md)  
    *Giải thích từng dòng: `node_zb.h` & `node_zb.c` (524 dòng: cấu hình Relay Router vs Leaf Sleepy End Device, quét Neighbor/Route Table lấy `parent_short`/`hops`/`RSSI`/`LQI`, Custom Cluster `0xFF10`, phản hồi Ping RTT và ngủ `esp_zb_sleep_now()`).*
11. [05_node_app_may_trang_thai_ring_buffer_retry.md](./03-firmware-node-esp32h2/05_node_app_may_trang_thai_ring_buffer_retry.md)  
    *Giải thích từng dòng: `node_app.h` & `node_app.c` (439 dòng: bộ đệm vòng Ring Buffer 16 gói chống mất dữ liệu khi đứt Relay, khóa Mutex, đèn hiệu EventGroup, vòng lặp lấy mẫu – gửi – chờ ACK – tự động Rejoin).*

---

### Chương 04 – Firmware Gateway Đa Giao thức (`ESP32-C6`: Zigbee Coordinator + Wi-Fi 6)
12. [01_main_gw_time_va_gw_wifi_coexist.md](./04-firmware-gateway-esp32c6/01_main_gw_time_va_gw_wifi_coexist.md)  
    *Giải thích từng dòng: `gateway/main/main.c`, `gw_time.h/.c` (đồng bộ giờ SNTP & bù giờ Server), `gw_wifi.h/.c` (kết nối Wi-Fi tự động & chia sẻ anten `esp_coex_wifi_i154_enable`).*
13. [02_gw_registry_bang_node_chong_trung_hang_doi.md](./04-firmware-gateway-esp32c6/02_gw_registry_bang_node_chong_trung_hang_doi.md)  
    *Giải thích từng dòng: `gw_registry.h` & `gw_registry.c` (bảng quản lý node, suy luận `parent_node_id` & số hop, lọc trùng LRU 8 `seq`, phát hiện `relay_lost`/`route_changed`, xuất `[CSV_RAW]`, và Macro sinh 8 hàm hàng đợi vòng).*
14. [03_gw_zb_coordinator_ack_rtt_permit_join.md](./04-firmware-gateway-esp32c6/03_gw_zb_coordinator_ack_rtt_permit_join.md)  
    *Giải thích từng dòng: `gw_zb.h` & `gw_zb.c` (508 dòng: Coordinator `0x0000`, APS Observer thu LQI, trả ACK tức thì, tiến trình bắn Ping đo RTT bằng Binary Semaphore, và kỹ thuật mở Permit-Join riêng trên từng Relay để ép 2-hop).*
15. [04_gw_cmd_va_gw_uplink_http_json_sync.md](./04-firmware-gateway-esp32c6/04_gw_cmd_va_gw_uplink_http_json_sync.md)  
    *Giải thích từng dòng: `gw_cmd.h/.c` & `gw_uplink.h/.c` (dựng & đọc cây con trỏ `cJSON`, callback gom dữ liệu `esp_http_client`, giao thức `Peek -> POST 200 OK -> Pop` bảo toàn dữ liệu 100%).*

---

### Chương 05 – Backend Server (`Python FastAPI` + `SQLAlchemy 2.x` + `MySQL 8.0`)
16. [01_cau_hinh_db_models_va_mysql_schema.md](./05-server-fastapi-va-mysql/01_cau_hinh_db_models_va_mysql_schema.md)  
    *Giải thích từng dòng: `.env.example`, `requirements.txt`, `run.ps1`, `constants.py`, `timeutil.py`, `config.py`, `db.py`, `models.py` (9 class ORM) đối chiếu với `sql/schema.sql`.*
17. [02_schemas_security_deps_serializers_main.md](./05-server-fastapi-va-mysql/02_schemas_security_deps_serializers_main.md)  
    *Giải thích từng dòng: `schemas.py` (Pydantic validation), `security.py` (băm mật khẩu `PBKDF2` + ký `JWT`), `deps.py` (Dependency Injection kiểm tra quyền), `serializers.py` & `main.py` (`lifespan`).*
18. [03_services_xu_ly_nghiep_vu_cot_loi.md](./05-server-fastapi-va-mysql/03_services_xu_ly_nghiep_vu_cot_loi.md)  
    *Giải thích từng dòng cả 8 module nghiệp vụ trong `app/services/`: `seed.py`, `node_state.py`, `alert_engine.py` (Hysteresis 0.5°C), `command_queue.py`, `ingest.py`, `watchdog.py`, `stats.py` (PDR & RTT p50/p95), `live_hub.py`.*
19. [04_routers_12_module_api_rest_va_websocket.md](./05-server-fastapi-va-mysql/04_routers_12_module_api_rest_va_websocket.md)  
    *Giải thích từng dòng cả 12 router trong `app/routers/`: `auth`, `gateway`, `nodes` (Cursor Pagination & Downsample `/series`), `readings`, `alerts`, `events`, `topology`, `thresholds`, `commands`, `stats`, `export` (CSV BOM & Excel stream), `ws`.*

---

### Chương 06 – Web Dashboard SPA (`3-Tier Lazy Loading`) & Bộ Công cụ Mô phỏng / Kiểm thử
20. [01_nen_tang_spa_html_css_api_ws_app.md](./06-dashboard-lazy-load-va-cong-cu-test/01_nen_tang_spa_html_css_api_ws_app.md)  
    *Giải thích từng dòng: `index.html`, `css/app.css` (Dark/Light theme), `js/api.js` (JWT fetch + nạp động Chart.js), `js/ws.js` (WebSocket tự nối lại), `js/app.js` (bộ định tuyến `import()` Lazy Loading Tầng 1).*
21. [02_views_6_man_hinh_giao_dien_lazy_load.md](./06-dashboard-lazy-load-va-cong-cu-test/02_views_6_man_hinh_giao_dien_lazy_load.md)  
    *Giải thích từng dòng cả 6 màn hình trong `js/views/`: `overview.js` (`IntersectionObserver` Tầng 2), `node_detail.js` (Infinite Scroll Tầng 3 + tính năng lượng T7), `topology.js` (vẽ đồ họa SVG cây đa chặng), `alerts.js`, `network.js`, `admin.js`.*
22. [03_cong_cu_mo_phong_do_nang_luong_va_pytest.md](./06-dashboard-lazy-load-va-cong-cu-test/03_cong_cu_mo_phong_do_nang_luong_va_pytest.md)  
    *Giải thích từng dòng: bộ giả lập 5 node `server/tools/simulator.py`, `gen_schema.py`, công cụ tính pin `tools/energy_model.py`, thu log cổng COM `tools/serial_csv_logger.py`, và bộ 10 bài test tự động `server/tests/*.py`.*
