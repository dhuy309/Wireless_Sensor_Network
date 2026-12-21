# Bài 02: Kiểm Duyệt Dữ Liệu Pydantic, Mật Mã Học Bảo Mật, Dependency Injection, Serializers & Khởi Chạy FastAPI

> **Phạm vi tài liệu**: Giải thích **từng dòng code (100% không bỏ sót hàm, lớp hay biến nào)** của 5 tệp tin tạo nên "vành đai bảo vệ, kiểm duyệt hợp đồng dữ liệu và điều phối trung tâm" của Backend Server:
> 1. `server/app/schemas.py` (160 dòng — toàn bộ 15 lớp Pydantic `BaseModel`)
> 2. `server/app/security.py` (57 dòng — băm mật khẩu muối `PBKDF2-HMAC-SHA256`, chống Timing Attack với `hmac.compare_digest`, và thẻ `JWT`)
> 3. `server/app/deps.py` (58 dòng — `@dataclass`, `Depends`, `HTTPBearer`, `X-Gateway-Key`, phân quyền `admin`/`viewer`)
> 4. `server/app/serializers.py` (150 dòng — chống lỗi N+1 Query và chuyển đổi ORM Object sang JSON chuẩn hợp đồng)
> 5. `server/app/main.py` (98 dòng — vòng đời `@asynccontextmanager lifespan`, CORS, `/healthz`, gắn 12 Router & phục vụ giao diện Web SPA)

---

## Phần 1: Tầng Kiểm Duyệt Hợp Đồng JSON `server/app/schemas.py`

### 1.1. Tại sao đã có `models.py` (SQLAlchemy) rồi lại cần thêm `schemas.py` (Pydantic)?
Sinh viên mới làm quen FastAPI rất hay thắc mắc câu này. Hãy phân biệt thật rõ **2 thế giới khác nhau**:
- **`models.py` (SQLAlchemy ORM)** nói chuyện với **Cơ sở dữ liệu MySQL**: đại diện cho cấu trúc bảng lưu trữ lâu dài trên ổ đĩa (có `password_hash`, `created_at`, khóa ngoại...).
- **`schemas.py` (Pydantic `BaseModel`)** đứng ở **Cửa ngõ HTTP API** nói chuyện với thế giới bên ngoài (ESP32-C6 Gateway & Trình duyệt Web):
  1. Khi Client gửi một chuỗi văn bản JSON lên Server, FastAPI đọc chính **Type Hints** trong class Pydantic để tự động phân tích cú pháp, ép kiểu và kiểm tra miền giá trị (ví dụ `node_id` phải từ `1..65535`, `low_c` phải nhỏ hơn `high_c`).
  2. Nếu dữ liệu sai hoặc gian lận (ví dụ gửi `"report_period_s": -10` hoặc `"count": 999999`), Pydantic chặn đứng ngay từ vòng gửi xe và tự động trả về mã lỗi chuẩn **`422 Unprocessable Entity`** kèm thông báo chỉ rõ sai ở trường nào — code nghiệp vụ bên trong và MySQL không bao giờ phải chạm vào dữ liệu bẩn!

---

### 1.2. Nhóm Schema Cho Bản Tin Đồng Bộ Gateway (`schemas.py`, dòng 1–96)

#### Trích dẫn mã nguồn (`server/app/schemas.py`, dòng 1–96)

```python
"""Schema Pydantic: bản tin gateway (khoan dung) và body REST dashboard."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------------------------------------------------------------- gateway sync
class ZbIn(_Lenient):
    pan_id: Optional[int] = None
    channel: Optional[int] = None
    permit_join_s: Optional[int] = None
    nodes_known: Optional[int] = None


class ReadingIn(_Lenient):
    node_id: int = Field(ge=1, le=65535)
    ieee: Optional[str] = None
    short_addr: Optional[int] = None
    role: Optional[str] = None
    boot_id: int
    seq: int
    node_uptime_ms: Optional[int] = None
    temp_c: Optional[float] = None
    flags: int = 0
    retry: Optional[int] = None
    period_s: Optional[int] = None
    hops: Optional[int] = None
    parent_short: Optional[int] = None
    parent_node_id: Optional[int] = None
    rssi: Optional[int] = None
    lqi: Optional[int] = None
    gw_rx_ms: Optional[int] = None


class NodeIn(_Lenient):
    node_id: int = Field(ge=1, le=65535)
    ieee: Optional[str] = None
    short_addr: Optional[int] = None
    role: Optional[str] = None
    parent_short: Optional[int] = None
    parent_node_id: Optional[int] = None
    hops: Optional[int] = None
    lqi: Optional[int] = None
    rssi: Optional[int] = None
    online: Optional[bool] = None
    last_seen_ms: Optional[int] = None
    report_period_s: Optional[int] = None
    sample_period_s: Optional[int] = None
    alert_high_c: Optional[float] = None
    alert_low_c: Optional[float] = None
    fw: Optional[str] = None


class EventIn(_Lenient):
    ts_ms: Optional[int] = None
    type: str
    node_id: Optional[int] = None
    detail: Optional[str] = ""


class PingIn(_Lenient):
    ts_ms: Optional[int] = None
    node_id: int
    token: Optional[int] = None
    rtt_ms: Optional[float] = None
    aps_ack_ms: Optional[float] = None
    hops: Optional[int] = None
    ok: bool = True


class CmdAckIn(_Lenient):
    cmd_id: int
    status: str = "ok"
    detail: Optional[str] = ""


class SyncIn(_Lenient):
    """Các mảng để dạng list[Any] rồi validate từng phần tử, để 1 phần tử hỏng không làm hỏng cả lô."""

    gw_id: str = "GW"
    gw_epoch_ms: Optional[int] = None
    uptime_s: Optional[int] = None
    wifi_rssi: Optional[int] = None
    zb: Optional[ZbIn] = None
    readings: list[Any] = Field(default_factory=list)
    nodes: list[Any] = Field(default_factory=list)
    events: list[Any] = Field(default_factory=list)
    pings: list[Any] = Field(default_factory=list)
    cmd_acks: list[Any] = Field(default_factory=list)
```

#### Giải thích chi tiết từng dòng và triết lý thiết kế IoT thực chiến

- **Dòng 1–6**: Import `Any`, `Literal` (giới hạn giá trị đúng bằng một vài hằng cụ thể), `Optional` từ `typing`; và `BaseModel`, `ConfigDict`, `Field`, `model_validator` từ `pydantic` (chuẩn **Pydantic v2**).
- **Dòng 9–10 (`class _Lenient(BaseModel):`)**:
  - Tên lớp có chữ `_` đầu tiên (`_Lenient`, tiếng Anh nghĩa là *"Khoan dung"*) và viết kiểu `PascalCase` — báo hiệu đây là lớp cha cơ sở chỉ dùng nội bộ trong file `schemas.py`.
  - `model_config = ConfigDict(extra="ignore")`: Thiết lập cực kỳ quan trọng trong hệ thống nhúng IoT (**Postel's Law / Robustness Principle**: *"Nghiêm ngặt khi gửi đi, khoan dung khi nhận vào"*). Nếu tháng sau bạn nạp firmware ESP32-C6 bản mới có gửi thêm trường `"free_heap": 120000` mà chưa kịp cập nhật code Python trên Server, `extra="ignore"` giúp Pydantic lặng lẽ bỏ qua trường lạ đó và vẫn lưu dữ liệu nhiệt độ bình thường thay vì từ chối cả gói tin!
- **Dòng 14–19 (`class ZbIn(_Lenient):`)**: Hậu tố `In` trong tất cả các class (`ZbIn`, `ReadingIn`, `NodeIn`...) là quy ước đặt tên rõ ràng cho **Input Schema** (dữ liệu chiều đi vào Server). `ZbIn` mô tả đối tượng con `"zb": {...}` chứa thông số mạng Zigbee của Coordinator: `pan_id`, `channel`, `permit_join_s`, `nodes_known` (tất cả đều `Optional[int] = None`, không bắt buộc phải gửi đủ).
- **Dòng 21–38 (`class ReadingIn(_Lenient):`)**: Khuôn mẫu kiểm tra từng mẫu đo nhiệt độ trong mảng `readings[]`:
  - **Dòng 22 (`node_id: int = Field(ge=1, le=65535)`)**: Trường bắt buộc (không có giá trị mặc định `= ...`). Hàm `Field(ge=1, le=65535)` ràng buộc `ge` (*greater than or equal*: $\ge 1$) và `le` (*less than or equal*: $\le 65535$, khớp không gian địa chỉ 16-bit và loại trừ `0` là mã dành riêng cho Gateway!).
  - **Dòng 26–27 (`boot_id: int`, `seq: int`)**: Hai trường số nguyên **bắt buộc phải có** (vì không gán `= None`), nếu thiếu Pydantic sẽ báo lỗi `ValidationError` ngay để bảo vệ khóa duy nhất `(node_id, boot_id, seq)`.
  - **Dòng 23–25, 28–38**: Các trường thông tin bổ sung (`ieee`, `short_addr`, `role`, `node_uptime_ms`, `temp_c`, `flags = 0`, `retry`, `period_s`, `hops`, `parent_short`, `parent_node_id`, `rssi`, `lqi`, `gw_rx_ms`) đều cho phép tùy chọn (`Optional[...] = None`, riêng `flags` mặc định `= 0`).
- **Dòng 41–58 (`class NodeIn(_Lenient):`)**: Khuôn mẫu cho từng phần tử trong mảng ảnh chụp trạng thái thiết bị `nodes[]` mà Gateway định kỳ báo cáo lên: `node_id` bắt buộc trong đoạn `[1, 65535]`, kèm các thông số định tuyến (`ieee`, `short_addr`, `role`, `parent_short`, `parent_node_id`, `hops`, `lqi`, `rssi`), trạng thái sống (`online`, `last_seen_ms`) và cấu hình đang áp dụng trên node (`report_period_s`, `sample_period_s`, `alert_high_c`, `alert_low_c`, `fw`).
- **Dòng 60–65 (`class EventIn(_Lenient):`)**: Nhật ký sự kiện từ Gateway gửi lên: bắt buộc có `type: str`, còn `ts_ms`, `node_id` tùy chọn, `detail` mặc định chuỗi rỗng `""`.
- **Dòng 67–75 (`class PingIn(_Lenient):`)**: Kết quả một lượt đo Ping Zigbee từ Gateway: bắt buộc có `node_id: int`, cờ `ok: bool = True` mặc định thành công, kèm `ts_ms`, `token`, `rtt_ms`, `aps_ack_ms`, `hops`.
- **Dòng 77–81 (`class CmdAckIn(_Lenient):`)**: Báo cáo kết quả thực thi lệnh Downlink từ Gateway gửi trả lại Server: bắt buộc có `cmd_id: int`, `status: str = "ok"`, `detail: Optional[str] = ""`.
- **Dòng 83–96 (`class SyncIn(_Lenient):`) — Thiết kế chống mất mát dữ liệu theo lô (Partial Batch Fault Tolerance)**:
  - **Dòng 86–90**: Thông tin đầu gói `/sync`: `gw_id` (mặc định `"GW"`), đồng hồ hiện tại của Gateway `gw_epoch_ms`, thời gian chạy `uptime_s`, sóng Wi-Fi `wifi_rssi`, và khối `zb: Optional[ZbIn] = None` (Pydantic tự động validate lồng nhau — Nested Model!).
  - **Dòng 91–95 — Hai điểm kiến thức Python & Kiến trúc cực kỳ sâu sắc**:
    1. **Tại sao viết `readings: list[Any]` thay vì `readings: list[ReadingIn]`?** Đọc docstring ở dòng 84: Giả sử Gateway gom một lô **50 mẫu đo nhiệt độ** sau khi mất mạng Wi-Fi, trong đó chẳng may mẫu thứ 17 bị nhiễu UART làm hỏng `node_id = 0`. Nếu khai báo `list[ReadingIn]`, FastAPI sẽ đánh trượt **cả 50 mẫu đo** với lỗi `422`, khiến Gateway cứ gửi đi gửi lại lô đó mãi không thoát được và mất oan 49 mẫu đo tốt! Thay vào đó, `SyncIn` nhận `list[Any]`, rồi vào trong `ingest.py` mới dùng `ReadingIn.model_validate(raw)` kiểm tra **từng phần tử một**: phần tử nào hỏng thì chỉ đếm `rejected += 1` và bỏ qua phần tử đó, còn **49 phần tử tốt vẫn được lưu vào MySQL an toàn 100%**!
    2. **Tại sao dùng `Field(default_factory=list)` thay vì viết `= []`?** Trong Python, nếu dùng một danh sách khả biến `[]` làm giá trị mặc định chung, việc chia sẻ cùng một tham chiếu danh sách giữa các lần khởi tạo là cạm bẫy kinh điển (*Mutable Default Argument*). Truyền **con trỏ hàm `list`** vào `default_factory=list` bảo Pydantic: *"Mỗi khi tạo một đối tượng `SyncIn` mới mà JSON không gửi trường `readings`, hãy gọi hàm `list()` để đẻ ra một danh sách rỗng `[]` hoàn toàn mới trên Heap!"*

---

### 1.3. Nhóm Schema Cho REST API Dashboard & `@model_validator` (`schemas.py`, dòng 98–160)

Khác với Gateway cần khoan dung (`_Lenient`), các API do người dùng bấm từ giao diện Web Dashboard kế thừa thẳng `BaseModel` tiêu chuẩn và kiểm tra logic chéo rất chặt chẽ.

#### Trích dẫn mã nguồn (`server/app/schemas.py`, dòng 98–160)

```python
# ---------------------------------------------------------------- REST dashboard
class LoginIn(BaseModel):
    username: str
    password: str


class ConfigIn(BaseModel):
    """Tập con bất kỳ của set_config.params."""

    report_period_s: Optional[int] = Field(default=None, ge=5, le=3600)
    sample_period_s: Optional[int] = Field(default=None, ge=2, le=600)
    alert_high_c: Optional[float] = Field(default=None, ge=-55, le=150)
    alert_low_c: Optional[float] = Field(default=None, ge=-55, le=150)

    @model_validator(mode="after")
    def _check(self):
        if all(v is None for v in (self.report_period_s, self.sample_period_s, self.alert_high_c, self.alert_low_c)):
            raise ValueError("Cần ít nhất một tham số cấu hình")
        if self.alert_high_c is not None and self.alert_low_c is not None and self.alert_low_c >= self.alert_high_c:
            raise ValueError("alert_low_c phải nhỏ hơn alert_high_c")
        return self


class PingCmdIn(BaseModel):
    count: int = Field(default=5, ge=1, le=50)


class IdentifyIn(BaseModel):
    seconds: int = Field(default=10, ge=1, le=120)


class PermitJoinIn(BaseModel):
    seconds: int = Field(ge=0, le=600)
    target: Literal["gateway", "node"] = "gateway"
    node_id: Optional[int] = None

    @model_validator(mode="after")
    def _check(self):
        if self.target == "node" and self.node_id is None:
            raise ValueError("target=node cần node_id")
        return self


class ThresholdIn(BaseModel):
    node_id: Optional[int] = None  # null = mặc định chung
    high_c: float = Field(ge=-55, le=150)
    low_c: float = Field(ge=-55, le=150)

    @model_validator(mode="after")
    def _check(self):
        if self.low_c >= self.high_c:
            raise ValueError("low_c phải nhỏ hơn high_c")
        return self


class ThresholdsPut(BaseModel):
    """PUT /thresholds nhận 1 ngưỡng (node_id,high_c,low_c) hoặc nhiều qua `items`."""

    node_id: Optional[int] = None
    high_c: Optional[float] = None
    low_c: Optional[float] = None
    items: Optional[list[ThresholdIn]] = None
    push_to_nodes: bool = False  # bổ sung: đồng thời tạo lệnh set_config alert_high/low
```

#### Giải thích chi tiết từng dòng

- **Dòng 99–101 (`LoginIn`)**: Body JSON của `POST /api/v1/auth/login` yêu cầu đúng 2 chuỗi `username` và `password`.
- **Dòng 104–119 (`ConfigIn`)**: Body JSON của lệnh cấu hình từ xa `POST /api/v1/nodes/{node_id}/config`:
  - **Dòng 107–110**: Cho phép Admin chỉ sửa 1 hoặc vài thông số tùy ý (ví dụ chỉ đổi `report_period_s` mà giữ nguyên ngưỡng nhiệt). Miền vật lý được chặn chặt theo datasheet cảm biến nhiệt độ số (như TMP102/DS18B20 dải đo `-55°C .. +150°C`): `report_period_s` từ `5..3600` giây (5 giây đến 1 tiếng), `sample_period_s` từ `2..600` giây, `alert_high_c` và `alert_low_c` từ `-55..150` °C.
  - **Dòng 112–118 (`@model_validator(mode="after")`)**:
    - `Field(ge=..., le=...)` chỉ kiểm tra được **từng trường độc lập**. Nhưng làm sao kiểm tra mối quan hệ **giữa nhiều trường với nhau**? Ta dùng Decorator `@model_validator(mode="after")`!
    - `mode="after"` nghĩa là: sau khi Pydantic đã ép kiểu và kiểm tra `ge/le` xong xuôi cho từng trường riêng lẻ và tạo ra đối tượng `self`, nó sẽ tự động gọi hàm `_check(self)`.
    - **Dòng 114–115**: Hàm tích hợp `all(...)` kết hợp Generator Expression kiểm tra nếu **cả 4 trường đều là `None`** (gửi JSON rỗng `{}`), lập tức ném `raise ValueError("Cần ít nhất một tham số cấu hình")` $\rightarrow$ FastAPI bắt `ValueError` này và biến thành HTTP `422`!
    - **Dòng 116–117**: Nếu gửi cả hai ngưỡng mà ngưỡng thấp lại lớn hơn hoặc bằng ngưỡng cao (`alert_low_c >= alert_high_c`), ném lỗi ngay. Cuối hàm validator `mode="after"` bắt buộc phải `return self` (**dòng 118**).
- **Dòng 121–122 (`PingCmdIn`)**: Số gói ping muốn bắn xuống node (`count`, mặc định `5` gói, tối thiểu `1`, tối đa `50` để không làm nghẽn băng thông Zigbee 250 kbps).
- **Dòng 125–126 (`IdentifyIn`)**: Thời gian nháy đèn LED định vị thiết bị (`seconds`, mặc định `10` giây, giới hạn `1..120` giây).
- **Dòng 129–139 (`PermitJoinIn`)**: Body của `POST /api/v1/commands/permit-join`:
  - `seconds: int = Field(ge=0, le=600)`: Cho phép `0` giây (`seconds = 0` trong chuẩn Zigbee có nghĩa là **đóng khóa mạng ngay lập tức**!) đến tối đa `600` giây (10 phút).
  - `target: Literal["gateway", "node"] = "gateway"`: Kiểu `Literal[...]` của Python chỉ chấp nhận đúng 1 trong 2 chuỗi văn bản `"gateway"` (mở join tại Coordinator) hoặc `"node"` (mở join tại một nút Zigbee Router cụ thể). Gửi chuỗi khác như `"all"` sẽ bị loại ngay!
  - Validator `_check` (**dòng 134–138**): Nếu chọn mở tại một `"node"` cụ thể thì bắt buộc phải chỉ rõ `node_id` của nút Router đó.
- **Dòng 141–150 (`ThresholdIn`)**: Một mục cài đặt ngưỡng cảnh báo trên Server (`node_id=None` là ngưỡng mặc định toàn hệ thống, `high_c`, `low_c` trong đoạn `[-55, 150]` và bắt buộc `low_c < high_c`).
- **Dòng 153–160 (`ThresholdsPut`)**: Schema linh hoạt cho `PUT /api/v1/thresholds`: hỗ trợ cả kiểu gửi 1 ngưỡng đơn lẻ (`{"node_id": null, "high_c": 35, "low_c": 10}`) lẫn gửi hàng loạt nhiều ngưỡng cùng lúc qua mảng `items: Optional[list[ThresholdIn]]`, kèm cờ tiện ích `push_to_nodes: bool = False` (nếu bật `True`, Server vừa lưu bảng `thresholds` vừa tự động xếp lệnh `set_config` đẩy ngưỡng mới xuống thẳng phần cứng ESP32-H2!).

---

## Phần 2: Mật Mã Học Bảo Mật `server/app/security.py`

Tệp `security.py` chỉ dài 57 dòng nhưng chứa đựng **3 kỹ thuật bảo mật chuẩn công nghiệp** mà mọi lập trình viên Backend bắt buộc phải hiểu tận gốc rễ:
1. **Băm mật khẩu có muối kéo giãn khóa `PBKDF2-HMAC-SHA256` (200.000 vòng)** chống tấn công Rainbow Table & GPU Brute-force.
2. **So sánh chuỗi thời gian hằng số `hmac.compare_digest`** chống tấn công kênh kề đo thời gian (**Timing Side-Channel Attack**).
3. **Chữ ký số thẻ bài `JWT (HS256)`** xác thực không trạng thái (Stateless Authentication).

### Trích dẫn mã nguồn (`server/app/security.py`, dòng 1–57)

```python
"""Bảo mật: băm mật khẩu (PBKDF2-SHA256, chuẩn thư viện), JWT (PyJWT)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
from typing import Any, Optional

import jwt

from .config import settings

_ITER = 200_000
ALGO = "HS256"


def hash_password(password: str, iterations: int = _ITER) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations, base64.b64encode(salt).decode(), base64.b64encode(dk).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, it, salt_b64, dk_b64 = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(it))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def create_access_token(username: str, role: str) -> tuple[str, int]:
    expires_in = settings.jwt_expire_min * 60
    now = int(time.time())
    payload = {"sub": username, "role": role, "iat": now, "exp": now + expires_in}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGO), expires_in


def decode_token(token: str) -> Optional[dict[str, Any]]:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None


def check_gateway_key(key: Optional[str]) -> bool:
    if not key:
        return False
    return hmac.compare_digest(key.encode("utf-8"), settings.gateway_api_key.encode("utf-8"))
```

### Giải thích chi tiết từng dòng

#### 1. Hằng số cấu hình mật mã (dòng 15–16)
- **Dòng 15 (`_ITER = 200_000`)**: Trong Python 3.6+, bạn được phép viết dấu gạch dưới `_` xen giữa các chữ số để phân tách hàng nghìn cho dễ đọc (`200_000` hoàn toàn bằng số nguyên `200000`). Con số **200.000 vòng lặp** tuân thủ khuyến nghị của OWASP cho PBKDF2-SHA256.
- **Dòng 16 (`ALGO = "HS256"`)**: Thuật toán ký JWT là **HMAC-SHA256** (sử dụng khóa đối xứng `settings.jwt_secret`).

#### 2. Băm mật khẩu có muối `hash_password()` (dòng 19–24)
Tại sao không dùng `hashlib.sha256(password).hexdigest()`? Vì hai lý do chí mạng:
- Một là `SHA-256` quá nhanh (card đồ họa RTX hiện đại tính được **hàng chục tỷ** phép SHA-256 mỗi giây!).
- Hai là nếu không có **Muối (Salt)**, mọi mật khẩu `"admin123"` đều cho ra cùng một mã băm giống hệt nhau — hacker chỉ cần tra bảng băm tính sẵn (**Rainbow Table**) là ra mật khẩu gốc trong 0.001 giây!

Hãy xem cách `hash_password()` triệt tiêu cả hai nguy cơ:
- **Dòng 20 (`salt = os.urandom(16)`)**: Gọi bộ sinh số ngẫu nhiên mật mã học của nhân hệ điều hành (CSPRNG) lấy **16 byte (128-bit) muối ngẫu nhiên hoàn toàn mới**. Nhờ đó, dù 2 tài khoản đặt chung mật khẩu `"123456"`, muối của họ khác nhau nên chuỗi `password_hash` lưu trong MySQL khác nhau 100%!
- **Dòng 21 (`dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)`)**:
  - Chuyển chuỗi `password` sang mảng byte UTF-8, trộn với `salt`, rồi chạy hàm dẫn xuất khóa **PBKDF2-HMAC-SHA256** lặp đi lặp lại **`200.000` lần** để thu được khóa dẫn xuất `dk` (*derived key* dài 32 byte).
  - Với người dùng đăng nhập bình thường, 200.000 vòng trên CPU chỉ mất khoảng **40–60 mili-giây** (mắt thường không cảm nhận thấy); nhưng với hacker muốn thử 1 tỷ mật khẩu, thời gian bị kéo dài gấp **200.000 lần** (từ vài phút thành hàng chục năm)!
- **Dòng 22–24**: Mã hóa mảng byte nhị phân `salt` và `dk` sang chữ cái ASCII bằng `base64.b64encode(...).decode()`, rồi ghép thành một chuỗi tự mô tả ngăn cách bởi dấu `$`:
  `pbkdf2_sha256$200000$<chuỗi_salt_base64>$<chuỗi_hash_base64>`
  Cách đóng gói thông minh này lưu luôn cả tên thuật toán, số vòng lặp và muối ngay trong cột `users.password_hash` (tương tự chuẩn của Django), không cần tách thêm cột `salt` riêng trong bảng `users`!

#### 3. Kiểm tra mật khẩu & Chống Timing Attack `verify_password()` (dòng 27–37)
- **Dòng 28–33**: Khối `try` tách chuỗi `stored` lưu trong DB theo dấu `$` thành 4 biến `scheme, it, salt_b64, dk_b64` (*Tuple Unpacking*). Nếu thuật toán khác `"pbkdf2_sha256"` trả về `False`. Giải mã Base64 lấy lại mảng byte `salt` gốc và kết quả mong đợi `expected`.
- **Dòng 34**: Đem mật khẩu người dùng vừa gõ băm lại bằng `pbkdf2_hmac` với **đúng hạt muối `salt` và đúng số vòng `int(it)`** của lần tạo mật khẩu đó.
- **Dòng 35 (`return hmac.compare_digest(dk, expected)`) — Tại sao CẤM dùng `return dk == expected`?**
  - Toán tử `==` thông thường so sánh từng byte từ trái sang phải và **thoát sớm (short-circuit)** ngay tại byte đầu tiên không khớp! Nếu byte thứ 1 đã sai, `==` mất `10 ns`; nếu khớp đúng 15 byte đầu mới sai ở byte 16, `==` mất `50 ns`. Bằng cách đo thống kê thời gian phản hồi cực nhỏ đó (**Timing Attack**), kẻ tấn công có thể dò từng ký tự của khóa bí mật!
  - Hàm mật mã `hmac.compare_digest(a, b)` được viết bằng C ở tầng thấp sao cho **luôn duyệt hết toàn bộ chiều dài chuỗi với thời gian thực thi không đổi (Constant-Time Comparison)** bất kể sai ở ký tự đầu hay ký tự cuối!
- **Dòng 36–37**: Nếu chuỗi hash trong DB bị hỏng định dạng (không tách đủ 4 phần hoặc lỗi Base64), bắt mọi `Exception` và trả về `False` an toàn.

#### 4. Cấp phát và Giải mã thẻ bài JWT (`create_access_token` & `decode_token`, dòng 40–51)
Khi đăng nhập thành công, Server không lưu Session trong RAM (nếu lưu RAM thì hễ restart Server là mọi người bị văng đăng nhập). Thay vào đó, Server cấp một tấm thẻ căn cước có chữ ký số gọi là **JWT (JSON Web Token)**:
- **Dòng 40–44 (`create_access_token`)**:
  - `expires_in = settings.jwt_expire_min * 60`: Đổi thời hạn từ phút (`720`) sang giây (`43200` giây = 12 giờ).
  - `now = int(time.time())`: Lấy Unix Timestamp hiện tại (tính bằng giây).
  - `payload = {"sub": username, "role": role, "iat": now, "exp": now + expires_in}`:
    - `"sub"` (*Subject* — chuẩn RFC 7519): Định danh chủ thể sở hữu token (chính là `username`).
    - `"role"`: Quyền hạn (`"admin"` hoặc `"viewer"`).
    - `"iat"` (*Issued At*): Thời điểm cấp phát thẻ.
    - `"exp"` (*Expiration Time*): Thời điểm thẻ hết hạn.
  - `jwt.encode(payload, settings.jwt_secret, algorithm=ALGO)` tạo ra chuỗi token 3 phần ngăn cách bởi dấu chấm `Header.Payload.Signature` và trả về cặp `(token_str, expires_in)` (kiểu `tuple[str, int]`).
  > **Hiểu đúng về JWT**: Phần `Payload` chỉ được mã hóa Base64URL (ai cũng đọc được `username` và `role`), **NHƯNG không ai sửa được**! Nếu một `viewer` tự giải mã Base64 sửa `"role": "viewer"` thành `"role": "admin"` rồi gửi lên, chữ ký HMAC-SHA256 tính từ `settings.jwt_secret` sẽ lệch ngay lập tức!
- **Dòng 47–51 (`decode_token`)**:
  - `jwt.decode(token, settings.jwt_secret, algorithms=[ALGO])` thực hiện cùng lúc **2 kiểm tra nghiêm ngặt**: (1) Tính lại chữ ký HMAC-SHA256 xem thẻ có bị giả mạo không, và (2) Kiểm tra đồng hồ hiện tại đã vượt quá mốc `"exp"` chưa!
  - Lưu ý tham số `algorithms=[ALGO]` bắt buộc truyền danh sách cố định `["HS256"]` để chống lỗ hổng kinh điển *JWT Algorithm Confusion / `alg: none` attack*. Nếu chữ ký sai hoặc thẻ hết hạn, `PyJWT` ném ngoại lệ `jwt.PyJWTError`, hàm bắt lại và trả về `None`.

#### 5. Xác thực khóa Gateway `check_gateway_key()` (dòng 54–57)
- Nếu header `key` rỗng hoặc `None` $\rightarrow$ trả về `False`.
- Ngược lại dùng chính **`hmac.compare_digest`** ở dòng 57 để so sánh khóa từ ESP32-C6 gửi lên với `settings.gateway_api_key` trong thời gian hằng số, chống hoàn toàn việc hacker dò từng ký tự `X-Gateway-Key` qua mạng!

---

## Phần 3: Hệ Thống Dependency Injection & Phân Quyền `server/app/deps.py`

### 3.1. Dependency Injection (`Depends`) trong FastAPI bản chất là gì?
Giả sử bạn có 20 API trên Dashboard cần kiểm tra: *"Người gọi đã gửi header `Authorization: Bearer <token>` chưa? Token còn hạn không? Người này có phải `admin` không?"*. Nếu ở cả 20 hàm API bạn đều copy-paste đoạn code tách header, gọi `decode_token`, `if ... raise 401`, code sẽ lặp lại khủng khiếp!

FastAPI giải quyết bằng cơ chế **Dependency Injection (Tiêm phụ thuộc)** thông qua `Depends(ten_ham)`:
- Bạn truyền **tham chiếu hàm (con trỏ hàm / Callable)** như `current_user`, `require_admin`, `gateway_auth`, `get_db` vào bên trong `Depends(...)` ở danh sách tham số của endpoint.
- Trước khi bước vào thân hàm API, FastAPI tự động chạy toàn bộ cây hàm phụ thuộc đó: nếu qua trót lọt thì bơm kết quả (ví dụ đối tượng `CurrentUser` hoặc `Session`) vào biến tham số; nếu thất bại thì ngắt ngay lập tức và trả mã lỗi `401` hoặc `403` về cho Client!

### Trích dẫn mã nguồn (`server/app/deps.py`, dòng 1–58)

```python
"""Dependencies FastAPI: DB, xác thực dashboard (JWT), xác thực gateway (X-Gateway-Key)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .db import get_db  # re-export
from .security import check_gateway_key, decode_token

_bearer = HTTPBearer(auto_error=False)

__all__ = ["get_db", "CurrentUser", "current_user", "require_admin", "gateway_auth"]


@dataclass
class CurrentUser:
    username: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def user_from_token(token: Optional[str]) -> Optional[CurrentUser]:
    if not token:
        return None
    payload = decode_token(token)
    if not payload or not payload.get("sub") or payload.get("role") not in ("admin", "viewer"):
        return None
    return CurrentUser(username=payload["sub"], role=payload["role"])


def current_user(
    cred: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> CurrentUser:
    user = user_from_token(cred.credentials if cred else None)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Chưa đăng nhập hoặc token không hợp lệ",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_admin(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cần quyền admin")
    return user


def gateway_auth(x_gateway_key: Optional[str] = Header(default=None)) -> None:
    if not check_gateway_key(x_gateway_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="X-Gateway-Key không hợp lệ")
```

### Giải thích chi tiết từng dòng

- **Dòng 10 (`from .db import get_db  # re-export`)** & **Dòng 15 (`__all__ = [...]`)**:
  - Kỹ thuật **Re-export** (xuất khẩu lại): nhập `get_db` từ `db.py` vào `deps.py` và liệt kê trong danh sách công khai `__all__`. Nhờ đó, toàn bộ 12 file router trong `app/routers/` chỉ cần nhớ đúng 1 địa chỉ duy nhất `from ..deps import get_db, current_user, require_admin` để lấy mọi Dependency!
- **Dòng 13 (`_bearer = HTTPBearer(auto_error=False)`)**:
  - `HTTPBearer` là lớp bảo mật tích hợp của FastAPI chuyên bóc tách HTTP Header `Authorization: Bearer <chuỗi_jwt>` (đồng thời hiển thị nút ổ khóa **"Authorize"** trên giao diện tài liệu `/docs`!).
  - Đối tượng `_bearer` là một **Callable Object** (lớp có cài đặt phương thức đặc biệt `__call__`, nên có thể truyền thẳng vào `Depends(_bearer)` hệt như một hàm!).
  - Tại sao đặt `auto_error=False`? Vì nếu để mặc định `auto_error=True`, khi người dùng quên gửi header `Authorization`, một số phiên bản FastAPI tự động bắn lỗi tiếng Anh mà không theo thông báo tiếng Việt của dự án. Đặt `auto_error=False` bảo `_bearer` cứ trả về `cred = None`, để hàm `current_user` ở dưới chủ động trả về đúng chuẩn mã **`401 Unauthorized`** kèm thông báo tiếng Việt thân thiện!
- **Dòng 18–25 (`@dataclass class CurrentUser:`)**:
  - **Decorator `@dataclass`** (từ thư viện chuẩn `dataclasses`): Nếu viết class Python truyền thống, bạn phải gõ dài dòng `def __init__(self, username: str, role: str): self.username = username; self.role = role`. Khi gắn `@dataclass`, Python đọc Type Hints `username: str` và `role: str` rồi **tự động sinh hàm `__init__`, `__repr__` (in ra đẹp) và `__eq__` (so sánh bằng)** cho bạn!
  - **Dòng 23–25 (`@property def is_admin(self) -> bool:`)**: Decorator `@property` biến phương thức `is_admin()` thành một **thuộc tính chỉ đọc** — khi dùng chỉ cần viết tự nhiên `if not user.is_admin:` (không cần dấu ngoặc `()`).
- **Dòng 28–34 (`user_from_token`)**:
  - Hàm thuần túy (không phụ thuộc HTTP Header) nhận một chuỗi `token`, gọi `decode_token(token)`, kiểm tra chắc chắn payload có `"sub"` khác rỗng và `"role"` nằm trong `("admin", "viewer")`, rồi trả về đối tượng `CurrentUser`.
  - **Tại sao phải tách riêng hàm `user_from_token` ra khỏi `current_user`?** Vì kết nối **WebSocket (`/ws/live?token=...`)** trên trình duyệt JavaScript không gửi được header `Authorization: Bearer`, mà truyền token qua tham số URL `?token=...`! Nhờ tách `user_from_token`, cả REST API (`deps.py`) lẫn WebSocket (`routers/ws.py`) đều dùng chung một logic kiểm tra token duy nhất (nguyên lý **DRY — Don't Repeat Yourself**)!
- **Dòng 37–47 (`current_user`)**:
  - Nhận `cred` từ `Depends(_bearer)`. Nếu `cred` tồn tại thì lấy chuỗi `cred.credentials` đưa vào `user_from_token`.
  - Nếu `user is None`, ném `HTTPException` với mã **`401 Unauthorized`** (chuẩn RFC 7235 yêu cầu mã 401 đi kèm header `WWW-Authenticate: Bearer`). Mọi tài khoản hợp lệ (cả `viewer` lẫn `admin`) đều đi qua được chốt kiểm soát này.
- **Dòng 50–53 (`require_admin`) — Chuỗi Dependency lồng nhau (Chained Dependencies)**:
  - Hãy nhìn chữ ký hàm: `def require_admin(user: CurrentUser = Depends(current_user)) -> CurrentUser:`.
  - Bản thân `require_admin` lại gọi `Depends(current_user)`! Nghĩa là:
    1. Chưa đăng nhập / sai token $\rightarrow$ bị `current_user` chặn với lỗi **`401 Unauthorized`** (*"Tôi không biết bạn là ai"*).
    2. Đã đăng nhập hợp lệ với tài khoản `viewer` $\rightarrow$ qua được `current_user`, nhưng vào `require_admin` thấy `user.is_admin == False` $\rightarrow$ bị chặn với lỗi **`403 Forbidden`** (*"Tôi biết bạn là `viewer`, nhưng bạn không có quyền thực hiện thao tác quản trị này"*).
- **Dòng 56–58 (`gateway_auth`)**:
  - `x_gateway_key: Optional[str] = Header(default=None)`: Cơ chế ánh xạ thông minh của FastAPI tự động đổi dấu gạch dưới `_` trong tên biến Python `x_gateway_key` thành dấu gạch ngang `-` của chuẩn HTTP Header để đọc giá trị từ header **`X-Gateway-Key`** (không phân biệt hoa/thường)!
  - Gọi `check_gateway_key(x_gateway_key)`; nếu sai hoặc thiếu thì chặn ngay với lỗi **`401 Unauthorized`**.

---

## Phần 4: Tầng Biến Đổi Đối Tượng ORM Sang Hợp Đồng JSON `server/app/serializers.py`

### 4.1. Tại sao không trả thẳng đối tượng SQLAlchemy ORM ra JSON mà phải viết `serializers.py`?
Có 4 lý do cốt tử khiến kiến trúc chuyên nghiệp luôn tách riêng một tầng `serializers.py`:
1. ** Chuẩn hóa định dạng thời gian kép**: Trong MySQL, cột thời gian là `gw_rx_at` (kiểu `datetime`), nhưng giao diện biểu đồ JavaScript cần số mili-giây `gw_rx_ms` (`int`) để tính toán trục X cực nhanh, đồng thời bảng hiển thị lại cần chuỗi ISO `gw_rx_at` (`"...Z"`).
2. **Làm tròn số thực dấu phẩy động**: Số `FLOAT` 4-byte trong MySQL khi đọc lên Python đôi khi bị sai số nhị phân IEEE-754 kiểu `28.40000009536743`. Hàm `_r(v, 2)` cắt gọn về `28.4` đẹp đẽ.
3. **Tính toán các trường dẫn xuất (Computed Fields)**: Như tách cờ bitmask `late: bool(r.flags & FLAG_LATE)`, gộp đối tượng con `last_reading`, hoặc đính kèm danh sách cảnh báo đang mở `open_alerts` và `alert_count` cho mỗi Node.
4. **Dùng chung 100% giữa REST API và WebSocket**: Một mẫu đo `Reading` trả qua `GET /api/v1/readings` hay đẩy trực tiếp qua WebSocket `/ws/live` đều đi qua đúng một hàm `reading_dict(r)` duy nhất, đảm bảo Frontend không bao giờ gặp cảnh hai kênh trả tên trường lệch nhau!

### Trích dẫn mã nguồn (`server/app/serializers.py`, dòng 1–150)

```python
"""Chuyển model → dict JSON cho REST và WebSocket."""
from __future__ import annotations

from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .constants import FLAG_LATE
from .models import Alert, Command, Event, Node, Ping, Reading
from .timeutil import iso, to_ms


def _r(v: Optional[float], nd: int = 2) -> Optional[float]:
    return None if v is None else round(float(v), nd)


def effective_period_s(node: Node) -> int:
    return int(node.report_period_s or node.period_s or settings.default_period_s)


def offline_timeout_s(node: Node) -> int:
    return settings.offline_factor * effective_period_s(node) + settings.offline_margin_s


def open_alert_map(db: Session, node_ids: Optional[Iterable[int]] = None) -> dict[int, list[str]]:
    q = select(Alert.node_id, Alert.type).where(Alert.state == "open")
    if node_ids is not None:
        q = q.where(Alert.node_id.in_(list(node_ids)))
    out: dict[int, list[str]] = {}
    for nid, typ in db.execute(q):
        out.setdefault(nid, []).append(typ)
    return out


def reading_dict(r: Reading) -> dict[str, Any]:
    return {
        "id": r.id,
        "node_id": r.node_id,
        "boot_id": r.boot_id,
        "seq": r.seq,
        "gw_rx_ms": to_ms(r.gw_rx_at),
        "gw_rx_at": iso(r.gw_rx_at),
        "temp_c": _r(r.temp_c),
        "flags": r.flags,
        "late": bool(r.flags & FLAG_LATE),
        "retry": r.retry,
        "period_s": r.period_s,
        "hops": r.hops,
        "parent_short": r.parent_short,
        "rssi": r.rssi,
        "lqi": r.lqi,
        "node_uptime_ms": r.node_uptime_ms,
    }


def node_dict(n: Node, open_alerts: Optional[list[str]] = None) -> dict[str, Any]:
    return {
        "node_id": n.node_id,
        "ieee": n.ieee,
        "short_addr": n.short_addr,
        "role": n.role,
        "parent_short": n.parent_short,
        "parent_node_id": n.parent_node_id,
        "hops": n.hops,
        "lqi": n.lqi,
        "rssi": n.rssi,
        "online": bool(n.online),
        "last_seen_ms": to_ms(n.last_seen_at),
        "last_seen_at": iso(n.last_seen_at),
        "offline_since_ms": to_ms(n.offline_since),
        "period_s": effective_period_s(n),
        "report_period_s": n.report_period_s,
        "sample_period_s": n.sample_period_s,
        "alert_high_c": n.alert_high_c,
        "alert_low_c": n.alert_low_c,
        "fw": n.fw,
        "last_reading": None
        if n.last_reading_at is None
        else {
            "id": n.last_reading_id,
            "temp_c": _r(n.last_temp_c),
            "flags": n.last_flags,
            "gw_rx_ms": to_ms(n.last_reading_at),
        },
        "last_temp_c": _r(n.last_temp_c),
        "open_alerts": sorted(open_alerts or []),
        "alert_count": len(open_alerts or []),
    }


def alert_dict(a: Alert) -> dict[str, Any]:
    return {
        "id": a.id,
        "node_id": a.node_id,
        "type": a.type,
        "severity": a.severity,
        "state": a.state,
        "message": a.message,
        "value": _r(a.value),
        "threshold": _r(a.threshold),
        "opened_ms": to_ms(a.opened_at),
        "opened_at": iso(a.opened_at),
        "closed_ms": to_ms(a.closed_at),
        "closed_at": iso(a.closed_at),
        "acked": bool(a.acked),
        "acked_by": a.acked_by,
        "acked_ms": to_ms(a.acked_at),
    }


def event_dict(e: Event) -> dict[str, Any]:
    return {
        "id": e.id,
        "ts_ms": to_ms(e.ts),
        "ts": iso(e.ts),
        "type": e.type,
        "node_id": e.node_id,
        "detail": e.detail,
        "source": e.source,
    }


def ping_dict(p: Ping) -> dict[str, Any]:
    return {
        "id": p.id,
        "ts_ms": to_ms(p.ts),
        "node_id": p.node_id,
        "token": p.token,
        "rtt_ms": _r(p.rtt_ms, 1),
        "aps_ack_ms": _r(p.aps_ack_ms, 1),
        "hops": p.hops,
        "ok": bool(p.ok),
    }


def command_dict(c: Command) -> dict[str, Any]:
    return {
        "cmd_id": c.id,
        "type": c.type,
        "node_id": c.node_id,
        "params": c.params or {},
        "status": c.status,
        "detail": c.detail,
        "created_by": c.created_by,
        "created_ms": to_ms(c.created_at),
        "sent_ms": to_ms(c.sent_at),
        "acked_ms": to_ms(c.acked_at),
    }
```

### Giải thích chi tiết từng hàm và từng dòng

- **Dòng 15–16 (`def _r(v: Optional[float], nd: int = 2) -> Optional[float]:`)**:
  - Hàm nội bộ làm tròn số thực tới `nd` chữ số thập phân (mặc định `nd = 2` cho nhiệt độ °C, ví dụ `27.38`; khi dùng cho độ trễ `rtt_ms` ở dòng 131 thì truyền `nd = 1`, ví dụ `14.5` ms). Nếu `v is None` thì giữ nguyên `None`.
- **Dòng 19–20 (`def effective_period_s(node: Node) -> int:`)**:
  - Toán tử `or` nối chuỗi trong Python trả về **giá trị truthy (khác `None` và khác `0`) đầu tiên** từ trái sang phải: ưu tiên `node.report_period_s` (chu kỳ cấu hình chính thức) $\rightarrow$ nếu chưa có thì lấy `node.period_s` (chu kỳ kèm trong gói reading) $\rightarrow$ nếu vẫn chưa có thì rơi về mặc định `settings.default_period_s` (`30` giây).
- **Dòng 23–24 (`def offline_timeout_s(node: Node) -> int:`)**:
  - Công thức chuẩn tính ngưỡng thời gian tối đa cho phép im lặng của riêng từng node dựa trên chu kỳ của chính node đó:
    $$\text{offline\_timeout\_s}(\text{node}) = \text{offline\_factor} \times \text{effective\_period\_s}(\text{node}) + \text{offline\_margin\_s}$$
    Ví dụ Node 1 gửi mỗi `10s` $\rightarrow$ timeout là $3 \times 10 + 15 = 45\text{s}$; trong khi Node 2 tiết kiệm pin gửi mỗi `120s` $\rightarrow$ timeout tự động nới rộng thành $3 \times 120 + 15 = 375\text{s}$ để không báo nhầm Node 2 bị offline!
- **Dòng 27–34 (`def open_alert_map(...) -> dict[int, list[str]]:`) — Kỹ thuật diệt lỗi N+1 Query**:
  - **Lỗi N+1 Query là gì?** Giả sử trang Dashboard hiển thị danh sách `100` Node, mỗi Node cần kèm danh sách cảnh báo đang mở của nó. Nếu lập trình viên ngây thơ viết vòng lặp `for n in nodes:` rồi bên trong vòng lặp lại chạy `SELECT type FROM alerts WHERE node_id = n.node_id AND state = 'open'`, hệ thống sẽ bắn **1 câu lấy danh sách node + 100 câu lấy cảnh báo = 101 câu SQL** cho một lần tải trang!
  - Hàm `open_alert_map` giải quyết chỉ bằng **ĐÚNG 1 CÂU SQL DUY NHẤT**:
    - **Dòng 28–30**: `select(Alert.node_id, Alert.type).where(Alert.state == "open")` (chỉ lấy đúng 2 cột cần thiết thay vì `SELECT *`, nếu truyền `node_ids` thì lọc thêm `WHERE node_id IN (...)`).
    - **Dòng 31–33**: Duyệt kết quả trên RAM, dùng `out.setdefault(nid, []).append(typ)` để gom nhóm thành từ điển `{1: ["temp_high"], 3: ["node_offline", "sensor_err"]}`. Độ phức tạp truy vấn DB giảm từ $O(N)$ xuống $O(1)$!
- **Dòng 37–55 (`reading_dict`)**: Nhận tham chiếu đối tượng `r: Reading`, trả về `dict[str, Any]` gồm 16 trường: có cả `gw_rx_ms` lẫn `gw_rx_at`, làm tròn `temp_c`, và giải mã sẵn cờ `"late": bool(r.flags & FLAG_LATE)` bằng phép toán AND bit để Frontend hiển thị nhãn *"Gói trễ"* dễ dàng.
- **Dòng 58–90 (`node_dict`)**: Nhận `n: Node` và danh sách tùy chọn `open_alerts`:
  - Xuất đầy đủ thông tin định danh, địa chỉ Zigbee, đường truyền vô tuyến, thời gian `last_seen_ms` / `last_seen_at` / `offline_since_ms` và chu kỳ hiệu lực `effective_period_s(n)`.
  - **Dòng 79–86**: Dùng biểu thức điều kiện 3 ngôi (`None if n.last_reading_at is None else {...}`) để đóng gói object con `"last_reading"` (nếu node mới gia nhập mạng chưa gửi mẫu nhiệt độ nào thì `"last_reading": null`).
  - **Dòng 88–89**: `"open_alerts": sorted(open_alerts or [])` (sắp xếp theo bảng chữ cái để thứ tự hiển thị huy hiệu trên UI luôn ổn định không bị nhảy vị trí) và `"alert_count": len(open_alerts or [])`.
- **Dòng 93–110 (`alert_dict`)**: Biến đổi đối tượng `Alert` sang JSON (cung cấp cả `opened_ms`/`opened_at`, `closed_ms`/`closed_at`, trạng thái `acked`, `acked_by`, `acked_ms`).
- **Dòng 113–122 (`event_dict`)**: Biến đổi đối tượng `Event` sang JSON (`id`, `ts_ms`, `ts`, `type`, `node_id`, `detail`, `source`).
- **Dòng 125–135 (`ping_dict`)**: Biến đổi đối tượng `Ping` sang JSON, làm tròn `rtt_ms` và `aps_ack_ms` tới `1` chữ số thập phân (`0.1` ms).
- **Dòng 138–150 (`command_dict`)**: Biến đổi đối tượng `Command` sang JSON. Chú ý **dòng 140** đổi tên khóa chính `c.id` thành `"cmd_id"` cho đúng giao thức hợp đồng với Gateway ESP32-C6, và **dòng 143** `c.params or {}` đảm bảo nếu `params` trong DB là `NULL` thì JSON luôn trả về object rỗng `{}` an toàn.

---

## Phần 5: Điểm Khởi Chạy Trung Tâm `server/app/main.py`

Tệp `main.py` chính là "nhạc trưởng" lắp ráp toàn bộ các mảnh ghép lại thành một ứng dụng Web hoàn chỉnh: quản lý vòng đời khởi động/tắt máy (`lifespan`), cấu hình bảo mật trình duyệt (`CORS`), kiểm tra sức khỏe (`/healthz`), kết nối 12 phân hệ API (`routers`), và phục vụ luôn cả giao diện người dùng Single Page Application (`SPA`).

### Trích dẫn mã nguồn (`server/app/main.py`, dòng 1–98)

```python
"""Điểm vào ứng dụng FastAPI: khởi tạo DB, seed mặc định, chạy watchdog và phục vụ REST + WS + SPA."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import db_ok, init_db
from .routers import (
    alerts,
    auth,
    commands,
    events,
    export,
    gateway,
    nodes,
    readings,
    stats,
    thresholds,
    topology,
    ws,
)
from .services.live_hub import hub
from .services.seed import seed_defaults
from .services.watchdog import watchdog

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    hub.bind_loop(asyncio.get_running_loop())
    init_db()
    seed_defaults()
    if settings.watchdog_enabled:
        watchdog.start()
    try:
        yield
    finally:
        watchdog.stop()


app = FastAPI(
    title="WSN Zigbee Temperature Monitoring Server",
    description="Hệ thống giám sát nhiệt độ mạng cảm biến không dây Zigbee đa chặng (ESP32-H2 / ESP32-C6)",
    version="1.0.0",
    lifespan=lifespan,
)

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.get("/healthz", tags=["system"])
def healthz() -> Any:
    ok = db_ok()
    body = {"status": "ok" if ok else "error", "db": ok}
    return JSONResponse(content=body, status_code=200 if ok else 503)


app.include_router(auth.router)
app.include_router(gateway.router)
app.include_router(nodes.router)
app.include_router(readings.router)
app.include_router(alerts.router)
app.include_router(events.router)
app.include_router(topology.router)
app.include_router(thresholds.router)
app.include_router(commands.router)
app.include_router(stats.router)
app.include_router(export.router)
app.include_router(ws.router)


@app.get("/", include_in_schema=False)
def spa_index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return JSONResponse({"status": "ok", "message": "Dashboard SPA chưa được tạo"})


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="spa_root")
```

### Giải thích chi tiết từng dòng

#### 1. Đường dẫn tài nguyên tĩnh `STATIC_DIR` (dòng 34)
- `STATIC_DIR = Path(__file__).resolve().parent / "static"` trỏ tới thư mục `server/app/static/` — nơi chứa mã giao diện Web Dashboard (`index.html`, CSS, JavaScript ES Modules).

#### 2. Quản lý vòng đời ứng dụng `@asynccontextmanager async def lifespan(_app: FastAPI):` (dòng 37–47)
Trong các bản FastAPI cũ, người ta dùng `@app.on_event("startup")` và `@app.on_event("shutdown")` (nay đã deprecated). Chuẩn hiện đại nhất của FastAPI / ASGI là dùng **Async Context Manager `lifespan`** kết hợp từ khóa **`yield`**:
- **Tại sao tham số đặt tên là `_app: FastAPI` (có dấu `_` ở đầu)?** Theo giao thức của FastAPI, hàm `lifespan` bắt buộc phải nhận 1 đối số là đối tượng `FastAPI`. Tuy nhiên bên trong thân hàm ta không cần gọi biến `app` đó, nên đặt tên `_app` theo quy ước chuẩn Python để báo hiệu *"tham số có mặt cho đúng chữ ký callback nhưng cố ý không sử dụng"*!
- **Giai đoạn Khởi động (Startup — các dòng chạy TRƯỚC `yield`, dòng 39–43)** thực thi theo đúng thứ tự nhân quả:
  1. **Dòng 39 (`hub.bind_loop(asyncio.get_running_loop())`)**: Lấy tham chiếu của **Vòng lặp sự kiện bất đồng bộ chính (Main Asyncio Event Loop)** mà Uvicorn vừa bật lên, ghi nhớ vào `hub` (trung tâm WebSocket). Nhờ bước này, các hàm API đồng bộ chạy trên Worker Thread và luồng nền `watchdog` mới biết đường đẩy tin nhắn real-time sang Event Loop của WebSocket!
  2. **Dòng 40 (`init_db()`)**: Đảm bảo toàn bộ 9 bảng SQL đã tồn tại trong MySQL/SQLite trước khi bất kỳ ai truy vấn dữ liệu.
  3. **Dòng 41 (`seed_defaults()`)**: Tạo sẵn tài khoản `admin`, `viewer` và dòng ngưỡng nhiệt mặc định `thresholds` nếu DB mới tinh.
  4. **Dòng 42–43 (`if settings.watchdog_enabled: watchdog.start()`)**: Khởi chạy luồng ngầm (`daemon Thread`) quét kiểm tra các node mất kết nối định kỳ mỗi 10 giây.
- **Giai đoạn Vận hành (`yield` — dòng 45)**: Hàm `lifespan` tạm dừng tại `yield`. Lúc này Uvicorn mở cổng `8000` phục vụ hàng triệu request từ ESP32-C6 và người dùng suốt ngày đêm!
- **Giai đoạn Tắt máy an toàn (Graceful Shutdown — khối `finally:` sau `yield`, dòng 46–47)**: Khi người vận hành bấm `Ctrl+C` dừng Server, hàm `lifespan` thức dậy chạy `watchdog.stop()` để ra tín hiệu dừng luồng nền Watchdog gọn gàng, đợi giao dịch DB đang dở kết thúc rồi mới thoát tiến trình!

#### 3. Khởi tạo `app = FastAPI(...)` & `CORSMiddleware` (dòng 50–64)
- **Dòng 50–55**: Tạo thực thể trung tâm `app` kèm `title`, `description` tiếng Việt, `version="1.0.0"` (hiển thị đẹp trên trang tài liệu tự động `http://127.0.0.1:8000/docs`) và truyền con trỏ hàm `lifespan=lifespan`.
- **Dòng 57–64**: Chỉ khi biến `settings.cors_origins` khác rỗng thì mới gắn `CORSMiddleware` cho phép trình duyệt ở domain khác gọi sang kèm cookie/header xác thực (`allow_methods=["*"]`, `allow_headers=["*"]`).

#### 4. Endpoint kiểm tra sức khỏe `GET /healthz` (dòng 67–71)
- Tên `/healthz` (có hậu tố `z` theo chuẩn Kubernetes / Google Cloud tránh đụng tên tài nguyên thường) được gắn decorator `@app.get("/healthz", tags=["system"])`.
- Gọi `ok = db_ok()` bắn `SELECT 1` xuống MySQL:
  - Nếu MySQL sống khỏe (`ok == True`): trả JSON `{"status": "ok", "db": true}` với mã HTTP **`200 OK`**.
  - Nếu MySQL bị tắt hoặc đứt cáp (`ok == False`): trả JSON `{"status": "error", "db": false}` với mã HTTP **`503 Service Unavailable`** để hệ thống giám sát hạ tầng (Docker / Nginx / Load Balancer) phát hiện ngay sự cố!

#### 5. Lắp ghép 12 Module Router & Phục vụ Giao Diện Web SPA (dòng 74–98)
- **Dòng 74–85**: Gọi `app.include_router(...)` lần lượt đăng ký toàn bộ 12 phân hệ: `auth`, `gateway`, `nodes`, `readings`, `alerts`, `events`, `topology`, `thresholds`, `commands`, `stats`, `export`, và `ws`.
- **Dòng 88–93 (`@app.get("/", include_in_schema=False)`)**:
  - `include_in_schema=False` ẩn đường dẫn trang chủ HTML khỏi tài liệu JSON API `/docs`.
  - Khi người dùng gõ `http://127.0.0.1:8000/` trên trình duyệt, nếu đã có `static/index.html` thì trả file giao diện về bằng `FileResponse(index_file)`; nếu thư mục `static` chưa có file giao diện thì vẫn trả thông báo JSON thân thiện thay vì lỗi 404.
- **Dòng 96–98 (`app.mount(...)`) — Tại sao bắt buộc phải đặt ở CUỐI CÙNG của `main.py`?**
  - Trong FastAPI/Starlette, các đường dẫn được khớp **theo thứ tự từ trên xuống dưới**!
  - `app.mount("/static", ...)` phục vụ các đường dẫn bắt đầu bằng `/static/...`.
  - `app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="spa_root")` gắn bộ phục vụ file tĩnh ở gốc `/` làm lớp dự phòng cuối cùng (cho các file như `/favicon.ico`, `/css/app.css`, `/js/...`). Vì nó nằm **sau** toàn bộ 12 lệnh `app.include_router(...)` và `/healthz`, mọi request tới `/api/v1/*` hay `/ws/live` đều được các Router bắt và xử lý trước; chỉ những đường dẫn tĩnh còn lại mới rơi xuống `StaticFiles`!

> **Tổng kết Bài 02**: Chúng ta đã bóc tách từng dòng code của vành đai kiểm duyệt Pydantic (`schemas.py`), mật mã học bảo mật (`security.py`), chuỗi Dependency Injection phân quyền (`deps.py`), bộ chuyển đổi dữ liệu chuẩn hóa chống N+1 (`serializers.py`) và nhạc trưởng điều phối vòng đời ứng dụng (`main.py`). Tiếp theo ở **Bài 03**, chúng ta sẽ đi sâu vào "trái tim trí tuệ" của hệ thống — toàn bộ **8 module nghiệp vụ cốt lõi trong `server/app/services/`**!
