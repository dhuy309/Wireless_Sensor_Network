# 05.4 – 12 Router REST & WebSocket (`server/app/routers/`)

## 0. Khái niệm nền dành cho người mới
- **Router** = nhóm các "cửa" (endpoint) HTTP. `router = APIRouter(prefix="/api/v1/nodes", tags=["nodes"])` gom mọi đường dẫn bắt đầu bằng `/api/v1/nodes`; `tags` chỉ để nhóm trong trang tài liệu `/docs`.
- **Decorator `@router.get("")`**: dòng bắt đầu bằng `@` là *trang trí hàm*. Bản chất: gọi `router.get("")(ham)` – tức **truyền hàm vào một hàm khác** để đăng ký "khi có GET tới đường dẫn này, hãy gọi hàm kia" (giống đăng ký con trỏ hàm callback trong C).
- **Type hints làm hợp đồng**: tham số `limit: int = Query(default=50, ge=1, le=500)` – FastAPI đọc kiểu `int` và ràng buộc `1 ≤ limit ≤ 500`, tự trả lỗi 422 nếu client gửi sai. `Optional[int] = Query(default=None)` = số nguyên hoặc vắng mặt (`None`). `alias="from_ms"` cho phép tham số URL tên `from_ms` trong khi biến Python tên `from_ms_q` (tránh trùng với hàm `from_ms` import từ `timeutil`).
- **`Depends(...)` (Dependency Injection)**: truyền *một hàm* để FastAPI tự gọi trước khi chạy thân endpoint rồi nhét kết quả vào tham số. `db: Session = Depends(get_db)` → cấp phiên DB (generator có `yield` nên sau khi xong tự `close`). `_user: CurrentUser = Depends(current_user)` → kiểm tra JWT; dấu `_` đầu tên = "tôi cần kiểm quyền nhưng không dùng biến". `Depends(require_admin)` → viewer bị chặn `403`.
- **Tham chiếu trong Python**: `a = db.get(Alert, 5)` không copy; `a` là *tham chiếu* tới object ORM. Gán `a.acked = True` rồi `db.commit()` → SQLAlchemy phát hiện thuộc tính đổi (dirty tracking) và sinh `UPDATE`.
- **Cursor pagination** (dùng ở readings/alerts/events): thay vì `OFFSET` (MySQL phải đếm bỏ N dòng → chậm dần), dùng `WHERE id < before_id ORDER BY id DESC LIMIT n+1` – nhảy thẳng bằng chỉ mục khóa chính, luôn nhanh. Lấy **n+1** dòng: nếu thực sự trả về n+1 dòng → còn trang sau (`has_more`), cắt còn n, và `next_before_id = id của dòng cuối trang`.

## 1. `auth.py` (47 dòng)
- Dòng 16 tạo router prefix `/api/v1/auth`.
- `login(body: LoginIn, db)` (dòng 19–38): FastAPI tự parse JSON thành `LoginIn` (Pydantic). Dòng 21–23: `select(User).where(User.username == body.username.strip(), User.active.is_(True)).limit(1)` → `.scalar_one_or_none()` trả object `User` hoặc `None`. Dòng 24: nếu không có user **hoặc** mật khẩu sai → cùng **một** thông báo 401 (không tiết lộ "tài khoản không tồn tại" – chống dò tài khoản). `verify_password` dùng so sánh hằng thời gian. Dòng 29–30: ghi `last_login_at`. Dòng 31: `token, expires_in = create_access_token(...)` (trả **tuple**, giải nén thành 2 biến). Trả dict gồm `access_token`, `role`...
- `me(user = Depends(current_user))` (41–47): trả danh tính từ token.

## 2. `gateway.py` (18 dòng)
`@router.post("/sync", dependencies=[Depends(gateway_auth)])` – dùng tham số `dependencies=` khi chỉ cần **chạy kiểm tra** (header `X-Gateway-Key`) mà không cần giá trị. `payload: SyncIn` tự validate toàn bộ JSON gateway gửi; thân hàm chỉ gọi `ingest_sync(db, payload)` (logic ở tầng service – router giữ mỏng).

## 3. `nodes.py` (243 dòng)
- Import `Notifier, state_lock` từ `live_hub`: `state_lock` là `threading.Lock` bảo vệ vùng "ghi DB + phát tin" tránh hai request đua nhau.
- `list_nodes` (22–31): `.scalars().all()` → list `Node`; `open_alert_map(db, ids)` trả dict `node_id → [loại cảnh báo đang mở]`; `[node_dict(n, amap.get(n.node_id, [])) for n in nodes]` là **list comprehension**.
- `get_node` (34–48): `db.get(Node, node_id)` tra khóa chính; `None` → `raise HTTPException(404)`; thêm `effective_high_c/low_c` (ngưỡng áp dụng thực tế sau khi fallback).
- `get_node_readings` (51–77): lọc `node_id`, `id < before_id`, khoảng thời gian (`from_ms(ms)` đổi epoch-ms → `datetime`), sắp xếp `id DESC`, `limit(limit+1)`; `has_more = len(rows) > limit`; `page = rows[:limit]`; `next_before_id = page[-1].id if (has_more and page) else None`.
- **`get_node_series` (80–186) – downsample cho biểu đồ**:
  1. `filters = [...]` list điều kiện, dùng `.where(*filters)` (dấu `*` = giải nén list thành đối số).
  2. Truy vấn tổng hợp `min/max/count` một lần.
  3. Nếu số điểm ≤ `max_points` → trả nguyên từng điểm (`min=max=avg`).
  4. Ngược lại: `bucket_ms = ceil((span+1)/max_points)`; mỗi bản ghi tính chỉ số xô `idx = (t_ms - start_ms) // bucket_ms` (`//` chia nguyên), kẹp trong `[0, max_points-1]`; dict `buckets[idx] = [sum_ts, sum_c, min_c, max_c, count]` cập nhật cuốn chiếu; cuối cùng mỗi xô → một điểm (`avg`, `min`, `max`).
  5. `.execution_options(yield_per=2000)` đọc từng lô 2000 dòng thay vì nạp hết RAM.
  Kết quả: dù có 1 triệu bản ghi, trình duyệt chỉ nhận ≤ 300 điểm.
- `set_node_config` (189–205), `ping_node` (208–224), `identify_node` (227–243): đều `require_admin`. `params = {k: v for k, v in body.model_dump().items() if v is not None}` là **dict comprehension** lọc bỏ trường `None` (chỉ gửi tham số admin thực sự nhập). Mẫu chung: `ctx = Notifier()` (hộp gom tin cần phát) → `with state_lock:` (khóa tự nhả khi thoát khối `with`) → `create_command(...)` → `db.commit()` → **`ctx.flush()` sau khi commit** (chỉ phát WebSocket khi dữ liệu đã chắc chắn lưu).

## 4. `readings.py` (46 dòng)
Giống `get_node_readings` nhưng toàn mạng và `node_id` tùy chọn.

## 5. `alerts.py` (63 dòng)
- `state: Literal["open","all","closed"] = Query(default="open")` – `Literal` giới hạn giá trị hợp lệ (ngoài danh sách → 422).
- `ack_alert` (47–63): `require_admin`; khóa; `db.get`; 404 nếu thiếu; gán `acked/acked_by/acked_at`; `commit`; tạo `payload`; **`hub.publish("alert", payload)` bên ngoài khối khóa** để không giữ khóa lâu.

## 6. `events.py` (42 dòng)
Cursor pagination cho bảng `events`, thêm lọc `type`. Tham số Python tên `type_` (vì `type` là hàm dựng sẵn) nhưng `alias="type"` cho URL.

## 7. `topology.py` (112 dòng)
Lấy Gateway mới thấy gần nhất (`order_by(last_seen_at.desc()).limit(1)`); `gw_online` = lần thấy cuối trong ≤ `max(30, margin*2)` giây. `short_to_nid` là **dict comprehension** ánh xạ `short_addr → node_id`. Suy luận cha cho mỗi node theo thứ tự ưu tiên: `parent_node_id` đã lưu → từ `parent_short` (0 = Gateway, ngược lại tra `short_to_nid`) → nếu `hops == 1` hoặc là relay thì cha là Gateway (`0`). Dựng `topo_nodes` + `links` (`child`, `parent`, `rssi`, `lqi`, `hops`, `online`) cho SVG.

## 8. `thresholds.py` (149 dòng)
- `_th_dict`, `_list_payload` (hàm nội bộ – gạch dưới đầu): `rows.sort(key=lambda r: (0 if r.node_id is None else 1, r.node_id or 0))` – **`lambda`** là hàm vô danh; khóa sắp xếp là tuple nên ngưỡng chung (`node_id=None`) luôn đứng đầu. `next((r for r in rows if r.node_id is None), None)` – generator + giá trị mặc định.
- `put_thresholds`: nhận hoặc `items` hàng loạt hoặc một cặp `(high_c, low_c)`; **upsert** (có thì sửa, chưa có thì `db.add`); `db.flush()` đẩy SQL đi nhưng chưa commit. Nếu `push_to_nodes`: tạo lệnh `set_config` cho đúng node, hoặc (ngưỡng chung) cho **mọi node chưa có ngưỡng riêng** (`override_nids` là `set`, kiểm tra `nid not in override_nids`).
- `delete_node_threshold`: xóa ngưỡng riêng → node quay lại dùng ngưỡng chung.

## 9. `commands.py` (55 dòng)
`permit_join`: `cmd_node_id = body.node_id if body.target == "node" else None` (biểu thức 3 ngôi kiểu Python). `list_commands`: `status_q` alias `status`; trả 50 lệnh mới nhất.

## 10. `stats.py` (32 dòng)
Chỉ ủy quyền cho `compute_network_stats` / `compute_ping_stats` (tầng service).

## 11. `export.py` (342 dòng) – xuất dữ liệu dạng luồng
- `_export_user`: nhận JWT từ header **hoặc** `?token=` (vì thẻ `<a download>` / `window.open` không gắn được header).
- `_flag_labels`: `flags & FLAG_X` kiểm bit, nối bằng `"|".join(parts)`.
- **`_iter_readings` (65–85) là *generator*** (có `yield`): mỗi vòng mở phiên DB ngắn (`with session_scope()`), đọc 1000 dòng `id > last_id` (keyset), `yield rows`, nhớ `last_id`. Hàm "tạm dừng" tại `yield` và chạy tiếp khi bên ngoài xin lô kế tiếp ⇒ RAM chỉ chứa 1000 dòng dù xuất triệu dòng.
- `export_readings_csv`: hàm lồng `_stream()` cũng là generator trả `bytes`. `buf.write("\ufeff")` – **BOM UTF-8** (3 byte `EF BB BF`) giúp Excel nhận đúng tiếng Việt. Mỗi lô: `writer.writerow(...)` vào `StringIO` → `yield buf.getvalue().encode("utf-8")` → `buf.seek(0); buf.truncate(0)` (xóa đệm). `StreamingResponse(_stream(), media_type=..., headers={"Content-Disposition": 'attachment; filename="..."'})` – trình duyệt tải về như file đính kèm.
- `export_readings_xlsx`: `Workbook(write_only=True)` ghi từng hàng ra đĩa/đệm chứ không giữ cả bảng trong RAM; `SpooledTemporaryFile(max_size=5MB)` (đệm RAM, vượt 5 MB tràn xuống đĩa); `wb.save(tmp)`; generator `_stream_xlsx` đọc 64 KB mỗi lần và `finally: tmp.close()` luôn đóng file.
- `export_pings_csv`, `export_events_csv`: cùng mẫu keyset + BOM.

## 12. `ws.py` (63 dòng) – WebSocket
- `async def` = coroutine chạy trên *event loop* (không chặn khi chờ I/O). `await` = "tạm nhường cho việc khác trong lúc chờ".
- Lấy `token` từ query hoặc header `Authorization: Bearer`; `user_from_token(token)` trả `None` → `await websocket.close(code=WS_1008_POLICY_VIOLATION)`.
- `hub.bind_loop(asyncio.get_running_loop())`: cho hub biết event loop để các **thread đồng bộ** (SQLAlchemy/Watchdog) có thể `run_coroutine_threadsafe` đẩy tin vào.
- `q = hub.subscribe()` – mỗi client có một `asyncio.Queue`.
- Hai coroutine con: `_sender` (lấy từ hàng đợi → `send_json`), `_receiver` (nhận `"ping"` trả `pong` để giữ kết nối; bắt `WebSocketDisconnect`). `asyncio.create_task` chạy song song; `asyncio.wait(..., FIRST_COMPLETED)` chờ cái nào kết thúc trước (thường là client ngắt), rồi `task.cancel()` cái còn lại và `gather(..., return_exceptions=True)` dọn dẹp. `finally: hub.unsubscribe(q)` đảm bảo luôn hủy đăng ký → không rò rỉ hàng đợi.
