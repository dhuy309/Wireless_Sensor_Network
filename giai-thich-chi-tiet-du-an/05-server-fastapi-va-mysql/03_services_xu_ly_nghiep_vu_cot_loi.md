# Bài 03: Tầng Xử Lý Nghiệp Vụ Cốt Lõi (`server/app/services/` — Toàn Bộ 8 Module)

> **Phạm vi tài liệu**: Giải thích **từng dòng code (100% không bỏ sót bất kỳ hàm, lớp hay biến nào)** của toàn bộ 8 tệp tin nghiệp vụ tạo nên "bộ não xử lý trung tâm" trong thư mục `server/app/services/` (kèm `services/__init__.py` rỗng đánh dấu Python sub-package):
> 1. `live_hub.py` (91 dòng — Cầu nối đa luồng sang Asyncio WebSocket, `RLock` & `Notifier` sau commit)
> 2. `seed.py` (63 dòng — Khởi tạo tài khoản & ngưỡng mặc định có tính Idempotent)
> 3. `node_state.py` (90 dòng — Máy trạng thái `online`/`offline`, phát sự kiện & phân biệt `leaf`/`relay`)
> 4. `alert_engine.py` (152 dòng — Động cơ cảnh báo tự động & Thuật toán **Hysteresis 0.5°C** chống nhấp nháy)
> 5. `command_queue.py` (97 dòng — Hàng đợi lệnh Downlink `pending` $\rightarrow$ `sent` $\rightarrow$ `ok`/`fail`/`timeout`)
> 6. `ingest.py` (308 dòng — Luồng đồng bộ `/sync` Idempotent, khử lệch đồng hồ Gateway & phát hiện đổi tuyến đa chặng)
> 7. `watchdog.py` (71 dòng — Luồng nền `threading.Thread` + `threading.Event` phát hiện rớt mạng tự động)
> 8. `stats.py` (197 dòng — Thuật toán tính **PDR** theo khoảng trống `seq` từng `boot_id` & nội suy phân vị RTT `p50`/`p95`)

*(Lưu ý sư phạm: Chúng ta học `live_hub.py` đầu tiên vì tất cả các module nghiệp vụ còn lại đều sử dụng đối tượng `Notifier` và khóa `state_lock` được định nghĩa trong `live_hub.py`!)*

---

## Phần 1: Trung Tâm Phát Sóng Thời Gian Thực & Đồng Bộ Đa Luồng `server/app/services/live_hub.py`

### 1.1. Bài toán kiến trúc: Làm sao nối Thế giới Đa Luồng Đồng Bộ (Sync Threads) với Thế giới Bất Đồng Bộ (`asyncio` Event Loop)?
Người mới học FastAPI thường bối rối giữa hàm thường (`def`) và hàm bất đồng bộ (`async def`):
1. **Các kết nối WebSocket (`/ws/live`)** giữ hàng chục tab trình duyệt mở liên tục suốt nhiều giờ. Chúng bắt buộc chạy bằng **`async def` trên 1 luồng duy nhất là Main Asyncio Event Loop** (nhờ đó 1 luồng vẫn phục vụ hàng nghìn kết nối chờ I/O mà không tốn RAM tạo nghìn thread).
2. Ngược lại, **các thao tác SQLAlchemy (`PyMySQL` / `sqlite3`) trong `ingest.py` và luồng nền `watchdog.py`** là các tác vụ **đồng bộ (Synchronous / Blocking I/O)** chạy trên các **Worker Threads riêng biệt** (FastAPI tự động đưa các endpoint khai báo bằng `def` thường vào ThreadPool để không làm đơ Event Loop của WebSocket!).
3. **Nguy hiểm xảy ra ở chỗ giao nhau**: Đối tượng `asyncio.Queue` của Python **KHÔNG an toàn luồng (NOT thread-safe)**! Nếu luồng `watchdog` gọi thẳng `queue.put_nowait(msg)` sang hàng đợi đang nằm ở luồng Event Loop, cấu trúc dữ liệu bên trong Event Loop sẽ bị hỏng ngay!
   - **Giải pháp chuẩn của Python**: Trong `main.py` lúc khởi động, ta ghi lại tham chiếu `self._loop = asyncio.get_running_loop()`. Khi một Worker Thread muốn gửi tin sang Event Loop:
     - Nếu cần gọi một hàm đồng bộ nhẹ (như `_dispatch`), ta dùng **`loop.call_soon_threadsafe(callback, arg)`** (như ở dòng 51 của `live_hub.py`).
     - *(Mở rộng: Nếu hàm đích là một coroutine `async def`, Python cung cấp hàm anh em là `asyncio.run_coroutine_threadsafe(coro, loop)`).*
     Cả hai hàm này đều đánh thức Event Loop dậy một cách an toàn tuyệt đối qua đường ống (pipe/socket nội bộ của OS) để chính luồng Event Loop tự bỏ tin nhắn vào `asyncio.Queue`!

### Trích dẫn mã nguồn (`server/app/services/live_hub.py`, dòng 1–91)

```python
"""Hub WebSocket: phát tin realtime tới các dashboard. publish() an toàn từ thread (ingest/watchdog)."""
from __future__ import annotations

import asyncio
import threading
from typing import Any, Optional

from sqlalchemy.orm import Session

# Khoá toàn cục cho các giao dịch ghi (ingest + watchdog + API ghi) — server chạy 1 tiến trình.
state_lock = threading.RLock()


class LiveHub:
    def __init__(self) -> None:
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._clients: set[asyncio.Queue] = set()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._clients.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._clients.discard(q)

    def _dispatch(self, msg: dict[str, Any]) -> None:
        for q in list(self._clients):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(msg)
                except Exception:
                    pass

    def publish(self, type_: str, data: Any) -> None:
        loop = self._loop
        if loop is None or loop.is_closed() or not self._clients:
            return
        msg = {"type": type_, "data": data}
        try:
            loop.call_soon_threadsafe(self._dispatch, msg)
        except RuntimeError:
            pass


hub = LiveHub()


class Notifier:
    """Gom thông báo trong một giao dịch, chỉ phát sau khi commit thành công."""

    def __init__(self) -> None:
        self._items: list[tuple[str, Any]] = []
        self._touched: dict[int, Any] = {}

    def push(self, type_: str, data: Any) -> None:
        self._items.append((type_, data))

    def touch(self, node) -> None:
        self._touched[node.node_id] = node

    def finalize(self, db: Session) -> None:
        """Serialize các node đã thay đổi (sau khi alert đã ổn định)."""
        from ..serializers import node_dict, open_alert_map

        if not self._touched:
            return
        db.flush()
        amap = open_alert_map(db, self._touched.keys())
        for nid, node in self._touched.items():
            self._items.append(("node", node_dict(node, amap.get(nid, []))))
        self._touched.clear()

    def flush(self) -> None:
        items, self._items = self._items, []
        for t, d in items:
            hub.publish(t, d)

    @property
    def items(self) -> list[tuple[str, Any]]:
        return list(self._items)
```

### Giải thích chi tiết từng dòng

#### 1. Khóa khả nhập toàn cục `state_lock = threading.RLock()` (dòng 10–11)
- Hãy tưởng tượng tình huống tranh chấp (**Race Condition**) xảy ra đúng đến từng mili-giây: Luồng Watchdog đang đánh dấu Node 3 `offline` thì đúng tích tắc đó một luồng HTTP khác đang xử lý gói `/sync` đánh dấu Node 3 `online`! Nếu không có khóa đồng bộ, hai luồng có thể ghi đè trạng thái của nhau hoặc cùng mở 2 bản ghi `Alert(state='open')` trùng nhau!
- `threading.RLock()` (*Reentrant Lock* — Khóa khả nhập): Khi một luồng bước vào `with state_lock:`, các luồng ghi khác phải xếp hàng đợi vài mili-giây cho giao dịch hiện tại `commit()` xong. Chữ **R** (*Reentrant*) nghĩa là **cùng một luồng đang giữ khóa có thể bước vào `with state_lock:` lồng nhau lần nữa mà không bị tự khóa chết chính mình (Deadlock)**!

#### 2. Lớp `LiveHub` — Đài phát thanh Pub/Sub cho các kết nối WebSocket (dòng 14–56)
- **Dòng 15–17 (`__init__`)**:
  - `self._loop`: Lưu tham chiếu tới Asyncio Event Loop chính.
  - `self._clients: set[asyncio.Queue] = set()`: Tập hợp (`set` — thêm/xóa phần tử độ phức tạp $O(1)$) chứa các hộp thư hàng đợi riêng của từng trình duyệt đang mở Dashboard.
- **Dòng 19–24**: `bind_loop` gán Event Loop lúc Server khởi động; `@property client_count` trả về số người đang xem trực tuyến.
- **Dòng 26–32 (`subscribe` & `unsubscribe`)**:
  - Mỗi khi có người mở tab Web Dashboard kết nối vào `/ws/live`, `subscribe()` tạo riêng cho tab đó một hộp thư `asyncio.Queue(maxsize=500)` (chứa tối đa 500 tin nhắn chờ gửi) và bỏ vào `self._clients`.
  - Khi người dùng đóng tab trình duyệt, `unsubscribe(q)` dùng `.discard(q)` để gỡ hộp thư ra an toàn (dùng `.discard` tốt hơn `.remove` vì nếu gọi 2 lần cũng không văng lỗi `KeyError`!).
- **Dòng 34–43 (`_dispatch`) — Cơ chế chống tràn bộ nhớ (Backpressure / Drop-Oldest)**:
  - Duyệt qua bản sao `list(self._clients)` (tạo bản sao danh sách trước khi lặp để nhỡ đúng lúc đang lặp có client ngắt kết nối làm thay đổi `set` thì không bị lỗi `RuntimeError: Set changed size during iteration`!).
  - Thử đẩy tin nhắn ngay lập tức không chờ bằng `q.put_nowait(msg)`.
  - Nếu mạng Wi-Fi của một người xem bị treo khiến hàng đợi của họ đầy cứng 500 tin (`except asyncio.QueueFull:`), hệ thống **không để người đó làm nghẽn Server hay tốn tràn RAM**: dòng 40–41 rút bỏ tin cũ nhất ra (`q.get_nowait()`) rồi nhét tin mới nhất vào (`q.put_nowait(msg)`). Người xem luôn thấy trạng thái nhiệt độ mới nhất!
- **Dòng 45–53 (`publish`)**:
  - Kiểm tra tối ưu sớm (Fast-path exit) ở dòng 47: nếu chưa gắn loop, loop đã đóng, hoặc **hiện không có ai đang mở trình duyệt xem (`not self._clients`)** thì `return` ngay lập tức tốn 0 CPU!
  - Nếu có người xem, đóng gói `msg = {"type": type_, "data": data}` và gọi **`loop.call_soon_threadsafe(self._dispatch, msg)`** chuyển con trỏ hàm `self._dispatch` sang luồng Event Loop thực thi an toàn!
- **Dòng 56 (`hub = LiveHub()`)**: Thực thể Singleton duy nhất của đài phát thanh WebSocket.

#### 3. Lớp `Notifier` — Mẫu thiết kế Gom Thông Báo Theo Giao Dịch (dòng 59–91)
Tại sao các hàm nghiệp vụ không gọi thẳng `hub.publish(...)` ngay lúc vừa `db.add(reading)`?
- **Lý do 1 (An toàn giao dịch ACID)**: Giả sử gói `/sync` có 10 mẫu đo. Mẫu số 1 gọi `hub.publish` bắn lên trình duyệt rồi, nhưng đến mẫu số 9 gặp lỗi DB phải `db.rollback()`! Lúc đó trình duyệt hiển thị một mẫu đo **không hề tồn tại trong MySQL** (Dirty Read)!
- **Lý do 2 (Chống bão tin nhắn trùng lặp — Deduplication)**: Trong 1 lô `/sync`, Node 1 có thể được sửa trạng thái ở `_process_nodes`, sửa tiếp ở `_process_readings` (5 mẫu liên tiếp), rồi mở thêm cảnh báo ở `alert_engine`. Nếu mỗi lần chạm vào Node 1 lại bắn WebSocket, trình duyệt bị dội 7 bản tin `"node"` thừa thãi!

`Notifier` giải quyết tuyệt đẹp cả 2 vấn đề:
- `push(type_, data)` (**dòng 66–67**): Tạm xếp thông báo (`"reading"`, `"alert"`, `"event"`, `"ping"`, `"command"`) vào mảng đệm `self._items` trong RAM. Note: tham số đặt tên `type_` (có dấu `_` ở đuôi) là chuẩn PEP 8 để không che khuất hàm dựng sẵn `type()` của Python!
- `touch(node)` (**dòng 69–70**): Ghi nhận tham chiếu đối tượng `node` vào từ điển `self._touched[node.node_id] = node`. Dù Node 1 bị chạm 10 lần trong 1 giao dịch, khóa `1` trong `dict` chỉ xuất hiện **đúng 1 lần**!
- `finalize(db)` (**dòng 72–82**): Được gọi ngay **trước `db.commit()`** (khi mọi cảnh báo đóng/mở của lô dữ liệu đã chốt xong): gọi `db.flush()`, lấy bản đồ cảnh báo mở `open_alert_map` cho tất cả các node vừa bị sửa chỉ bằng 1 câu SQL, rồi đóng gói mỗi node thành 1 tin `("node", node_dict(...))` hoàn chỉnh!
- `flush()` (**dòng 84–87**): Chỉ được gọi **SAU KHI `db.commit()` ĐÃ THÀNH CÔNG**! Lúc này mới duyệt danh sách đẩy toàn bộ tin ra `hub.publish(t, d)`!

---

## Phần 2: Khởi Tạo Dữ Liệu Mặc Định `server/app/services/seed.py`

Khi triển khai hệ thống lần đầu lên một máy chủ MySQL mới trắng tinh, bảng `users` chưa có ai nên không ai đăng nhập được, bảng `thresholds` cũng trống. Module `seed.py` tự động gieo (seed) dữ liệu gốc một cách **Idempotent** (chạy lúc khởi động 100 lần thì 99 lần sau thấy có rồi sẽ giữ nguyên mật khẩu/ngưỡng mà Admin đã đổi, tuyệt đối không ghi đè lại!).

### Trích dẫn mã nguồn (`server/app/services/seed.py`, dòng 1–63)

```python
"""Khởi tạo dữ liệu mặc định (tài khoản admin/viewer và ngưỡng nhiệt mặc định)."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import session_scope
from ..models import Threshold, User
from ..security import hash_password
from ..timeutil import utcnow


def _seed_session(db: Session) -> dict[str, bool]:
    now = utcnow()
    created = {"admin": False, "viewer": False, "threshold": False}

    for key, username, password, role in (
        ("admin", settings.admin_username, settings.admin_password, "admin"),
        ("viewer", settings.viewer_username, settings.viewer_password, "viewer"),
    ):
        if not username:
            continue
        existing = db.execute(select(User).where(User.username == username).limit(1)).scalar_one_or_none()
        if existing is None:
            db.add(
                User(
                    username=username,
                    password_hash=hash_password(password),
                    role=role,
                    active=True,
                    created_at=now,
                )
            )
            created[key] = True

    default_th = db.execute(
        select(Threshold).where(Threshold.node_id.is_(None)).limit(1)
    ).scalar_one_or_none()
    if default_th is None:
        db.add(
            Threshold(
                node_id=None,
                high_c=settings.default_high_c,
                low_c=settings.default_low_c,
                updated_at=now,
                updated_by="system",
            )
        )
        created["threshold"] = True

    db.commit()
    return created


def seed_defaults(db: Optional[Session] = None) -> dict[str, bool]:
    """Seed tài khoản admin/viewer và ngưỡng chung nếu chưa tồn tại."""
    if db is not None:
        return _seed_session(db)
    with session_scope() as session:
        return _seed_session(session)
```

### Giải thích chi tiết từng dòng

- **Dòng 9–13**: Chú ý cú pháp hai dấu chấm `from ..config import settings`: vì `seed.py` nằm trong thư mục con `app/services/`, `..` có nghĩa là đi ngược lên 1 cấp ra thư mục cha `app/` để lấy `config`, `db`, `models`, `security`, `timeutil`.
- **Dòng 16–38 (`_seed_session` — Tạo 2 tài khoản mặc định)**:
  - **Dòng 18**: Từ điển `created` theo dõi xem lần chạy này có thực sự tạo mới mục nào không (rất hữu ích khi viết `pytest` kiểm tra!).
  - **Dòng 20–23**: Vòng lặp duyệt qua tuple 2 cấu hình tài khoản `admin` và `viewer`.
  - **Dòng 26**: `db.execute(select(User).where(User.username == username).limit(1)).scalar_one_or_none()`: Thực thi câu SQL `SELECT * FROM users WHERE username = ? LIMIT 1`. Phương thức `.scalar_one_or_none()` trả về đối tượng `User` nếu tìm thấy, hoặc `None` nếu chưa có.
  - **Dòng 27–37**: Chỉ khi `existing is None` mới băm mật khẩu `hash_password(password)` (PBKDF2 200.000 vòng) và gọi `db.add(User(...))`.
- **Dòng 39–52 (Tạo ngưỡng nhiệt độ chung toàn cục)**:
  - **Chi tiết SQLAlchemy quan trọng ở dòng 40**: Tại sao viết `Threshold.node_id.is_(None)`? Trong ngôn ngữ SQL chuẩn, phép so sánh `node_id = NULL` luôn cho kết quả `UNKNOWN` (không bao giờ khớp dòng nào!), bắt buộc phải viết `WHERE node_id IS NULL`. Trong SQLAlchemy, `.is_(None)` sinh chính xác mệnh đề `IS NULL`!
  - Nếu chưa có dòng ngưỡng mặc định, tạo bản ghi `Threshold(node_id=None, high_c=35.0, low_c=10.0, updated_by="system")`.
- **Dòng 54–55**: Gọi `db.commit()` chốt toàn bộ xuống đĩa và trả về từ điển kết quả.
- **Dòng 58–63 (`seed_defaults`)**: Thiết kế linh hoạt cho cả Production lẫn Unit Test: nếu nơi gọi truyền sẵn một phiên `db` (ví dụ trong `pytest`), dùng luôn phiên đó; nếu gọi không tham số `seed_defaults()` (như trong `main.py`), tự mở phiên an toàn bằng `with session_scope() as session:`.

---

## Phần 3: Quản Lý Chuyển Trạng Thái Sống Của Node `server/app/services/node_state.py`

Mỗi nút cảm biến trong mạng Zigbee hoạt động như một **Máy trạng thái hữu hạn (Finite State Machine)** giữa hai trạng thái `online = True` và `online = False`. Module `node_state.py` tập trung toàn bộ logic chuyển trạng thái vào một nơi duy nhất để cả `ingest.py` lẫn `watchdog.py` khi gọi đều sinh ra đúng sự kiện nhật ký và đóng/mở đúng cảnh báo.

### Trích dẫn mã nguồn (`server/app/services/node_state.py`, dòng 1–90)

```python
"""Chuyển trạng thái node online/offline + sinh sự kiện/cảnh báo tương ứng."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from ..models import Event, Node
from ..serializers import event_dict, offline_timeout_s
from . import alert_engine
from .live_hub import Notifier


def emit_event(
    db: Session,
    ctx: Notifier,
    type_: str,
    node_id: Optional[int],
    detail: str,
    ts: datetime,
    source: str = "server",
) -> Event:
    e = Event(ts=ts, type=type_[:32], node_id=node_id, detail=(detail or "")[:255], source=source)
    db.add(e)
    db.flush()
    ctx.push("event", event_dict(e))
    return e


def mark_offline(
    db: Session,
    ctx: Notifier,
    node: Node,
    now: datetime,
    detail: str = "",
    emit: bool = True,
) -> bool:
    """Đánh dấu node offline, mở alert node_offline (+ relay_lost nếu là relay). Trả True nếu có chuyển trạng thái."""
    changed = bool(node.online)
    if changed:
        node.online = False
        node.offline_since = now
        node.updated_at = now
        if emit:
            emit_event(db, ctx, "node_offline", node.node_id, detail or "mất kết nối", now)
            if node.role == "relay":
                emit_event(db, ctx, "relay_lost", node.node_id, detail or "relay mất kết nối", now)
        ctx.touch(node)
    nid = node.node_id
    alert_engine.open_alert(
        db, ctx, nid, "node_offline", f"Node {nid} offline" + (f" ({detail})" if detail else ""), now
    )
    if node.role == "relay":
        alert_engine.open_alert(
            db, ctx, nid, "relay_lost",
            f"Relay node {nid} mất kết nối — các nút con có thể mất đường về" + (f" ({detail})" if detail else ""),
            now,
        )
    return changed


def mark_online(
    db: Session,
    ctx: Notifier,
    node: Node,
    now: datetime,
    emit: bool = True,
) -> bool:
    """Node có dữ liệu trở lại: đóng alert offline/relay_lost. Trả True nếu có chuyển trạng thái."""
    changed = not node.online
    if changed:
        node.online = True
        node.offline_since = None
        node.updated_at = now
        if emit:
            emit_event(db, ctx, "node_online", node.node_id, "có dữ liệu trở lại", now)
            if node.role == "relay":
                emit_event(db, ctx, "relay_recovered", node.node_id, "relay hoạt động trở lại", now)
        ctx.touch(node)
    alert_engine.close_alert(db, ctx, node.node_id, "node_offline", now)
    if node.role == "relay":
        alert_engine.close_alert(db, ctx, node.node_id, "relay_lost", now)
    return changed


def is_stale(node: Node, now: datetime) -> bool:
    if node.last_seen_at is None:
        return False
    return (now - node.last_seen_at).total_seconds() > offline_timeout_s(node)
```

### Giải thích chi tiết từng dòng

- **Dòng 15–28 (`emit_event`)**:
  - Tạo bản ghi `Event`. Chú ý phép cắt lát chuỗi an toàn (String Slicing) `type_[:32]` và `(detail or "")[:255]`: trong MySQL 8.0 (chế độ Strict SQL Mode mặc định), nếu cố chèn chuỗi dài 300 ký tự vào cột `VARCHAR(255)`, MySQL sẽ ném lỗi `DataError: Data too long for column` làm hỏng cả giao dịch! Cắt `[:255]` bảo vệ giao dịch không bao giờ sập vì mô tả quá dài.
  - **Tại sao gọi `db.flush()` ở dòng 26 trước `event_dict(e)`?** Khi vừa `e = Event(...)` và `db.add(e)`, đối tượng `e` mới nằm trong RAM nên `e.id` vẫn đang là `None`! Lệnh `db.flush()` đẩy câu `INSERT INTO events ...` sang bộ đệm giao dịch của MySQL (chưa commit hẳn) để MySQL cấp ngay số khóa chính `AUTO_INCREMENT` gán ngược vào `e.id`. Nhờ vậy bản tin WebSocket `ctx.push("event", event_dict(e))` có đầy đủ `"id": 123` thật!
- **Dòng 31–60 (`mark_offline`) — Minh họa sống động về Tham chiếu đối tượng & Dirty Tracking**:
  - Biến `node: Node` truyền vào là **tham chiếu trỏ thẳng tới đối tượng `Node` đang được `db: Session` quản lý trên Heap**.
  - **Dòng 40 (`changed = bool(node.online)`)**: Chỉ khi trước đó node đang `online == True` thì mới là một **sự kiện chuyển trạng thái** (`changed = True`). Nếu node vốn đã `offline` từ trước rồi, khối `if changed:` không chạy lại (không ghi đè mất mốc `offline_since` ban đầu và không bắn lặp sự kiện `node_offline` vào nhật ký!).
  - **Dòng 42–44**: Sửa trực tiếp thuộc tính trên tham chiếu `node`: `node.online = False`, `node.offline_since = now`, `node.updated_at = now`. Cơ chế **Dirty Tracking** của SQLAlchemy tự ghi sổ để lát nữa sinh câu `UPDATE nodes ...`.
  - **Dòng 45–49**: Nếu cờ `emit=True`, ghi sự kiện `"node_offline"`; đặc biệt nếu nút này có vai trò là nút chuyển tiếp đa chặng (`node.role == "relay"`), ghi thêm sự kiện đặc biệt **`"relay_lost"`** và gọi `ctx.touch(node)`.
  - **Dòng 51–59**: Đảm bảo mở cảnh báo `"node_offline"` (mức `warning`), và nếu là `"relay"` thì mở thêm cảnh báo **`"relay_lost"`** (mức khẩn cấp nhất `critical`, thông báo rõ nguy cơ các nút lá đi nhờ qua Relay này bị đứt đường về!).
- **Dòng 63–84 (`mark_online`)**:
  - Ngược lại hoàn toàn với `mark_offline`: nếu node vừa từ `offline` sống dậy (`changed = not node.online`), đặt `node.online = True`, xóa `node.offline_since = None`, phát sự kiện `"node_online"` (và `"relay_recovered"` nếu là Relay), rồi gọi `alert_engine.close_alert` tự động đóng sạch các cảnh báo `"node_offline"` và `"relay_lost"` đang mở!
- **Dòng 87–90 (`is_stale`)**:
  - Kiểm tra một node đã "quá hạn im lặng" chưa. Nếu `node.last_seen_at is None` (node mới được tạo khung chưa từng báo online) thì trả về `False`. Ngược lại tính số giây đã trôi qua `(now - node.last_seen_at).total_seconds()` và so sánh với ngưỡng động `offline_timeout_s(node)` ($3 \times \text{period\_s} + 15\text{s}$).

---

## Phần 4: Động Cơ Cảnh Báo & Thuật Toán Hysteresis `server/app/services/alert_engine.py`

### 4.1. Tại sao trong kỹ thuật đo lường điều khiển bắt buộc phải có Hysteresis (Độ trễ chống dao động)?
Hãy tưởng tượng ngưỡng cảnh báo quá nhiệt đặt ở **`35.0°C`**. Vào buổi trưa, nhiệt độ phòng xoay quanh đúng `35.0°C`, nhiễu nhiệt điện tử của cảm biến làm số đo dao động nhẹ mỗi 10 giây:
`35.01°C` $\rightarrow$ `34.99°C` $\rightarrow$ `35.02°C` $\rightarrow$ `34.98°C` $\rightarrow$ `35.00°C`...
- **Nếu KHÔNG có Hysteresis** (`>= 35.0` thì mở, `< 35.0` thì đóng ngay): Cứ 10 giây hệ thống lại mở 1 cảnh báo mới rồi 10 giây sau lại đóng, sinh ra **hàng trăm cảnh báo rác nhấp nháy liên tục (Alert Flapping)** làm tê liệt trực ca vận hành!
- **Khi CÓ Hysteresis `hys = 0.5°C`** (nguyên lý mạch so sánh **Schmitt Trigger**):
  ```text
  Nhiệt độ (°C):   34.0        34.5 (high - hys)        35.0 (high)        36.0
  ─────────────────┼────────────┼────────────────────────┼──────────────────┼────►
     Vùng AN TOÀN  │            │   VÙNG ĐỆM HYSTERESIS  │   VÙNG VI PHẠM   │
  (Đóng cảnh báo   │◄───────────┤  (Giữ nguyên trạng     ├─────────────────►│ (Mở cảnh báo
   khi < 34.5°C)   │            │   thái hiện tại!)      │                     khi >= 35.0°C)
  ```
  1. Lúc đang bình thường, nhiệt độ phải chạm hoặc vượt **`>= 35.0°C`** mới **MỞ** cảnh báo `temp_high`.
  2. Một khi đã mở, dù nhiệt độ tụt nhẹ xuống `34.9°C` hay `34.6°C` (nằm trong vùng đệm `[34.5, 35.0)`), cảnh báo **VẪN GIỮ NGUYÊN ĐANG MỞ**!
  3. Nhiệt độ phải thực sự mát hẳn xuống **`< 34.5°C`** (`high - 0.5`) thì hệ thống mới **TỰ ĐỘNG ĐÓNG** cảnh báo!
  4. Hoàn toàn đối xứng cho ngưỡng lạnh `low = 10.0°C`: mở khi **`<= 10.0°C`**, và chỉ đóng khi ấm hẳn lên **`> 10.5°C`** (`low + 0.5`)!

### Trích dẫn mã nguồn (`server/app/services/alert_engine.py`, dòng 1–152)

```python
"""Động cơ cảnh báo: ngưỡng nhiệt có hysteresis, mất node/relay, cờ phần cứng.

Quy tắc: tối đa 1 alert `open` cho mỗi (node, loại); tự `closed` khi trở lại bình thường.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..constants import FLAG_HW_ALERT, FLAG_SENSOR_ERR
from ..models import Alert, Node, Threshold
from ..serializers import alert_dict
from .live_hub import Notifier

SEVERITY = {
    "temp_high": "high",
    "temp_low": "warning",
    "node_offline": "warning",
    "relay_lost": "critical",
    "hw_alert": "warning",
    "sensor_err": "warning",
}


def get_open(db: Session, node_id: int, type_: str) -> Optional[Alert]:
    return db.execute(
        select(Alert)
        .where(Alert.node_id == node_id, Alert.type == type_, Alert.state == "open")
        .order_by(Alert.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def effective_thresholds(db: Session, node_id: int) -> tuple[float, float]:
    """Ngưỡng riêng của node → fallback ngưỡng chung (NULL) → mặc định cấu hình."""
    rows = db.execute(
        select(Threshold).where((Threshold.node_id == node_id) | (Threshold.node_id.is_(None)))
    ).scalars().all()
    own = next((t for t in rows if t.node_id == node_id), None)
    common = next((t for t in rows if t.node_id is None), None)
    t = own or common
    if t is not None:
        return float(t.high_c), float(t.low_c)
    return settings.default_high_c, settings.default_low_c


def open_alert(
    db: Session,
    ctx: Notifier,
    node_id: int,
    type_: str,
    message: str,
    now: datetime,
    value: Optional[float] = None,
    threshold: Optional[float] = None,
    severity: Optional[str] = None,
) -> tuple[Alert, bool]:
    """Mở alert nếu chưa có. Trả (alert, mới_mở?)."""
    a = get_open(db, node_id, type_)
    if a is not None:
        return a, False
    a = Alert(
        node_id=node_id,
        type=type_,
        severity=severity or SEVERITY.get(type_, "warning"),
        state="open",
        message=message[:255],
        value=value,
        threshold=threshold,
        opened_at=now,
    )
    db.add(a)
    db.flush()
    ctx.push("alert", alert_dict(a))
    return a, True


def close_alert(db: Session, ctx: Notifier, node_id: int, type_: str, now: datetime) -> bool:
    a = get_open(db, node_id, type_)
    if a is None:
        return False
    a.state = "closed"
    a.closed_at = now
    db.flush()
    ctx.push("alert", alert_dict(a))
    return True


def evaluate_reading(
    db: Session,
    ctx: Notifier,
    node: Node,
    temp_c: Optional[float],
    flags: int,
    now: datetime,
) -> None:
    """Đánh giá 1 reading mới nhất của node."""
    nid = node.node_id
    hys = settings.hysteresis_c
    sensor_err = bool(flags & FLAG_SENSOR_ERR)

    # --- cờ phần cứng
    if flags & FLAG_HW_ALERT:
        open_alert(db, ctx, nid, "hw_alert", f"Node {nid}: cờ HW alert (comparator MCP9808)", now, value=temp_c)
    else:
        close_alert(db, ctx, nid, "hw_alert", now)
    if sensor_err:
        open_alert(db, ctx, nid, "sensor_err", f"Node {nid}: lỗi cảm biến nhiệt độ", now)
    else:
        close_alert(db, ctx, nid, "sensor_err", now)

    if temp_c is None or sensor_err:
        return
    high, low = effective_thresholds(db, nid)

    # --- quá nhiệt (hysteresis)
    a = get_open(db, nid, "temp_high")
    if temp_c >= high:
        if a is None:
            open_alert(
                db, ctx, nid, "temp_high",
                f"Node {nid}: {temp_c:.2f}°C vượt ngưỡng cao {high:.1f}°C", now,
                value=temp_c, threshold=high,
            )
        elif a.value is None or temp_c > a.value:
            a.value = temp_c
            a.threshold = high
            db.flush()
            ctx.push("alert", alert_dict(a))
    elif a is not None and temp_c < high - hys:
        close_alert(db, ctx, nid, "temp_high", now)

    # --- quá lạnh (hysteresis)
    a = get_open(db, nid, "temp_low")
    if temp_c <= low:
        if a is None:
            open_alert(
                db, ctx, nid, "temp_low",
                f"Node {nid}: {temp_c:.2f}°C dưới ngưỡng thấp {low:.1f}°C", now,
                value=temp_c, threshold=low,
            )
        elif a.value is None or temp_c < a.value:
            a.value = temp_c
            a.threshold = low
            db.flush()
            ctx.push("alert", alert_dict(a))
    elif a is not None and temp_c > low + hys:
        close_alert(db, ctx, nid, "temp_low", now)
```

### Giải thích chi tiết từng dòng

- **Dòng 19–26 (`SEVERITY`)**: Từ điển hằng số quy định mức độ nghiêm trọng mặc định cho từng loại cảnh báo: mất nút chuyển tiếp `relay_lost` là `"critical"` (nghiêm trọng nhất), quá nhiệt `temp_high` là `"high"`, các loại còn lại (`temp_low`, `node_offline`, `hw_alert`, `sensor_err`) là `"warning"`.
- **Dòng 29–35 (`get_open`)**: Tìm cảnh báo đang mở (`state == "open"`) của cặp `(node_id, type_)`. Câu truy vấn này đánh trúng ngay chỉ mục ghép `ix_alerts_node_type_state (node_id, type, state)` mà ta đã thiết kế ở Bài 01!
- **Dòng 38–48 (`effective_thresholds`)**:
  - Chỉ tốn **1 câu SQL duy nhất** với toán tử OR `|` của SQLAlchemy: `WHERE node_id = :nid OR node_id IS NULL` (tối đa trả về 2 dòng).
  - Dùng hàm `next(generator, None)` của Python lọc dòng riêng `own` (`t.node_id == node_id`) và dòng chung `common` (`t.node_id is None`).
  - Biểu thức `t = own or common` thực thi đúng thứ tự ưu tiên 3 tầng: **Ngưỡng riêng của Node $\rightarrow$ Ngưỡng mặc định trong DB (`NULL`) $\rightarrow$ Biến môi trường `.env` (`settings.default_high_c`, `settings.default_low_c`)**.
- **Dòng 51–79 (`open_alert`)**:
  - Đảm bảo bất biến quan trọng nhất của hệ thống: **Tại mọi thời điểm, mỗi `(node_id, type_)` chỉ có tối đa 1 cảnh báo `"open"`**.
  - Dòng 63–65 kiểm tra `get_open(...)`: nếu đã mở rồi thì trả về `(a, False)` ngay (Idempotent!). Nếu chưa có mới tạo bản ghi `Alert(state="open", ...)`, `db.flush()` lấy `id`, đẩy tin `"alert"` vào `ctx.push(...)` và trả về `(a, True)`.
- **Dòng 82–90 (`close_alert`)**: Nếu đang có cảnh báo `"open"`, chuyển `a.state = "closed"`, đóng dấu `a.closed_at = now`, `db.flush()`, và bắn bản tin cập nhật `"alert"` lên WebSocket để giao diện Dashboard tự động tắt chuông/đổi màu cảnh báo sang đã đóng theo thời gian thực!
- **Dòng 93–152 (`evaluate_reading`)**:
  - **Bước 1 — Đánh giá 2 cờ phần cứng cảm biến (dòng 107–114)**:
    - Nếu bit `FLAG_HW_ALERT` bật (chân ngắt phần cứng Alert của IC cảm biến nhiệt độ chính xác cao MCP9808 kích hoạt), mở cảnh báo `"hw_alert"`; nếu bit tắt thì đóng `"hw_alert"`.
    - Nếu bit `FLAG_SENSOR_ERR` bật (đứt dây SDA/SCL I2C), mở cảnh báo `"sensor_err"`; nếu đã nối lại dây đọc bình thường thì tự đóng `"sensor_err"`.
  - **Bước 2 — Chốt chặn an toàn dữ liệu lỗi (dòng 116–117)**:
    - `if temp_c is None or sensor_err: return`: Cực kỳ quan trọng! Khi cảm biến bị lỗi I2C, một số firmware có thể gửi giá trị rác `0.0°C` hoặc `None`. Nếu không dừng sớm tại đây, giá trị lỗi `0.0°C` sẽ kích hoạt nhầm cảnh báo `"temp_low"` giả!
  - **Bước 3 — Đánh giá Quá nhiệt `temp_high` có Hysteresis & Theo dõi đỉnh cực đại (dòng 120–135)**:
    - Nếu `temp_c >= high`:
      - Chưa có cảnh báo mở (`a is None`) $\rightarrow$ gọi `open_alert(...)` mở mới.
      - Đã có cảnh báo mở rồi **và nhiệt độ mới còn nóng hơn đỉnh cũ (`temp_c > a.value`)** (**dòng 129–133**) $\rightarrow$ cập nhật `a.value = temp_c` (**Peak Value Tracking** — ghi nhận mức nhiệt đỉnh điểm nguy hiểm nhất mà đợt sự cố đó từng chạm tới!) và đẩy WebSocket cập nhật con số đỉnh mới lên màn hình!
    - Ngược lại, nếu đang có cảnh báo mở và `temp_c < high - hys` (**dòng 134–135**) $\rightarrow$ đã thoát qua vùng trễ Hysteresis an toàn, gọi `close_alert(...)`.
  - **Bước 4 — Đánh giá Quá lạnh `temp_low` có Hysteresis & Theo dõi đáy cực tiểu (dòng 137–152)**:
    - Đối xứng hoàn toàn: `temp_c <= low` thì mở (hoặc cập nhật mức lạnh kỷ lục nếu `temp_c < a.value`), và chỉ đóng khi `temp_c > low + hys`.
