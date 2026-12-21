# 06.3 – Công cụ mô phỏng, đo năng lượng, thu log & bộ kiểm thử `pytest`

Files: `server/tools/simulator.py`, `server/tools/gen_schema.py`, `tools/energy_model.py`, `tools/serial_csv_logger.py`, `server/tests/conftest.py`, `test_auth_and_permissions.py`, `test_ingest_alerts_watchdog.py`, `test_stats_commands_pagination_export_ws.py`.

---
## A. `server/tools/simulator.py` – Giả lập Gateway + 5 node (546 dòng)
**Mục đích**: chạy toàn bộ Server/Dashboard khi chưa có mạch thật; dùng cùng đúng hợp đồng API như firmware gateway.

### A.1 Khai báo đầu file (dòng 15–38)
- `from __future__ import annotations`: cho phép viết type hint kiểu mới trên mọi phiên bản Python 3.
- `import argparse` (đọc tham số dòng lệnh), `math` (sin), `random`, `time`, `requests` (HTTP client), `dotenv.load_dotenv` (đọc `server/.env` để lấy `GATEWAY_API_KEY`).
- `SERVER_DIR = Path(__file__).resolve().parent.parent`: `__file__` = đường dẫn file hiện tại; `.resolve()` đường dẫn tuyệt đối; `.parent.parent` lên 2 cấp thư mục (`tools` → `server`).
- `FLAG_TEMP_HIGH = 1 << 0` … `FLAG_IS_RELAY = 1 << 5`: **cùng giá trị bit** với `WSN_FLAG_*` trong C (`wsn_proto.h`). Chữ HOA = hằng số.

### A.2 `@dataclass class SimNode` (41–63)
- `@dataclass` (decorator) tự sinh `__init__`, `__repr__`… từ các dòng khai báo `ten: kieu [= mac_dinh]` → không phải tự viết hàm khởi tạo. Tương tự `struct` trong C nhưng là đối tượng.
- Trường không mặc định (`node_id`, `role`, `ieee`…) bắt buộc truyền; có mặc định (`boot_id: int = 1`, `online: bool = True`…) tùy chọn.
- `buffered_readings: list[dict[str, Any]] = field(default_factory=list)`: **bẫy kinh điển của Python** – không được viết `= []` làm mặc định vì **mọi** đối tượng sẽ dùng chung một list. `default_factory=list` gọi `list()` mới cho từng node.

### A.3 `build_default_nodes(now_ms, sim_period_s) -> dict[int, SimNode]` (66–138)
Trả về dict `node_id → SimNode` cho 5 node: Node 1, 2 `relay` cha = Gateway (`parent_node_id=0`, `hops=1`); Node 3 con của Relay 1 (`parent_short=0x1101`); Node 4, 5 con của Relay 2 (`0x1102`), `hops=2`. Địa chỉ ngắn viết hex `0x1101` (số nguyên Python).

### A.4 `parse_kill_relay(spec)` (141–149)
`"10"` → `(1, 10.0)` (tắt Relay 1 ở giây 10); `"2:15"` → `(2, 15.0)`. `s.split(":", 1)` tách tối đa 1 lần; trả **tuple** `(int, float)` hoặc `None`. Kiểu trả về `Optional[tuple[int, float]]`.

### A.5 `sample_node_reading(node, elapsed_s, now_ms, late=False)` (152–188)
- `node.seq += 1` – sửa trực tiếp đối tượng truyền vào (**tham chiếu**, không phải bản sao): seq tăng kể cả khi gói bị "rớt" sau đó → tạo khoảng trống để thử PDR.
- Mô hình nhiệt độ: `base + 1.4·sin(t/18 + node_id) + nhiễu ngẫu nhiên ±0.18` → đường cong mượt, mỗi node lệch pha.
- Cờ: `flags = FLAG_IS_RELAY if role == "relay" else 0`; vượt ngưỡng → `|=` bật `TEMP_HIGH|HW_ALERT`…; `late` → `FLAG_LATE`.
- `max(-88, min(-42, rssi + randint(-2,2)))` = **kẹp giá trị** (clamp) trong khoảng; RSSI/LQI trôi ngẫu nhiên.
- `retry = 1 if random.random() < 0.14 else 0` – 14% gói phải gửi lại.
- Trả dict đúng tên trường của hợp đồng `docs/api_contract.md`.

### A.6 `node_snapshot(node)` (191–209) – chuyển trạng thái node thành dict cho mảng `nodes[]`.

### A.7 `run_simulator(args)` (212–513) – vòng lặp chính
1. Chuẩn bị URL `args.server.rstrip("/") + "/api/v1/gateway/sync"`, header `X-Gateway-Key`.
2. `time.monotonic()` (đồng hồ đơn điệu, không nhảy khi chỉnh giờ hệ thống) cho thời gian trôi; `time.time()*1000` cho epoch-ms gửi đi.
3. Các list đệm `pending_events / pending_pings / pending_acks` gom dữ liệu để gửi ở chu kỳ sau.
4. `requests.Session()` – tái dùng kết nối TCP.
5. **Mỗi chu kỳ**:
   - *Kịch bản đứt Relay (T6)* (256–310): khi `elapsed >= kill_at_s` → `killed=True, online=False`, phát sự kiện `relay_lost`, và các Leaf con **lưu đệm** một bản tin có cờ LATE. Sau `max(0.5, 0.8·period)` giây → `reroute`: `next((r for r in ... ), None)` (generator + mặc định) tìm Relay còn sống; đổi `parent_node_id/parent_short/hops/rssi` cho từng Leaf; phát `route_changed`.
   - *Thu mẫu* (313–339): bỏ qua node chết hoặc node có cha đã chết; xả `buffered_readings` (sửa lại `parent_*` theo cha mới); `args.loss` → `random.random() < loss` thì `continue` (mất gói sau khi seq đã tăng).
   - Dựng `payload` đúng hợp đồng (`gw_id, gw_epoch_ms, uptime_s, wifi_rssi, zb, readings, nodes, events, pings, cmd_acks`).
   - `session.post(url, json=payload, headers=headers, timeout=10)`; `raise_for_status()` ném lỗi nếu HTTP ≥ 400; `try/except Exception` – lỗi mạng chỉ in cảnh báo (stderr) và thử lại chu kỳ sau; **chỉ khi gửi thành công mới xóa** các list `pending_*` (giống Peek→Pop của firmware).
   - *Thực thi lệnh downlink* (379–479): `permit_join` (ghi thời hạn, nếu Relay đích đã chết → ACK `fail`), `set_config` (`setattr(target_node, k, params[k])` đặt thuộc tính theo tên chuỗi), `ping` (tạo `count` mẫu RTT giả: `18 ms` nếu 1-hop, `39.5 ms` nếu 2-hop, cộng nhiễu; node chết → `ok=False`), `identify`, và lệnh lạ → ACK `fail`.
   - Hết `--duration` → gửi nốt 1 gói chứa ACK/ping còn tồn rồi `break`.
   - `time.sleep(max(0.2, args.period))`.
6. `except KeyboardInterrupt` (Ctrl+C) dừng êm; `finally: session.close()` luôn đóng kết nối.

### A.8 `build_arg_parser()` (516–542)
`argparse.ArgumentParser` khai báo `--server`, `--key`, `--gw-id`, `--period`, `--loss`, `--duration`, `--kill-relay`; `default=os.environ.get("GATEWAY_API_KEY", ...)` lấy mặc định từ biến môi trường.

### A.9 Điểm vào (545–546)
`if __name__ == "__main__":` chỉ chạy khi file được chạy trực tiếp (không chạy khi bị `import`). `raise SystemExit(run_simulator(...))` thoát với mã trả về.

> Ghi chú: hàm chính `run_simulator` định nghĩa ở dòng 212 và được gọi ở dòng 546 – hai tên trùng nhau; nếu sửa tên một nơi nhớ sửa nơi còn lại.

---
## B. `server/tools/gen_schema.py` – sinh `schema.sql` từ models
- `sys.path.insert(0, str(SERVER_DIR))` để `import app` tìm thấy gói `app` dù chạy từ thư mục khác; chú thích `# noqa: E402` tắt cảnh báo linter "import không ở đầu file".
- `Base.metadata.sorted_tables`: các bảng đã **sắp xếp theo phụ thuộc khóa ngoại** (bảng `nodes` trước `readings`).
- `CreateTable(table, if_not_exists=True).compile(dialect=mysql.dialect())` sinh `CREATE TABLE IF NOT EXISTS ...` theo cú pháp MySQL.
- `_inline_index_clause`: biên dịch `CREATE INDEX`, cắt phần ngoặc `( ... )` rồi chèn vào bên trong `CREATE TABLE` (để một câu lệnh duy nhất, chạy lại nhiều lần không lỗi). `ddl.rfind("\n)")` tìm dấu đóng ngoặc cuối.
- `if __name__ == "__main__":` ghi `sql/schema.sql` bằng `out_path.write_text(sql, encoding="utf-8")`.

---
## C. `tools/energy_model.py` – Mô hình năng lượng (Bài T7)
Công thức nền: **điện lượng** $Q = I\cdot t$ (mA·s). Dòng trung bình theo chu kỳ $T$ là $\bar I = \dfrac{\sum Q_i}{T}$. Tuổi thọ $= \dfrac{C_{pin}\cdot\eta}{\bar I}$.
- `@dataclass class HardwareCurrentProfile`: các dòng danh định (mA) và thời gian (s) – sửa bằng số đo thực tế trên Header `J5`.
- `evaluate_leaf_zed(...)`: `i_base` (LDO Iq + MCP shutdown + MCU light sleep) + `i_sample = Q_sample / T_sample` (MCP 200 µA × 250 ms + CPU thức ~4 ms) + `i_report = (1+retry)·Q_tx_rx / T_report` + `i_poll = Q_poll / T_poll` (poll cha mỗi 3 s). Duty cycle = tổng thời gian thức / 1 s. Tuổi thọ giờ = `battery·derating / i_avg`.
- `evaluate_relay_zr(...)`: Relay luôn RX nên $\bar I \approx I_{RX}\,(1-t_{tx}) + I_{TX}\,t_{tx} + I_{MCP}$ ⇒ ≈ 21.7 mA → chỉ ~3 ngày với pin 2000 mAh (⇒ Relay nên cắm điện).
- `main()`: `argparse` (`--capacity-mah`, `--csv`), in bảng căn lề bằng f-string `f"{r['role']:<24}"` (`<24` căn trái 24 ký tự, `>5.1f` căn phải số thực 1 chữ số thập phân); `csv.DictWriter` xuất file `utf-8-sig` (có BOM) để Excel đọc được.

---
## D. `tools/serial_csv_logger.py` – Thu log từ cổng COM
- `import serial` (thư viện `pyserial`) trong `try/except ImportError` để báo lỗi thân thiện.
- `seqs_by_node_boot: dict[tuple[int,int], list[int]] = defaultdict(list)`: `defaultdict(list)` tự tạo list rỗng khi truy cập khóa mới → `seqs[(nid,bid)].append(seq)` không cần kiểm khóa tồn tại. Khóa là **tuple** (bất biến, dùng được làm khóa dict).
- `with serial.Serial(port, baud, timeout=1.0) as ser, open(out, "w", encoding="utf-8-sig", newline="") as fout:` – hai tài nguyên cùng quản lý, tự đóng khi thoát khối.
- Vòng đọc: `ser.readline()` trả `bytes`; `.decode("utf-8", errors="replace")`; dòng bắt đầu `[CSV_RAW],` thì cắt tiền tố, ghi vào file, `split(",")` lấy `node_id` (cột 1), `boot_id` (cột 4), `seq` (cột 5).
- Cuối chương trình: với mỗi `(node, boot)`: `uniq = sorted(set(seqs))`; `expected = uniq[-1] - uniq[0] + 1`; `PDR = len(uniq) / expected * 100` – cùng công thức với server.

---
## E. Bộ kiểm thử `pytest` (`server/tests/`)
**Khái niệm**: Test tự động là các hàm tên bắt đầu `test_`, dùng `assert điều_kiện`; sai → test FAIL. **Fixture** (`@pytest.fixture`) là hàm chuẩn bị tài nguyên; test khai báo tên fixture làm tham số thì pytest tự tạo và truyền vào (cũng là một dạng *dependency injection*). Fixture có `yield`: phần trước `yield` = chuẩn bị, phần sau = dọn dẹp.

### E.1 `conftest.py` (81 dòng)
- Đặt `os.environ[...]` **trước** khi `import app` để `settings` đọc đúng: DB `sqlite:///:memory:`, tắt watchdog (`WATCHDOG_ENABLED=false` để test không có thread nền), khóa test.
- Fixture `client(tmp_path, monkeypatch)`: gán lại các trường `settings.*`; tạo DB SQLite trong thư mục tạm (`tmp_path` do pytest cấp, tự xóa); `monkeypatch.setattr(app_db, "engine", test_engine)` thay engine toàn cục **chỉ trong test này**; `SessionLocal.configure(bind=test_engine)`; `Base.metadata.create_all`; `with TestClient(app) as tc: yield tc` (chạy `lifespan` → seed admin/viewer); sau test `test_engine.dispose()`.
- Các fixture `gw_headers`, `admin_token` (đăng nhập thật qua API, `assert r.status_code == 200, r.text` – chuỗi sau dấu phẩy hiện khi assert hỏng), `viewer_token`, `admin_headers`, `viewer_headers` (`{"Authorization": f"Bearer {token}"}`). Fixture có thể phụ thuộc fixture khác (chuỗi).

### E.2 `test_auth_and_permissions.py`
- `test_healthz_and_spa_assets`: `/healthz` trả `{"status":"ok","db":True}`; `/` chứa "WSN Zigbee"; vòng `for asset in (...)` kiểm 9 file tĩnh (CSS, JS, 6 view, Chart.js) trả 200 – bảo đảm lazy-load không gặp 404.
- `test_login_and_role_permissions`: sai mật khẩu → 401; không token → 401; `role` đúng; viewer **đọc được** 9 API giám sát; viewer gọi 5 API ghi → **403**.
- `test_gateway_key_protection`: thiếu/ sai `X-Gateway-Key` → 401.

### E.3 `test_ingest_alerts_watchdog.py`
- `test_idempotent_ingest_and_multihop_topology`: gửi 2 reading → `accepted.readings == 2`; gửi lại 2 cũ + 1 mới → `readings == 1`, `duplicates == 2` (**idempotent**); kiểm tra `links` chứa `(1,0)` (Relay→Gateway) và `(3,1)` (Leaf 3→Relay 1) = bằng chứng ≥2-hop.
- `test_temperature_alert_hysteresis_and_ack`: vượt ngưỡng mở đúng **1** cảnh báo `temp_high`; vượt tiếp chỉ cập nhật `value` (không mở thêm); giảm xuống nhưng còn trong vùng trễ 0.5°C → vẫn mở; admin `ack` → `acked=True, acked_by="admin"`; hạ dưới `high−0.5` → đóng (`state == "closed"`).
- `test_watchdog_relay_lost_and_recovery`: gọi trực tiếp hàm quét của watchdog, kỳ vọng `offline == 1`, sự kiện `node_offline` & `relay_lost`; có dữ liệu lại → cảnh báo tự đóng.

### E.4 `test_stats_commands_pagination_export_ws.py`
- `test_pdr_seq_gaps_and_ping_stats`: dãy seq có lỗ → `expected=12, received=8, lost=4, gap_count=2, pdr_pct=66.67` (8/12); ping: `n=5, loss_pct=20.0, avg=50.0, p50=45.0, max=80.0`.
- `test_downlink_command_queue_and_acks`: admin tạo 3 lệnh; lần `/sync` đầu trả đúng thứ tự `[cmd1, cmd2, cmd3]` (đã chuyển `sent`); lần sau `commands == []` (**chỉ giao một lần**); gửi `cmd_acks` → `ok`, `fail`, còn lệnh 3 vẫn `sent`; node nhận cấu hình mới (`report_period_s == 60`).
- `test_cursor_pagination_series_downsample_and_exports`: 115 bản ghi, `limit` 50 → đúng **3 trang**, các id giảm dần, đủ 115 id không trùng/thiếu; `/series?max_points=25` → ≤ 25 điểm và tổng `count == 115` (không mất mẫu khi gộp xô); CSV bắt đầu bằng `b"\xef\xbb\xbf"` (BOM); `csv.DictReader` đọc đúng 115 dòng; XLSX mở bằng `openpyxl` có 116 hàng (1 tiêu đề + 115).
- `test_websocket_live_push`: kết nối `/ws/live?token=...` bằng `client.websocket_connect`, gửi sync rồi nhận tin `reading`/`node` đẩy tức thời.

**Chạy**: `cd server; .\.venv\Scripts\pytest.exe tests -v` → kỳ vọng 10 test PASSED.
