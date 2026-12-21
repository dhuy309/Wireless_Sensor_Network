# Bài 01: Cấu Hình Hệ Thống, Kết Nối SQLAlchemy, Mô Hình Dữ Liệu ORM & Lược Đồ MySQL 8.0

> **Phạm vi tài liệu**: Giải thích **từng dòng code (100% không bỏ sót dòng nào)** của 9 tệp tin nền tảng tạo nên tầng cấu hình và tầng cơ sở dữ liệu cho Backend WSN Zigbee Temperature Server:
> 1. `server/.env.example` (42 dòng)
> 2. `server/requirements.txt` (12 dòng)
> 3. `server/run.ps1` (35 dòng)
> 4. `server/app/__init__.py` & `server/app/constants.py` (16 dòng)
> 5. `server/app/timeutil.py` (34 dòng)
> 6. `server/app/config.py` (68 dòng)
> 7. `server/app/db.py` (77 dòng)
> 8. `server/app/models.py` (216 dòng — toàn bộ 9 bảng ORM)
> 9. `server/sql/schema.sql` (165 dòng — đối chiếu 1:1 với MySQL 8.0 DDL)

---

## Phần 0: Kiến Thức Nền Tảng Cho Người Mới Bắt Đầu (Python & SQL)

Trước khi đọc vào từng dòng lệnh thực tế, nếu bạn mới học lập trình Python hoặc mới chuyển từ C/C++ (vi điều khiển ESP32) sang làm Backend Web & Cơ sở dữ liệu, hãy nắm vững **5 quy luật cốt lõi** xuất hiện xuyên suốt toàn bộ mã nguồn dự án này:

### 1. Quy ước đặt tên trong Python (PEP 8 Naming Conventions)
Trong Python, cách viết hoa/viết thường và dấu gạch dưới mang ý nghĩa ngữ nghĩa rất rõ ràng để lập trình viên nhìn vào tên là biết ngay vai trò của thành phần đó:

| Kiểu đặt tên | Quy tắc viết | Dùng cho thành phần nào? | Ví dụ thực tế trong dự án |
| :--- | :--- | :--- | :--- |
| **`snake_case`** | Chữ thường toàn bộ, nối các từ bằng dấu gạch dưới `_` | Biến thường, tham số hàm, tên hàm, tên thuộc tính đối tượng, tên file `.py`, tên bảng và tên cột SQL | `database_url`, `get_db()`, `last_seen_at`, `timeutil.py` |
| **`PascalCase`** | Viết hoa chữ cái đầu của **mọi từ**, không có dấu `_` | Tên Lớp (`class`) — đại diện cho một kiểu đối tượng hoặc một bảng ORM | `Settings`, `Base`, `Gateway`, `Node`, `Reading`, `Alert` |
| **`UPPER_SNAKE_CASE`** | Chữ IN HOA toàn bộ, nối bằng dấu `_` | Hằng số toàn cục (giá trị thiết lập một lần khi nạp chương trình, không bao giờ sửa đổi lúc chạy) | `FLAG_TEMP_HIGH`, `ALERT_TYPES`, `EPOCH`, `BASE_DIR`, `DT3` |
| **`_single_leading_underscore`** | Bắt đầu bằng **1 dấu gạch dưới** `_` | Thành phần **nội bộ (private/internal)** của module hoặc class. Báo hiệu cho file khác: *"Đừng import hay gọi trực tiếp tôi từ bên ngoài!"* | `_MS`, `_str()`, `_int()`, `_MYSQL_OPTS`, `_sqlite_pragmas()` |
| **`__dunder__`** *(Double Underscore)* | Bắt đầu và kết thúc bằng **2 dấu gạch dưới** `__` | Thuộc tính hoặc phương thức đặc biệt (Magic Methods) do chính ngôn ngữ Python hoặc thư viện SQLAlchemy định nghĩa sẵn | `__init__`, `__file__`, `__tablename__`, `__table_args__` |

### 2. Chú thích kiểu dữ liệu (Type Hints) trong Python hiện đại
Python là ngôn ngữ **kiểu động (dynamically typed)** — tức là khi chạy, biến `x = 10` tự hiểu là số nguyên mà không cần khai báo `int x = 10` như C. Tuy nhiên, trong các hệ thống Backend chuyên nghiệp (FastAPI + SQLAlchemy 2.0 + Pydantic), ta luôn viết **Type Hints** (ví dụ `def to_ms(dt: Optional[datetime]) -> Optional[int]:`). Type Hints mang lại **3 sức mạnh lớn**:
1. **Giúp con người & trình soạn thảo (VS Code / PyCharm) bắt lỗi sớm**: IDE sẽ tự động gợi ý hàm (autocomplete) và báo đỏ ngay nếu bạn truyền chuỗi `"abc"` vào chỗ cần `int`.
2. **Cú pháp `Optional[T]` và `A | B`**:
   - `Optional[int]` (hoặc viết theo chuẩn Python 3.10+ là `int | None`) có nghĩa là: *"Giá trị này hoặc là một số nguyên `int`, hoặc là `None` (rỗng / `NULL` trong SQL)"*.
   - `int | float` có nghĩa là: *"Chấp nhận cả số nguyên `int` lẫn số thực `float`"*.
3. **Thư viện đọc Type Hints lúc chạy để sinh logic tự động**:
   - **SQLAlchemy 2.0** dùng `Mapped[int]` vs `Mapped[Optional[int]]`: Khi thấy `Optional[...]`, SQLAlchemy tự động hiểu cột SQL này **cho phép `NULL`** (`nullable=True`); ngược lại `Mapped[int]` không có `Optional` sẽ tự động sinh `NOT NULL`!
   - **FastAPI & Pydantic** (ở Bài 02) đọc chính Type Hints này để tự động kiểm tra (validate) dữ liệu JSON từ client gửi lên và tự sinh tài liệu Swagger UI (`/docs`).

### 3. Biến đối tượng trong Python thực chất là Tham Chiếu (Object Reference)
Trong C, nếu bạn viết `Node n;` rồi truyền `func(n)`, máy tính sẽ sao chép toàn bộ struct `n` sang vùng nhớ mới (truyền tham trị), sửa bên trong hàm không làm đổi biến gốc trừ khi dùng con trỏ `Node *n`.
**Trong Python thì khác**: Mọi đối tượng (`Settings`, `Session`, `Node`, `Reading`, `dict`, `list`...) đều nằm trên vùng nhớ **Heap**, còn tên biến (`db`, `node`) thực chất là một **tham chiếu (reference — giống như con trỏ đã được bọc an toàn)** trỏ tới đối tượng đó trên Heap!
- Khi ta lấy một bản ghi `node` từ `db: Session` rồi truyền `node` vào một hàm khác để gán `node.last_temp_c = 28.5`, đối tượng `Node` gốc trên Heap bị thay đổi trực tiếp.
- Phiên làm việc `Session` của SQLAlchemy giữ một sổ theo dõi gọi là **Identity Map & Unit of Work (Dirty Tracking)**: nó tự nhận ra thuộc tính `last_temp_c` của đối tượng `node` vừa bị sửa ("bẩn" - dirty), và khi ta gọi `db.commit()`, SQLAlchemy tự động sinh câu lệnh SQL `UPDATE nodes SET last_temp_c = 28.5 ... WHERE node_id = ...` mà ta không cần viết câu SQL `UPDATE` thủ công!

### 4. Hàm là công dân hạng nhất (Callable / Con trỏ hàm) & Decorator `@...`
Trong Python, **hàm cũng là một đối tượng**. Tên hàm (không có cặp ngoặc tròn `()` ở cuối) chính là tham chiếu trỏ tới hàm đó — tương đương với **con trỏ hàm (function pointer)** trong ngôn ngữ C!
- Bạn có thể truyền một hàm `fn` làm đối số cho một hàm khác.
- Cú pháp **Decorator** (ký hiệu `@ten_decorator` đặt ngay phía trên `def ten_ham():`) chẳng qua là cách viết tắt thanh lịch của việc truyền hàm vào một hàm bậc cao khác (Higher-Order Function) để "bọc" thêm tính năng mới cho hàm gốc mà không cần sửa ruột hàm gốc!

### 5. Từ khóa `yield` và Generator (Hàm có khả năng "tạm dừng rồi chạy tiếp")
- Một hàm bình thường dùng `return x`: trả kết quả xong là **kết thúc vĩnh viễn**, xóa toàn bộ biến cục bộ khỏi Stack.
- Một hàm có chứa từ khóa `yield x` trở thành **Generator Function**: Khi chạy tới dòng `yield db`, hàm **tạm dừng (pause)** ngay tại đó, trao đối tượng `db` ra bên ngoài cho nơi gọi sử dụng. Toàn bộ trạng thái bên trong hàm vẫn được giữ nguyên! Khi bên ngoài dùng xong (hoặc gặp lỗi), hàm mới **thức dậy chạy tiếp** các dòng phía sau `yield` (điển hình là khối `finally: db.close()`). Đây là cơ chế thần kỳ giúp quản lý đóng/mở kết nối Database không bao giờ bị rò rỉ!

---

## Phần 1: Tệp Cấu Hình Mẫu `server/.env.example`

Tệp `.env` chứa các **biến môi trường (Environment Variables)** — nguyên tắc vàng trong phát triển phần mềm (12-Factor App) là **tách biệt cấu hình nhạy cảm (mật khẩu DB, khóa bí mật JWT, API Key) ra khỏi mã nguồn Python**. File `.env` thật không bao giờ đẩy lên Git; thay vào đó ta cung cấp `.env.example` làm khuôn mẫu.

### Trích dẫn mã nguồn (`server/.env.example`, dòng 1–42)

```dotenv
# ==============================================================================
# Cấu hình WSN Zigbee Temperature Server (FastAPI + MySQL 8.0)
# Sao chép file này thành `.env` và chỉnh sửa thông tin kết nối phù hợp.
# ==============================================================================

# 1. Kết nối Cơ sở dữ liệu (Mặc định: MySQL 8.0)
DATABASE_URL=mysql+pymysql://wsn_user:wsn_pass@127.0.0.1:3306/wsn_zigbee?charset=utf8mb4

# Chế độ Fallback SQLite (Bỏ dấu # dòng dưới để chạy thử nhanh không cần MySQL):
# DATABASE_URL=sqlite:///./wsn_dev.db

# 2. Khóa xác thực Gateway ESP32-C6 (Header: X-Gateway-Key)
GATEWAY_API_KEY=wsn-zigbee-gw-secret-key-2026

# 3. Cấu hình JWT Dashboard
JWT_SECRET=wsn-zigbee-jwt-super-secret-key-please-use-32-chars-min
JWT_EXPIRE_MIN=720

# 4. Tài khoản mặc định được seed khi khởi động lần đầu
ADMIN_USER=admin
ADMIN_PASSWORD=admin123
VIEWER_USER=viewer
VIEWER_PASSWORD=viewer123

# 5. Ngưỡng nhiệt độ mặc định (°C) & Hysteresis chống dao động
DEFAULT_HIGH_C=35.0
DEFAULT_LOW_C=10.0
HYSTERESIS_C=0.5

# 6. Watchdog phát hiện mất Node / Relay (timeout = OFFLINE_FACTOR * period_s + OFFLINE_MARGIN_S)
DEFAULT_PERIOD_S=30
OFFLINE_FACTOR=3
OFFLINE_MARGIN_S=15
WATCHDOG_ENABLED=true
WATCHDOG_INTERVAL_S=10.0

# 7. Thời gian hết hạn lệnh Downlink (giây)
CMD_TIMEOUT_S=60
CMD_PENDING_TIMEOUT_S=600

# 8. CORS (phân tách bằng dấu phẩy, để trống nếu chạy SPA chung origin)
CORS_ORIGINS=
```

### Giải thích chi tiết từng dòng

- **Dòng 1–4**: Các dòng bắt đầu bằng dấu `#` là dòng chú thích (comment), thư viện `python-dotenv` sẽ bỏ qua không đọc. Hướng dẫn người vận hành copy `.env.example` thành `.env`.
- **Dòng 6–7 (`DATABASE_URL`)**: Chuỗi định danh kết nối CSDL (Connection String / DSN) theo chuẩn SQLAlchemy có cấu trúc:
  `dialect+driver://username:password@host:port/database_name?options`
  - `mysql`: Hệ quản trị CSDL là MySQL.
  - `+pymysql`: Chỉ định thư viện Python chịu trách nhiệm giao tiếp TCP với MySQL là `PyMySQL` (thuần Python, dễ cài trên Windows/Linux mà không cần biên dịch C).
  - `wsn_user:wsn_pass`: Tên tài khoản và mật khẩu MySQL.
  - `@127.0.0.1:3306`: Địa chỉ IP máy chủ MySQL (`127.0.0.1` là localhost — chính máy hiện tại; dùng IP thay vì chữ `localhost` giúp tránh lỗi phân giải IPv6 `::1` hoặc Unix Socket chậm) và cổng mặc định `3306` của MySQL.
  - `/wsn_zigbee`: Tên Database sẽ làm việc.
  - `?charset=utf8mb4`: Ép bộ mã hóa ký tự truyền qua đường truyền là **UTF-8 đầy đủ 4 byte (`utf8mb4`)** để lưu trọn vẹn tiếng Việt có dấu và mọi ký tự Unicode (bộ `utf8` cũ của MySQL chỉ dài 3 byte, dễ lỗi với ký tự đặc biệt).
- **Dòng 9–10**: Cấu hình dự phòng (Fallback) đang được khóa bằng `#`. Nếu bỏ `#`, `sqlite:///./wsn_dev.db` sẽ bảo SQLAlchemy lưu toàn bộ dữ liệu vào 1 file duy nhất `wsn_dev.db` ngay trong thư mục `server/` (3 dấu gạch chéo `///` nghĩa là đường dẫn tương đối trên máy cục bộ). Rất tiện khi sinh viên muốn chạy demo nhanh trên laptop chưa cài MySQL!
- **Dòng 12–13 (`GATEWAY_API_KEY`)**: Mật khẩu chia sẻ trước (Pre-shared Secret Key) giữa bo mạch Gateway ESP32-C6 và Backend Server. Mỗi lần ESP32-C6 gửi gói tin HTTP POST `/api/v1/gw/sync`, nó phải đính kèm header `X-Gateway-Key` khớp đúng chuỗi này thì Server mới nhận dữ liệu.
- **Dòng 15–17 (`JWT_SECRET`, `JWT_EXPIRE_MIN`)**:
  - `JWT_SECRET`: Khóa bí mật dùng thuật toán HMAC-SHA256 để ký chữ ký số lên thẻ đăng nhập JWT (JSON Web Token) cấp cho người dùng trên Web Dashboard. Chuỗi này phải đủ dài (>= 32 ký tự) để kẻ tấn công không thể dò mật khẩu (brute-force).
  - `JWT_EXPIRE_MIN=720`: Thời hạn sống của phiên đăng nhập tính bằng phút (`720 phút = 12 giờ`). Quá 12 giờ người dùng phải đăng nhập lại.
- **Dòng 19–23 (`ADMIN_USER`, `ADMIN_PASSWORD`, `VIEWER_USER`, `VIEWER_PASSWORD`)**: Thông tin 2 tài khoản mặc định sẽ được tự động tạo (seed) vào bảng `users` trong lần đầu tiên khởi động Server (nếu bảng `users` chưa có tài khoản đó): `admin` (toàn quyền cấu hình, điều khiển lệnh downlink) và `viewer` (chỉ được xem biểu đồ và dữ liệu).
- **Dòng 25–28 (`DEFAULT_HIGH_C`, `DEFAULT_LOW_C`, `HYSTERESIS_C`)**:
  - `DEFAULT_HIGH_C=35.0`: Ngưỡng cảnh báo quá nhiệt mặc định (`35.0°C`).
  - `DEFAULT_LOW_C=10.0`: Ngưỡng cảnh báo nhiệt độ quá thấp mặc định (`10.0°C`).
  - `HYSTERESIS_C=0.5`: Độ trễ chống dao động (`0.5°C`). Ví dụ ngưỡng cao là `35.0°C`, khi nhiệt độ vượt `35.0°C` cảnh báo mở ra; nhưng nhiệt độ phải hạ xuống tận `<= 34.5°C` (`35.0 - 0.5`) thì cảnh báo mới tự đóng lại — tránh hiện tượng nhiệt độ nhảy `34.99 <-> 35.01` làm bật/tắt cảnh báo liên tục!
- **Dòng 30–35 (Nhóm thông số Watchdog phát hiện rớt mạng)**:
  - `DEFAULT_PERIOD_S=30`: Chu kỳ gửi dữ liệu mặc định của một node cảm biến (30 giây/lần) nếu node chưa báo chu kỳ riêng.
  - `OFFLINE_FACTOR=3` và `OFFLINE_MARGIN_S=15`: Công thức tính thời gian tối đa cho phép vắng mặt trước khi kết luận node bị mất kết nối (`offline`): $\text{timeout} = 3 \times 30 + 15 = 105\text{ giây}$ (cho phép rớt tới 3 chu kỳ liên tiếp cộng thêm 15 giây bù trễ mạng/đồng bộ batch).
  - `WATCHDOG_ENABLED=true`: Bật luồng ngầm (background thread) quét kiểm tra node mất kết nối.
  - `WATCHDOG_INTERVAL_S=10.0`: Cứ mỗi `10.0` giây, luồng Watchdog thức dậy kiểm tra toàn bộ danh sách node một lần.
- **Dòng 37–39 (`CMD_TIMEOUT_S`, `CMD_PENDING_TIMEOUT_S`)**:
  - `CMD_TIMEOUT_S=60`: Khi một lệnh điều khiển (ví dụ `ping`, `set_config`) đã được giao cho Gateway (`status='sent'`), nếu sau `60` giây Gateway không gửi kết quả xác nhận (`ack`) về thì Server tự đánh dấu lệnh là `timeout`.
  - `CMD_PENDING_TIMEOUT_S=600`: Khi người dùng bấm gửi lệnh trên Web, lệnh nằm chờ ở trạng thái `pending`; nếu suốt `600` giây (10 phút) không có Gateway nào lên lấy lệnh về thì cũng hủy thành `timeout`.
- **Dòng 41–42 (`CORS_ORIGINS=`)**: Danh sách các tên miền Frontend khác nguồn (Cross-Origin Resource Sharing) được phép gọi API (ví dụ `http://localhost:5173` nếu chạy dev riêng). Để trống khi Web SPA được phục vụ trực tiếp từ chính cổng `8000` của FastAPI (cùng một Origin nên không bị trình duyệt chặn CORS).

---

## Phần 2: Danh Sách Thư Viện Phụ Thuộc `server/requirements.txt`

File `requirements.txt` liệt kê toàn bộ các gói thư viện bên thứ ba cần cài đặt bằng lệnh `pip install -r requirements.txt`. Ký hiệu `>=` chỉ định **phiên bản tối thiểu** bắt buộc phải thỏa mãn.

### Trích dẫn mã nguồn (`server/requirements.txt`, dòng 1–12)

```text
fastapi>=0.110
uvicorn>=0.29
websockets>=12.0
SQLAlchemy>=2.0
PyMySQL>=1.1
cryptography>=42
PyJWT>=2.8
python-dotenv>=1.0
openpyxl>=3.1
pytest>=8.0
httpx>=0.27
requests>=2.31
```

### Giải thích vai trò từng thư viện (dòng 1–12)

1. **`fastapi>=0.110`** (dòng 1): Web Framework hiện đại bậc nhất của Python để xây dựng RESTful API và WebSocket. Nó tự động kết hợp **Starlette** (xử lý HTTP/WebSocket bất đồng bộ tốc độ cao) và **Pydantic** (kiểm tra kiểu dữ liệu đầu vào/đầu ra dựa trên Type Hints).
2. **`uvicorn>=0.29`** (dòng 2): Máy chủ ứng dụng chuẩn **ASGI** (Asynchronous Server Gateway Interface). Bản thân `FastAPI` chỉ là bộ khung xử lý logic, còn `uvicorn` mới là tiến trình mở socket TCP lắng nghe cổng `8000`, nhận gói tin HTTP/WebSocket từ card mạng rồi chuyển vào cho FastAPI.
3. **`websockets>=12.0`** (dòng 3): Thư viện cài đặt giao thức WebSocket (`ws://` / `wss://`) được `uvicorn` sử dụng ở tầng dưới để đẩy dữ liệu nhiệt độ và cảnh báo thời gian thực (real-time push) lên trình duyệt tại endpoint `/ws/live`.
4. **`SQLAlchemy>=2.0`** (dòng 4): Bộ công cụ CSDL và **ORM (Object-Relational Mapper)** thế hệ 2.0 chuẩn mực nhất của Python. Nó giúp ánh xạ mỗi bảng SQL thành một `class` Python và mỗi dòng dữ liệu thành một đối tượng (object), đồng thời quản lý hồ kết nối (Connection Pool).
5. **`PyMySQL>=1.1`** (dòng 5): Trình điều khiển (Database Driver) giao tiếp trực tiếp với MySQL Server 8.0 qua giao thức mạng của MySQL.
6. **`cryptography>=42`** (dòng 6): Thư viện mật mã học cấp thấp. MySQL 8.0 mặc định dùng cơ chế xác thực mật khẩu mới là `caching_sha2_password` (hoặc `sha256_password`); `PyMySQL` bắt buộc cần gói `cryptography` này để mã hóa RSA khi bắt tay đăng nhập vào MySQL 8.0!
7. **`PyJWT>=2.8`** (dòng 7): Thư viện tạo chữ ký và giải mã chuẩn thẻ định danh **JSON Web Token (RFC 7519)** cho chức năng đăng nhập Dashboard.
8. **`python-dotenv>=1.0`** (dòng 8): Đọc file văn bản `.env` và nạp các cặp `KEY=VALUE` vào từ điển biến môi trường `os.environ` của hệ điều hành.
9. **`openpyxl>=3.1`** (dòng 9): Thư viện đọc/ghi tệp bảng tính Microsoft Excel chuẩn `.xlsx` (hỗ trợ chế độ `write_only=True` để xuất hàng trăm nghìn dòng nhiệt độ tốn cực ít RAM).
10. **`pytest>=8.0`** (dòng 10): Khung kiểm thử tự động (Unit Test / Integration Test) để chạy bộ test kiểm tra toàn bộ API Server.
11. **`httpx>=0.27`** (dòng 11): HTTP Client hiện đại (hỗ trợ cả sync và async). `TestClient` của FastAPI dựa trên `httpx` để giả lập gửi request HTTP vào ứng dụng khi chạy `pytest`.
12. **`requests>=2.31`** (dòng 12): Thư viện gọi HTTP phổ biến dùng cho các công cụ giả lập Gateway (`tools/sim_gateway.py`) hoặc script kiểm thử bên ngoài.

---

## Phần 3: Kịch Bản Khởi Động Nhanh `server/run.ps1`

Đây là kịch bản **Windows PowerShell** giúp người vận hành khởi chạy Server chỉ bằng một câu lệnh gọn gàng (ví dụ `.\run.ps1 -Reload` hoặc `.\run.ps1 -Sqlite`), tự động kiểm tra môi trường ảo `.venv` và khởi tạo `.env` nếu chưa có.

### Trích dẫn mã nguồn (`server/run.ps1`, dòng 1–35)

```powershell
param(
    [string]$BindHost = "0.0.0.0",
    [int]$Port = 8000,
    [switch]$Reload,
    [switch]$Sqlite
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Error "Khong tim thay .venv\Scripts\python.exe. Vui long tao virtualenv va cai requirements.txt truoc."
    exit 1
}

$EnvFile = Join-Path $PSScriptRoot ".env"
$EnvExample = Join-Path $PSScriptRoot ".env.example"
if ((-not (Test-Path $EnvFile)) -and (Test-Path $EnvExample) -and (-not $Sqlite)) {
    Write-Host "[INFO] Chua co file .env -> Sao chep tu .env.example" -ForegroundColor Yellow
    Copy-Item $EnvExample $EnvFile
}

if ($Sqlite) {
    $env:DATABASE_URL = "sqlite:///./wsn_dev.db"
    Write-Host "[INFO] Dang chay che do SQLite cuc bo: $($env:DATABASE_URL)" -ForegroundColor Cyan
}

$UvicornArgs = @("-m", "uvicorn", "app.main:app", "--host", $BindHost, "--port", "$Port")
if ($Reload) {
    $UvicornArgs += "--reload"
}

Write-Host "[START] WSN Zigbee Server tai http://127.0.0.1:$Port" -ForegroundColor Green
& $VenvPython @UvicornArgs
```

### Giải thích chi tiết từng dòng

- **Dòng 1–6 (`param(...)`)**: Định nghĩa các tham số dòng lệnh cho file script PowerShell:
  - `[string]$BindHost = "0.0.0.0"`: Địa chỉ IP lắng nghe. `"0.0.0.0"` có nghĩa là lắng nghe trên **tất cả các card mạng** của máy tính (cả `127.0.0.1` cho trình duyệt trên cùng máy, lẫn IP Wi-Fi LAN kiểu `192.168.1.x` để bo mạch phần cứng **ESP32-C6 Gateway** bên ngoài có thể kết nối gửi dữ liệu vào!). Nếu chỉ để `127.0.0.1` thì mạch ESP32 thật sẽ không bao giờ gọi được Server.
  - `[int]$Port = 8000`: Cổng TCP mặc định là `8000`.
  - `[switch]$Reload`: Cờ bật/tắt (`True` khi gõ `-Reload`, `False` khi không gõ) để tự khởi động lại Server mỗi khi sửa code `.py`.
  - `[switch]$Sqlite`: Cờ chuyển nhanh sang chế độ chạy bằng file SQLite cục bộ mà không cần cài MySQL.
- **Dòng 8 (`$ErrorActionPreference = "Stop"`)**: Thiết lập chế độ an toàn của PowerShell — hễ bất kỳ lệnh nào gặp lỗi là dừng ngay toàn bộ script thay vì cố chạy tiếp các dòng dưới gây lỗi dây chuyền.
- **Dòng 9 (`Set-Location -Path $PSScriptRoot`)**: `$PSScriptRoot` là biến tự động chứa đường dẫn thư mục chứa file `run.ps1` (tức là `...\server`). Lệnh `Set-Location` (tương đương `cd`) chuyển thư mục làm việc về đúng `server/` để mọi đường dẫn tương đối (`app.main:app`, `./wsn_dev.db`) hoạt động chính xác dù bạn gọi script từ đâu.
- **Dòng 11–15**: Ghép đường dẫn tới trình thông dịch Python bên trong môi trường ảo `.venv\Scripts\python.exe`. Nếu file này không tồn tại (`-not (Test-Path $VenvPython)`), in thông báo lỗi đỏ hướng dẫn tạo virtualenv và thoát chương trình với mã lỗi `exit 1` (khác 0 = báo thất bại cho hệ điều hành).
- **Dòng 17–22**: Kiểm tra nếu người dùng chưa có file `.env`, mà trong thư mục lại có `.env.example` và người dùng **không** bật cờ `-Sqlite`, thì tự động copy `.env.example` thành `.env` giúp lần chạy đầu tiên không bị bỡ ngỡ.
- **Dòng 24–27**: Nếu người dùng truyền cờ `-Sqlite`, script gán trực tiếp biến môi trường của tiến trình hiện tại `$env:DATABASE_URL = "sqlite:///./wsn_dev.db"`. Giá trị trong `$env:` của tiến trình cha sẽ được kế thừa sang Python và **ưu tiên cao hơn** giá trị trong file `.env` (nhờ cơ chế mặc định `override=False` của `load_dotenv` mà ta sẽ thấy ở `config.py`).
- **Dòng 29–32**: Xây dựng mảng đối số `$UvicornArgs` để truyền cho `python.exe`:
  - `"-m", "uvicorn"`: Chạy module `uvicorn`.
  - `"app.main:app"`: Bảo Uvicorn tìm gói `app`, mở file `main.py`, và lấy đối tượng tên là `app` (chính là `FastAPI(...)`).
  - `"--host", $BindHost, "--port", "$Port"`: Gắn địa chỉ IP và cổng.
  - Nếu có `-Reload`, nối thêm phần tử `"--reload"` vào mảng.
- **Dòng 34–35**: In dòng thông báo màu xanh lá, sau đó toán tử gọi lệnh `& $VenvPython @UvicornArgs` thực thi `python.exe` và trải phẳng (splatting `@`) từng phần tử của mảng `$UvicornArgs` thành các tham số dòng lệnh riêng biệt.

---

## Phần 4: Gói Ứng Dụng `server/app/__init__.py` & Hằng Số `server/app/constants.py`

### 4.1. Tệp `server/app/__init__.py` (0 dòng — tệp rỗng)
Trong thư mục `server/app/` có một file tên là `__init__.py` hoàn toàn trống (0 byte). Với người mới học Python, đây không phải file thừa: sự hiện diện của `__init__.py` đánh dấu thư mục `app/` là một **Gói Python chuẩn (Regular Python Package)**, cho phép các file bên trong dùng cú pháp **import tương đối (relative import)** có dấu chấm ở đầu như `from .config import settings` hay `from ..db import get_db` một cách an toàn và tường minh.

### 4.2. Tệp `server/app/constants.py` (dòng 1–16)

#### Trích dẫn mã nguồn (`server/app/constants.py`, dòng 1–16)

```python
"""Hằng số dùng chung."""
FLAG_TEMP_HIGH = 1 << 0
FLAG_TEMP_LOW = 1 << 1
FLAG_SENSOR_ERR = 1 << 2
FLAG_HW_ALERT = 1 << 3
FLAG_LATE = 1 << 4
FLAG_IS_RELAY = 1 << 5

ALERT_TYPES = ("temp_high", "temp_low", "node_offline", "relay_lost", "hw_alert", "sensor_err")

EVENT_TYPES = (
    "gw_boot", "node_joined", "node_left", "node_online", "node_offline", "relay_lost",
    "relay_recovered", "route_changed", "permit_join", "duplicate_dropped", "wifi_reconnect", "info",
)

CMD_TYPES = ("set_config", "ping", "permit_join", "identify")
```

#### Giải thích chi tiết từng dòng

- **Dòng 1 (`"""Hằng số dùng chung."""`)**: Chuỗi đặt trong cặp 3 dấu nháy kép ngay đầu file được gọi là **Module Docstring** — tài liệu mô tả ngắn gọn mục đích của file này.
- **Dòng 2–7 (Cờ mặt nạ bit — Bitmask Flags)**:
  Toàn bộ các tên biến đều viết bằng **`UPPER_SNAKE_CASE`** vì đây là các hằng số bất biến, khớp 100% với thanh ghi cờ `flags` (`uint8_t`) trong gói tin nhị phân trên firmware C của ESP32-H2 / ESP32-C6!
  Toán tử `1 << k` là **phép dịch trái bit (Left Bitwise Shift)**: đẩy bit `1` sang trái `k` vị trí (tương đương tính $2^k$):
  - **Dòng 2**: `FLAG_TEMP_HIGH = 1 << 0` $\rightarrow$ Nhị phân `0000_0001` = Thập phân **`1`**. Bật khi firmware/cảm biến báo vượt ngưỡng nhiệt cao.
  - **Dòng 3**: `FLAG_TEMP_LOW = 1 << 1` $\rightarrow$ Nhị phân `0000_0010` = Thập phân **`2`**. Bật khi nhiệt độ tụt dưới ngưỡng thấp.
  - **Dòng 4**: `FLAG_SENSOR_ERR = 1 << 2` $\rightarrow$ Nhị phân `0000_0100` = Thập phân **`4`**. Bật khi cảm biến nhiệt độ (TMP102/SHT3x...) bị lỗi giao tiếp I2C, không đọc được giá trị.
  - **Dòng 5**: `FLAG_HW_ALERT = 1 << 3` $\rightarrow$ Nhị phân `0000_1000` = Thập phân **`8`**. Bật khi chân ngắt phần cứng `ALERT` của IC cảm biến nhiệt độ kích hoạt.
  - **Dòng 6**: `FLAG_LATE = 1 << 4` $\rightarrow$ Nhị phân `0001_0000` = Thập phân **`16`**. Bật khi gói tin bị đến trễ hoặc nằm chờ lâu trong hàng đợi đệm trước khi đồng bộ.
  - **Dòng 7**: `FLAG_IS_RELAY = 1 << 5` $\rightarrow$ Nhị phân `0010_0000` = Thập phân **`32`**. Đánh dấu node gửi gói tin này đóng vai trò là **Zigbee Router / Relay** (nút chuyển tiếp đa chặng) chứ không phải nút lá (End Device / Leaf).
  > **Tại sao dùng Bitmask thay vì 6 cột Boolean rời?** Vì chỉ với **1 số nguyên duy nhất** (ví dụ `flags = 33 = 32 + 1 = 0b00100001`), ta nén được cả 6 trạng thái cùng lúc! Khi muốn kiểm tra xem node có phải Relay không, ta chỉ cần phép toán AND bit cực nhanh: `bool(flags & FLAG_IS_RELAY)`.
- **Dòng 9 (`ALERT_TYPES`)**: Khai báo một **Tuple** (cặp ngoặc tròn `(..., ...)`) chứa 6 loại cảnh báo hợp lệ trong hệ thống:
  - `"temp_high"` (quá nhiệt), `"temp_low"` (dưới nhiệt), `"node_offline"` (nút lá mất kết nối), `"relay_lost"` (nút chuyển tiếp Zigbee Router mất kết nối — nghiêm trọng hơn vì có thể kéo theo các nút con rớt mạng!), `"hw_alert"` (cảnh báo chân phần cứng IC cảm biến), `"sensor_err"` (hỏng/lỗi đọc cảm biến).
  - **Tại sao dùng `tuple` `(...)` thay vì `list` `[...]`?** Vì `tuple` trong Python là kiểu **bất biến (immutable)** — không ai có thể vô tình gọi `.append()` hay sửa xóa phần tử của danh sách hằng số này trong lúc chương trình chạy!
- **Dòng 11–14 (`EVENT_TYPES`)**: Tuple liệt kê 12 loại sự kiện nhật ký hệ thống (System/Network Events): khởi động gateway (`gw_boot`), node gia nhập/rời mạng Zigbee (`node_joined`, `node_left`), trạng thái online/offline (`node_online`, `node_offline`), mất/khôi phục nút chuyển tiếp (`relay_lost`, `relay_recovered`), đổi đường đi đa chặng (`route_changed` — khi node đổi cha `parent_short`), mở cho phép ghép mạng (`permit_join`), bỏ gói trùng (`duplicate_dropped`), kết nối lại Wi-Fi (`wifi_reconnect`), và thông tin chung (`info`).
- **Dòng 16 (`CMD_TYPES`)**: Tuple gồm 4 loại lệnh điều khiển chiều xuống (**Downlink Commands**) mà Admin có thể ra lệnh từ Dashboard xuống Gateway/Node:
  - `"set_config"`: Đổi chu kỳ lấy mẫu/gửi báo cáo và ngưỡng nhiệt độ cảnh báo của Node.
  - `"ping"`: Đo độ trễ khứ hồi (RTT) tới một Node.
  - `"permit_join"`: Mở khóa mạng Zigbee trên Coordinator trong $N$ giây để thêm thiết bị mới.
  - `"identify"`: Nháy đèn LED trên bo mạch Node để kỹ thuật viên nhận diện vị trí vật lý ngoài thực địa.

---

## Phần 5: Xử Lý Thời Gian Chuẩn UTC Mili-Giây `server/app/timeutil.py`

Trong các hệ thống IoT phân tán (ESP32 Node $\rightarrow$ ESP32 Gateway $\rightarrow$ Python Server $\rightarrow$ MySQL $\rightarrow$ Trình duyệt Web tại Việt Nam GMT+7), **lệch múi giờ** và **mất độ chính xác mili-giây** là hai lỗi kinh điển nhất. Module `timeutil.py` giải quyết triệt để vấn đề này bằng một quy ước thống nhất:
- **Trong Database**: Toàn bộ cột thời gian lưu giờ **UTC** ở dạng **naive `datetime`** (không gắn đối tượng `tzinfo`, vì MySQL `DATETIME(3)` không lưu múi giờ kèm theo) và làm tròn chuẩn tới **mili-giây**.
- **Khi xuất ra JSON cho Web / Gateway**: Luôn cung cấp song song cả số nguyên **Unix Epoch Milliseconds** (`int`, số mili-giây tính từ `1970-01-01T00:00:00Z`) và chuỗi chuẩn quốc tế **ISO-8601 có hậu tố `"Z"`** (ví dụ `"2026-12-17T08:30:15.250Z"` — chữ `Z` viết tắt của *Zulu time = UTC*, trình duyệt đọc chữ `Z` sẽ tự động cộng +7 tiếng sang giờ Việt Nam cho người xem!).

### Trích dẫn mã nguồn (`server/app/timeutil.py`, dòng 1–34)

```python
"""Tiện ích thời gian: toàn bộ DB lưu datetime *naive* theo UTC."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

EPOCH = datetime(1970, 1, 1)
_MS = timedelta(milliseconds=1)


def utcnow() -> datetime:
    """UTC hiện tại, naive, làm tròn đến mili-giây."""
    n = datetime.now(timezone.utc).replace(tzinfo=None)
    return n.replace(microsecond=(n.microsecond // 1000) * 1000)


def to_ms(dt: Optional[datetime]) -> Optional[int]:
    if dt is None:
        return None
    return int((dt - EPOCH) // _MS)


def from_ms(ms: int | float) -> datetime:
    return EPOCH + timedelta(milliseconds=int(ms))


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.isoformat(timespec="milliseconds") + "Z"


def now_ms() -> int:
    return to_ms(utcnow())
```

### Giải thích chi tiết từng dòng

- **Dòng 1**: Docstring nêu rõ quy ước vàng: mọi `datetime` lưu vào DB đều là *naive* (không đính `tzinfo`) nhưng mang giá trị của múi giờ chuẩn quốc tế **UTC**.
- **Dòng 2 (`from __future__ import annotations`)**: Chỉ thị đặc biệt của Python (PEP 563) bắt buộc đặt ở đầu file. Nó bảo trình thông dịch Python: *"Đừng tính toán ngay các biểu thức Type Hints lúc nạp file, hãy lưu tạm chúng dưới dạng chuỗi ký tự"*. Nhờ dòng này, code chạy trên Python 3.9/3.10+ đều dùng được cú pháp viết tắt kiểu mới rất mượt như `int | float` (ở dòng 23) và tránh lỗi khi hai class tham chiếu chéo nhau.
- **Dòng 4–5**: Import `datetime` (mốc ngày giờ), `timedelta` (khoảng chênh lệch thời gian), `timezone` (múi giờ) từ thư viện chuẩn `datetime`, và `Optional` từ `typing`.
- **Dòng 7 (`EPOCH = datetime(1970, 1, 1)`)**: Hằng số mốc gốc thời gian Unix (**Unix Epoch**: 00 giờ 00 phút 00 giây ngày 1/1/1970 UTC, dạng naive để khớp phép trừ với các `datetime` naive khác).
- **Dòng 8 (`_MS = timedelta(milliseconds=1)`)**: Hằng số nội bộ (có dấu `_` đầu tên biến) biểu diễn khoảng thời gian đúng **1 mili-giây** ($10^{-3}$ giây). Tạo sẵn một lần ở cấp module để tái sử dụng hàng triệu lần mà không tốn công khởi tạo lại đối tượng `timedelta` mỗi lần gọi `to_ms()`.
- **Dòng 11–14 (`def utcnow() -> datetime:`)**:
  - Tại sao không dùng `datetime.utcnow()` cũ của Python? Vì từ Python 3.12+, hàm `datetime.utcnow()` đã bị đánh dấu lỗi thời (*deprecated*). Cách chuẩn hiện đại ở **dòng 13** là gọi `datetime.now(timezone.utc)` để lấy giờ UTC chính xác, rồi gọi `.replace(tzinfo=None)` để gỡ nhãn múi giờ ra thành đối tượng *naive* tương thích 100% với cả MySQL `DATETIME(3)` lẫn SQLite.
  - **Dòng 14**: Đối tượng `datetime` của Python lưu độ chính xác tới **micro-giây** ($10^{-6}$ giây, từ `0` đến `999999`), trong khi MySQL `DATETIME(3)` chỉ lưu tới **mili-giây** ($10^{-3}$ giây). Nếu không cắt bớt 3 chữ số cuối của micro-giây, MySQL có thể làm tròn lên (ví dụ `.999600` làm tròn sang giây kế tiếp!) khiến giá trị trong bộ nhớ Python lệch 1ms so với giá trị đọc lại từ MySQL! Phép chia nguyên `(n.microsecond // 1000) * 1000` (ví dụ `456789 // 1000 * 1000 = 456000`) cắt gọn phần lẻ micro-giây về chẵn mili-giây, đảm bảo Python và MySQL khớp tuyệt đối từng mili-giây!
- **Dòng 17–20 (`def to_ms(dt: Optional[datetime]) -> Optional[int]:`)**:
  - Chuyển một mốc `datetime` thành số nguyên mili-giây tính từ 1/1/1970 (`epoch_ms`).
  - Type Hint `Optional[datetime] -> Optional[int]` báo rõ: nếu truyền vào `None` (ví dụ `closed_at` của một cảnh báo chưa đóng đang là `NULL`), **dòng 18–19** trả ngay về `None` an toàn mà không bị văng lỗi `TypeError`.
  - **Dòng 20**: `(dt - EPOCH)` tạo ra một đối tượng `timedelta`; đem chia nguyên `// _MS` (chia cho 1ms) cho ra đúng tổng số mili-giây, bọc `int(...)` để đảm bảo kiểu số nguyên chuẩn.
- **Dòng 23–24 (`def from_ms(ms: int | float) -> datetime:`)**:
  - Hàm ngược của `to_ms()`: nhận số mili-giây `ms` do Gateway ESP32-C6 gửi lên trong JSON (có thể là `int` hoặc `float`), ép `int(ms)` rồi cộng `timedelta(milliseconds=...)` vào mốc gốc `EPOCH` để thu được đối tượng `datetime` lưu vào MySQL.
- **Dòng 27–30 (`def iso(dt: Optional[datetime]) -> Optional[str]:`)**:
  - Chuyển `datetime` sang chuỗi văn bản chuẩn ISO-8601 cho Dashboard hiển thị. Nếu `dt` là `None` thì trả `None`.
  - `dt.isoformat(timespec="milliseconds")` luôn xuất cố định 3 chữ số phần nghìn giây (kể cả `.000`), sau đó nối thêm ` + "Z"` ở cuối (ví dụ `"2026-12-17T15:04:05.120Z"`).
- **Dòng 33–34 (`def now_ms() -> int:`)**: Hàm tiện ích kết hợp `to_ms(utcnow())` để lấy ngay mốc thời gian UTC hiện tại dưới dạng số nguyên mili-giây (rất hay dùng khi đóng gói `server_time_ms` trả về cho Gateway đồng bộ đồng hồ).

---

## Phần 6: Đọc & Ép Kiểu Cấu Hình An Toàn `server/app/config.py`

Mọi biến trong file `.env` hay `os.environ` của hệ điều hành thực chất **đều chỉ là chuỗi ký tự (`str`)** (ví dụ `"8000"`, `"35.0"`, `"true"`). Nếu trong code ta lấy thẳng `os.environ.get("OFFLINE_FACTOR")` mà quên ép kiểu sang `int`, phép nhân `3 * 30` sẽ biến thành nhân chuỗi `"3" * 30 = "33333..."` gây lỗi thảm khốc! Module `config.py` gom toàn bộ việc đọc `.env`, ép kiểu an toàn có giá trị dự phòng (fallback default) vào một đối tượng duy nhất `settings`.

### Trích dẫn mã nguồn (`server/app/config.py`, dòng 1–68)

```python
"""Cấu hình server, đọc từ biến môi trường (và file .env nếu có)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # thư mục server/
load_dotenv(BASE_DIR / ".env")


def _str(name: str, default: str) -> str:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    def __init__(self) -> None:
        self.database_url = _str(
            "DATABASE_URL",
            "mysql+pymysql://wsn_user:wsn_pass@127.0.0.1:3306/wsn_zigbee?charset=utf8mb4",
        )
        self.gateway_api_key = _str("GATEWAY_API_KEY", "change-me-gateway-key")
        self.jwt_secret = _str("JWT_SECRET", "change-me-jwt-secret-please-use-32+chars")
        self.jwt_expire_min = _int("JWT_EXPIRE_MIN", 720)
        self.admin_username = _str("ADMIN_USER", _str("ADMIN_USERNAME", "admin"))
        self.admin_password = _str("ADMIN_PASSWORD", "admin123")
        self.viewer_username = _str("VIEWER_USER", _str("VIEWER_USERNAME", "viewer"))
        self.viewer_password = _str("VIEWER_PASSWORD", "viewer123")
        # Ngưỡng nhiệt mặc định (°C) khi chưa có bản ghi thresholds
        self.default_high_c = _float("DEFAULT_HIGH_C", 35.0)
        self.default_low_c = _float("DEFAULT_LOW_C", 10.0)
        self.hysteresis_c = _float("HYSTERESIS_C", 0.5)
        # Chu kỳ gửi mặc định khi node chưa báo period_s
        self.default_period_s = _int("DEFAULT_PERIOD_S", 30)
        self.offline_factor = _int("OFFLINE_FACTOR", 3)  # node_offline = factor*period + margin
        self.offline_margin_s = _int("OFFLINE_MARGIN_S", 15)
        self.watchdog_enabled = _bool("WATCHDOG_ENABLED", True)
        self.watchdog_interval_s = _float("WATCHDOG_INTERVAL_S", 10.0)
        self.cmd_timeout_s = _int("CMD_TIMEOUT_S", 60)  # sent mà không có ack
        self.cmd_pending_timeout_s = _int("CMD_PENDING_TIMEOUT_S", 600)  # pending mà gateway không lấy
        self.min_valid_epoch_ms = 1577836800000  # 2020-01-01 UTC
        self.cors_origins = [o.strip() for o in _str("CORS_ORIGINS", "").split(",") if o.strip()]


settings = Settings()
```

### Giải thích chi tiết từng dòng

- **Dòng 4–7**: Import `os` (truy cập `os.environ`), `Path` từ `pathlib` (xử lý đường dẫn hướng đối tượng đa nền tảng Windows/Linux), và `load_dotenv` từ gói `python-dotenv`.
- **Dòng 9 (`BASE_DIR = Path(__file__).resolve().parent.parent`)**:
  - `__file__` là biến đặc biệt chứa đường dẫn của chính file đang chạy (`.../server/app/config.py`).
  - `.resolve()` biến nó thành đường dẫn tuyệt đối đầy đủ.
  - `.parent` lần 1 nhảy ra thư mục `.../server/app`.
  - `.parent` lần 2 nhảy ra thư mục `.../server`. Nhờ vậy dù bạn đứng ở bất kỳ thư mục nào gõ lệnh chạy Python, `BASE_DIR` luôn trỏ chính xác vào thư mục gốc `server/`!
- **Dòng 10 (`load_dotenv(BASE_DIR / ".env")`)**:
  - Toán tử `/` giữa đối tượng `Path` và chuỗi `".env"` được `pathlib` nạp chồng (operator overloading) để nối đường dẫn thông minh (`\` trên Windows, `/` trên Linux).
  - Nếu file `.env` tồn tại, `load_dotenv` nạp các biến vào `os.environ` (nếu không có file `.env`, hàm lặng lẽ bỏ qua mà không báo lỗi; nếu biến môi trường đã được set sẵn từ ngoài như cờ `-Sqlite` trong `run.ps1` hay trong `pytest`, nó giữ nguyên biến bên ngoài chứ không ghi đè).
- **Dòng 13–36 (4 hàm trợ giúp nội bộ `_str`, `_int`, `_float`, `_bool`)**:
  Đều có dấu `_` ở đầu tên hàm vì chỉ dùng nội bộ trong `config.py`:
  - **Dòng 13–15 (`_str`)**: Đọc biến môi trường `name`; nếu không tồn tại (`None`) hoặc người dùng để trống sau dấu bằng (`""`), trả về giá trị mặc định `default`.
  - **Dòng 18–22 (`_int`)**: Dùng khối `try ... except (TypeError, ValueError):` để ép sang số nguyên `int(...)`. Nếu ai đó gõ nhầm chữ `"abc"` vào `JWT_EXPIRE_MIN=abc`, thay vì làm sập Server lúc khởi động, khối `except` bắt lỗi `ValueError` và quay về dùng giá trị an toàn `default`!
  - **Dòng 25–29 (`_float`)**: Tương tự `_int`, ép sang số thực dấu phẩy động `float(...)` an toàn cho các thông số nhiệt độ và thời gian giây lẻ.
  - **Dòng 32–36 (`_bool`)**: Lưu ý cực kỳ quan trọng cho người mới học Python: trong Python, `bool("false")` lại trả về **`True`** (vì mọi chuỗi khác rỗng đều có tính đúng — truthy)! Do đó ta phải viết hàm `_bool` riêng: cắt khoảng trắng hai đầu (`.strip()`), đổi về chữ thường (`.lower()`), rồi kiểm tra xem có nằm trong tập `("1", "true", "yes", "on")` hay không. Nếu gõ `"false"` hoặc `"0"`, kết quả trả về đúng là `False`!
- **Dòng 39–65 (`class Settings:`)**:
  - `def __init__(self) -> None:` là hàm khởi tạo (Constructor) của lớp `Settings`. Tham số đầu tiên `self` chính là **tham chiếu trỏ tới đối tượng `Settings` đang được tạo ra trên vùng nhớ Heap**.
  - **Dòng 41–47**: Khởi tạo `database_url`, `gateway_api_key`, `jwt_secret`, `jwt_expire_min` khớp với các biến trong `.env.example`.
  - **Dòng 48 & 50**: `self.admin_username = _str("ADMIN_USER", _str("ADMIN_USERNAME", "admin"))` — một mẹo tương thích ngược rất tinh tế: ưu tiên đọc `ADMIN_USER`; nếu không có thì thử đọc tên đồng nghĩa `ADMIN_USERNAME`; nếu vẫn không có mới dùng mặc định `"admin"`. Tương tự cho `viewer_username`.
  - **Dòng 53–63**: Đọc toàn bộ ngưỡng nhiệt (`default_high_c=35.0`, `default_low_c=10.0`, `hysteresis_c=0.5`), thông số Watchdog (`default_period_s=30`, `offline_factor=3`, `offline_margin_s=15`, `watchdog_enabled=True`, `watchdog_interval_s=10.0`) và timeout lệnh (`cmd_timeout_s=60`, `cmd_pending_timeout_s=600`).
  - **Dòng 64 (`self.min_valid_epoch_ms = 1577836800000`)**: Hằng số mốc `2020-01-01T00:00:00Z` tính bằng mili-giây. Tại sao cần con số này? Khi bo mạch ESP32-C6 Gateway vừa cấp điện mà **chưa kịp đồng bộ giờ quốc tế NTP qua Wi-Fi**, đồng hồ hệ thống của ESP32 đếm từ `0` (năm 1970)! Nếu Server thấy thời gian Gateway gửi lên nhỏ hơn mốc năm 2020 (`1577836800000`), Server lập tức biết ngay đồng hồ Gateway chưa có NTP (`gw_epoch_ok = False`) để tự quy đổi lại mốc thời gian gói tin theo đồng hồ chuẩn của Server!
  - **Dòng 65 (`self.cors_origins`)**: Sử dụng kỹ thuật **List Comprehension** đặc trưng của Python: lấy chuỗi `CORS_ORIGINS`, cắt theo dấu phẩy `.split(",")`, với mỗi phần tử `o` chỉ giữ lại những phần tử sau khi cắt khoảng trắng (`if o.strip()`) và lưu dạng `o.strip()`. Nếu `CORS_ORIGINS=""`, kết quả là danh sách rỗng `[]` (chứ không bị thành `[""]`).
- **Dòng 68 (`settings = Settings()`)**: Khởi tạo một thực thể đơn nhất (**Singleton Pattern** cấp module). Mọi module khác trong dự án chỉ cần `from .config import settings` là cùng chia sẻ tham chiếu tới đúng đối tượng `settings` duy nhất này trên Heap.

---

## Phần 7: Quản Lý Engine, Connection Pool & Phiên Giao Dịch `server/app/db.py`

Tệp `db.py` là cầu nối giữa ứng dụng Python và hệ quản trị cơ sở dữ liệu (MySQL 8.0 ở môi trường chạy thật, hoặc SQLite khi chạy kiểm thử `pytest` / demo nhanh). Ở tệp này, bạn sẽ thấy trọn vẹn sức mạnh của **Connection Pool**, **Decorator `@event.listens_for` / `@contextmanager`**, và **Generator `yield`**!

### Trích dẫn mã nguồn (`server/app/db.py`, dòng 1–77)

```python
"""Kết nối CSDL (SQLAlchemy 2.x). MySQL 8 là mặc định, SQLite dùng để test."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    kw: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kw["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
            kw["poolclass"] = StaticPool
    else:
        kw.update(pool_recycle=1800, pool_size=10, max_overflow=20)
    eng = create_engine(url, **kw)
    if url.startswith("sqlite"):

        @event.listens_for(eng, "connect")
        def _sqlite_pragmas(dbapi_conn, _rec):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            try:
                cur.execute("PRAGMA journal_mode=WAL")
            except Exception:
                pass
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

    return eng


engine: Engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dependency FastAPI: một session cho mỗi request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  (đăng ký bảng)

    Base.metadata.create_all(bind=engine)


def db_ok() -> bool:
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
```

### Giải thích chi tiết từng dòng và cơ chế bên dưới

#### 1. Lớp cơ sở khai báo ORM `Base` (dòng 15–16)
- `class Base(DeclarativeBase): pass`: Trong SQLAlchemy 2.0, mọi lớp đại diện cho một bảng SQL (như `Gateway`, `Node`, `Reading`...) đều kế thừa từ lớp cha `Base` này.
- Dù thân lớp chỉ có chữ `pass` (rỗng), bên trong `DeclarativeBase` đã tích hợp sẵn một bộ sổ đăng ký siêu dữ liệu gọi là **`Base.metadata`**. Bất cứ khi nào Python đọc thấy một class con kế thừa `Base`, class đó tự động đăng ký tên bảng, danh sách cột, khóa ngoại và chỉ mục vào `Base.metadata`!

#### 2. Hàm tạo Engine & Connection Pool `make_engine(url: str) -> Engine` (dòng 19–40)
`Engine` là đối tượng trung tâm quản lý **Hồ kết nối (Connection Pool)**. Tại sao phải có Connection Pool? Việc bắt tay TCP + xác thực RSA với MySQL 8.0 mất vài chục mili-giây. Nếu mỗi lần có gói tin nhiệt độ gửi lên lại mở mới một kết nối TCP rồi đóng đi thì Server sẽ rất chậm. Thay vào đó, Pool giữ sẵn một số kết nối TCP mở thường trực để cho mượn ngay lập tức!
- **Dòng 20 (`kw: dict = {"pool_pre_ping": True}`)**: Bật tính năng **"Ping thử trước khi cho mượn"**. Nếu Server để qua đêm không có ai truy cập, MySQL có thể ngắt kết nối nhàn rỗi (`wait_timeout`). Nhờ `pool_pre_ping=True`, mỗi khi lấy kết nối từ Pool ra, SQLAlchemy tự bắn 1 gói kiểm tra siêu nhẹ; nếu thấy kết nối đã đứt, nó âm thầm mở kết nối mới thay thế — triệt tiêu hoàn toàn lỗi kinh điển *"MySQL server has gone away"*!
- **Dòng 21–24 (Nhánh cấu hình riêng khi chạy SQLite)**:
  - `check_same_thread: False`: Mặc định driver `sqlite3` của Python cấm luồng B dùng kết nối tạo ở luồng A. Trong FastAPI + luồng nền Watchdog, nhiều thread trong threadpool xử lý request nên phải tắt ràng buộc này.
  - `timeout: 30`: Nếu 2 luồng cùng ghi vào file SQLite một lúc, luồng sau chịu khó chờ khóa (lock) tối đa 30 giây thay vì báo lỗi `database is locked` ngay.
  - **Dòng 23–24**: Nếu chạy SQLite trên bộ nhớ RAM (`:memory:`) lúc chạy `pytest`, mỗi lần đóng kết nối là toàn bộ CSDL trong RAM biến mất. Dùng `StaticPool` ép Engine dùng chung đúng **1 kết nối duy nhất trên RAM** xuyên suốt bài test để không bị mất bảng dữ liệu.
- **Dòng 25–26 (Nhánh cấu hình tối ưu cho MySQL 8.0)**:
  - `pool_recycle=1800`: Tự động làm mới (tái chế) các kết nối đã sống quá `1800` giây (30 phút), nhỏ hơn nhiều so với `wait_timeout` mặc định (8 giờ) của MySQL.
  - `pool_size=10`: Duy trì thường trực tối đa **10 kết nối** sẵn sàng trong hồ.
  - `max_overflow=20`: Khi lưu lượng tăng đột biến (ví dụ nhiều Gateway đồng bộ + nhiều người dùng tải báo cáo Excel cùng lúc), cho phép mở tràn thêm tối đa **20 kết nối tạm thời** (tổng cộng chịu tải tới **30 truy vấn đồng thời**).
- **Dòng 27 (`eng = create_engine(url, **kw)`)**: Toán tử `**kw` (Dictionary Unpacking) bung các cặp key-value trong từ điển `kw` thành các tham số có tên truyền vào `create_engine`.
- **Dòng 28–38 (Minh họa hoàn hảo về Decorator & Con trỏ hàm `@event.listens_for`)**:
  - `@event.listens_for(eng, "connect")` đăng ký hàm nội bộ `_sqlite_pragmas` làm **hàm callback (con trỏ hàm)** gắn vào sự kiện `"connect"` của đối tượng `eng`.
  - Mỗi khi SQLite mở một kết nối vật lý mới (`dbapi_conn`), SQLAlchemy tự động gọi hàm `_sqlite_pragmas(dbapi_conn, _rec)`:
    - `PRAGMA journal_mode=WAL` (*Write-Ahead Logging*): Cho phép nhiều luồng **đọc và ghi đồng thời** trên SQLite mà không chặn nhau (ví dụ Dashboard đang đọc biểu đồ trong khi Gateway đang ghi gói `/sync`).
    - `PRAGMA synchronous=NORMAL`: Tăng tốc độ ghi đĩa trên chế độ WAL mà vẫn an toàn dữ liệu.

#### 3. Khởi tạo `engine` và nhà máy tạo phiên `SessionLocal` (dòng 43–44)
- **Dòng 43**: Tạo đối tượng `engine` toàn cục từ `settings.database_url`.
- **Dòng 44 (`SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)`)**:
  - `sessionmaker(...)` **không phải là một phiên kết nối**, mà là một **nhà máy sản xuất phiên (Session Factory — một đối tượng Callable)**. Mỗi khi ta gọi `SessionLocal()`, nó mới đẻ ra một đối tượng `Session` riêng biệt cho request hiện tại!
  - `autoflush=False`: Không tự động đẩy ngầm SQL xuống DB trước mỗi câu `SELECT` trừ khi lập trình viên chủ động gọi `db.flush()` hoặc `db.commit()` (giúp kiểm soát hoàn toàn thời điểm bắt lỗi trùng khóa `IntegrityError` trong `ingest.py`).
  - `expire_on_commit=False`: Mặc định sau khi `db.commit()`, SQLAlchemy đánh dấu mọi thuộc tính của đối tượng ORM là "hết hạn" (expired), hễ đọc `node.node_id` lại phải bắn thêm 1 câu `SELECT` thừa xuống MySQL. Đặt `expire_on_commit=False` giúp ta đọc ngay dữ liệu trên đối tượng Python sau khi commit để trả JSON hoặc bắn WebSocket mà không tốn thêm bất kỳ truy vấn SQL phụ nào!

#### 4. Cơ chế `yield` Generator trong `get_db()` và `@contextmanager` trong `session_scope()` (dòng 47–62)

Hãy quan sát kỹ hai hàm cực kỳ quan trọng này:
- **`get_db()` (dòng 47–53)** — Dùng cho **FastAPI Dependency Injection (`Depends(get_db)`)**:
  ```text
  [1] Request HTTP tới API ──► FastAPI gọi get_db()
  [2] db = SessionLocal()   ──► Tạo phiên làm việc mới
  [3] yield db              ──► TẠM DỪNG get_db(), trao tham chiếu `db` cho hàm xử lý API!
  [4] Hàm API chạy: SELECT / INSERT / db.commit() ... (có thể thành công hoặc văng lỗi 500/404)
  [5] Hàm API kết thúc      ──► Đánh thức get_db() dậy chạy khối `finally:`
  [6] db.close()            ──► Hủy giao dịch dở dang (nếu lỗi) và TRẢ KẾT NỐI VỀ CONNECTION POOL!
  ```
  Nhờ `try ... yield db ... finally: db.close()`, dù code bên trong API có gặp lỗi nghiêm trọng đến đâu, kết nối MySQL **100% luôn được trả về Pool**, không bao giờ xảy ra hiện tượng chạy vài tiếng bị treo cứng Server do cạn kiệt Pool!
- **`session_scope()` (dòng 56–62)** — Dùng cho **các tác vụ chạy ngoài HTTP Request** (như luồng ngầm `watchdog.py` hoặc hàm khởi động `lifespan` trong `main.py`):
  - Decorator `@contextmanager` (từ thư viện chuẩn `contextlib`) biến hàm generator chứa `yield` thành một đối tượng hỗ trợ câu lệnh **`with session_scope() as db:`**.
  - Khi bước vào khối `with`, nó chạy tới `yield db`; khi bước ra khỏi khối `with`, nó tự động chạy `finally: db.close()`.

#### 5. Khởi tạo bảng `init_db()` và kiểm tra sức khỏe `db_ok()` (dòng 65–77)
- **Dòng 65–68 (`init_db()`)**:
  - `from . import models  # noqa: F401`: Import module `models` để Python thực thi toàn bộ 9 class bảng nhằm đăng ký chúng vào `Base.metadata` (chú thích `# noqa: F401` bảo công cụ kiểm tra code linter đừng cảnh báo "import mà không dùng biến `models`").
  - `Base.metadata.create_all(bind=engine)`: Tự động kiểm tra trên MySQL/SQLite; bảng nào chưa tồn tại thì tự sinh câu lệnh `CREATE TABLE IF NOT EXISTS ...` tạo bảng đầy đủ cột, khóa ngoại và index!
- **Dòng 71–77 (`db_ok() -> bool`)**: Mở thử một kết nối từ `engine` và chạy câu SQL tối giản nhất thế giới `text("SELECT 1")`. Nếu MySQL trả lời thành công thì trả về `True`, nếu sập mạng/sai mật khẩu thì bắt `Exception` trả về `False` (phục vụ endpoint kiểm tra sức khỏe hệ thống `GET /healthz`).

---

## Phần 8: Giải Mã Toàn Diện Kiểu Dữ Liệu & Ràng Buộc Trong MySQL 8.0

Trước khi đi vào từng dòng của 9 bảng trong `models.py` và `schema.sql`, sinh viên mới học SQL cần hiểu **tại sao mỗi cột lại chọn kiểu dữ liệu khác nhau** chứ không dùng chung `INT` hay `TEXT` cho mọi thứ:

### 8.1. Bảng so sánh các kiểu dữ liệu MySQL 8.0 dùng trong dự án

| Kiểu MySQL 8.0 | Kiểu SQLAlchemy | Kích thước | Miền giá trị / Đặc điểm | Khi nào dùng trong dự án WSN Zigbee? |
| :--- | :--- | :--- | :--- | :--- |
| **`BOOL`** *(bí danh của `TINYINT(1)`)* | `Boolean` | **1 byte** | `0` (`False`) hoặc `1` (`True`) | Các cờ trạng thái Đúng/Sai: `online`, `gw_epoch_ok`, `acked`, `ok`, `active`. |
| **`SMALLINT`** | `SmallInteger` | **2 byte** | `-32,768` $\rightarrow$ `+32,767` | Các đại lượng vật lý/vô tuyến nhỏ: cường độ sóng `rssi` / `wifi_rssi` (ví dụ `-65` dBm), chất lượng liên kết `lqi` (`0..255`), kênh Zigbee `channel` (`11..26`), số bước nhảy `hops` (`1..10`), số lần gửi lại `retry`. Tiết kiệm một nửa dung lượng so với `INTEGER`! |
| **`INTEGER`** *(hay `INT`)* | `Integer` | **4 byte** | `-2,147,483,648` $\rightarrow$ `+2,147,483,647` (~2.14 tỷ) | Mã nút `node_id`, địa chỉ ngắn Zigbee 16-bit `short_addr` (`0..65535`), `pan_id`, chu kỳ `period_s`, mặt nạ cờ `flags`, khóa chính các bảng ít bản ghi (`gateways`, `thresholds`, `users`). |
| **`BIGINT`** | `BigInteger` / `BigPK` | **8 byte** | $\approx \pm 9.22 \times 10^{18}$ (9 tỷ tỷ) | Khóa chính tự tăng `id` của các bảng phình to liên tục 24/7 (`readings`, `alerts`, `events`, `pings`, `commands` — không bao giờ sợ tràn số 2.14 tỷ!), các bộ đếm `boot_id`, `seq`, `uptime_s`, `token`, và các mốc thời gian mili-giây `gw_last_seen_ms` (~`1.79 × 10¹²` đã vượt quá giới hạn 4 byte của `INTEGER`!). |
| **`FLOAT`** | `Float` | **4 byte** | Số thực dấu phẩy động chuẩn IEEE-754 | Nhiệt độ môi trường `temp_c`, ngưỡng `high_c` / `low_c`, giá trị cảnh báo `value` / `threshold`, thời gian phản hồi ping `rtt_ms` / `aps_ack_ms`. |
| **`VARCHAR(n)`** | `String(n)` | Biến thiên (`L + 1` hoặc `L + 2` byte) | Chuỗi văn bản dài tối đa `n` ký tự Unicode | Chỉ chiếm đúng số byte của các ký tự thực tế (ví dụ `VARCHAR(255)` lưu chữ `"ok"` chỉ tốn 3 byte, không lãng phí 255 byte như `CHAR(255)`). Dùng cho `gw_id`, `ieee`, `role`, `type`, `message`, `username`, `password_hash`. |
| **`DATETIME(3)`** | `DT3` (`mysql.DATETIME(fsp=3)`) | **5 + 2 = 7 byte** | `YYYY-MM-DD HH:MM:SS.mmm` | Lưu ngày giờ chính xác tới **3 chữ số phần thập phân của giây = mili-giây (`1/1000s`)**! |
| **`JSON`** | `JSON` | Biến thiên (Binary JSON) | Cấu trúc cây JSON nhị phân gốc của MySQL 8.0 | Lưu tham số linh hoạt `params` của lệnh điều khiển trong bảng `commands` (mỗi loại lệnh `ping`, `set_config`, `permit_join` có tập tham số khác nhau mà không cần tách chục cột rời rạc). |

### 8.2. Tại sao bắt buộc dùng `DATETIME(3)` thay vì `DATETIME` thường?
- Trong MySQL, `DATETIME` mặc định có độ chính xác **chỉ tới hàng giây** (`HH:MM:SS`).
- Trong mạng cảm biến không dây Zigbee Multi-hop, 10 node cảm biến có thể cùng gửi báo cáo qua một nút Relay, hoặc Gateway gom một lô (batch) 20 gói tin gửi lên `/api/v1/gw/sync`, hoặc hai sự kiện `node_joined` $\rightarrow$ `route_changed` diễn ra cách nhau chỉ **50 mili-giây**!
- Nếu dùng `DATETIME` thường, tất cả đều bị cắt cụt thành cùng một giây `15:00:01`, mất hoàn toàn khả năng tính độ trễ và sắp xếp đúng trình tự nhân quả. Dùng **`DATETIME(3)` (`fsp=3` — Fractional Seconds Precision)** lưu trọn vẹn `.000` đến `.999` giây!

### 8.3. Giải thích các từ khóa kiến trúc bảng InnoDB trong `schema.sql`
1. **`ENGINE=InnoDB`**: Bộ máy lưu trữ mặc định và mạnh nhất của MySQL 8.0, hỗ trợ đầy đủ **Giao dịch ACID (Transaction: Commit / Rollback)**, **Khóa mức dòng (Row-level Locking — ghi dòng này không khóa dòng khác)**, và **Khóa ngoại (`FOREIGN KEY`)**.
2. **`CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci`**:
   - `utf8mb4`: Mã hóa Unicode đầy đủ 4 byte/ký tự (hỗ trợ hoàn hảo tiếng Việt có dấu trong `message`, `detail`).
   - `utf8mb4_unicode_ci`: Quy tắc so sánh chuỗi theo chuẩn Unicode, đuôi `_ci` là *Case-Insensitive* (không phân biệt chữ hoa/thường khi tìm kiếm `username`).
3. **`PRIMARY KEY` & `AUTO_INCREMENT`**:
   - Mỗi bảng InnoDB được tổ chức vật lý trên ổ cứng dưới dạng cây **Clustered B+Tree sắp xếp theo `PRIMARY KEY`**, nên tra cứu theo khóa chính nhanh gần như tức thời $O(\log N)$.
   - `AUTO_INCREMENT`: MySQL tự động cấp số `1, 2, 3...` tăng dần không bao giờ trùng khi chèn bản ghi mới. Riêng bảng `nodes` có `PRIMARY KEY (node_id)` **không** dùng `AUTO_INCREMENT` vì `node_id` (`1, 2, 3...`) là định danh vật lý do firmware Node / Gateway quy định!
4. **`FOREIGN KEY (node_id) REFERENCES nodes (node_id) ON DELETE CASCADE`**:
   - **Toàn vẹn tham chiếu**: Không thể chèn một bản ghi `readings` hay `alerts` của `node_id = 99` nếu `node_id = 99` chưa tồn tại trong bảng cha `nodes`!
   - **`ON DELETE CASCADE`**: Nếu quản trị viên xóa `node_id = 5` khỏi bảng `nodes`, MySQL tự động dọn sạch toàn bộ `readings` và `alerts` con thuộc về `node_id = 5`, không bao giờ để lại dữ liệu "mồ côi" (orphan records).
5. **`UNIQUE` Constraint**:
   - Đặc biệt nhất là `CONSTRAINT uq_readings_node_boot_seq UNIQUE (node_id, boot_id, seq)` trên bảng `readings`: Trong truyền thông không dây (Zigbee + Wi-Fi HTTP), khi sóng yếu hoặc mất gói ACK, Gateway sẽ tự động gửi lại (retry) lô dữ liệu cũ. Nhờ khóa duy nhất kết hợp 3 cột `(node_id, boot_id, seq)`, MySQL **chặn tuyệt đối ở cấp phần cứng CSDL** không cho phép bất kỳ mẫu đo nào của cùng một node, trong cùng một lần khởi động (`boot_id`), cùng số thứ tự gói (`seq`) bị ghi đúp 2 lần!
6. **`INDEX` (Chỉ mục phụ B+Tree) & Chỉ mục giảm dần `DESC`**:
   - Nếu không có `INDEX`, khi chạy `SELECT * FROM readings WHERE node_id = 2 ORDER BY id DESC LIMIT 50` trên bảng 5 triệu dòng, MySQL phải đọc quét toàn bộ 5 triệu dòng (**Full Table Scan**) rồi đem ra sắp xếp tạm (**Filesort**) — mất hàng giây!
   - MySQL 8.0 hỗ trợ **Descending Index thật sự**: `INDEX ix_readings_node_id_id (node_id, id DESC)` sắp sẵn lá cây B+Tree theo từng `node_id` và bên trong mỗi `node_id` đã xếp sẵn `id` từ mới nhất lùi về cũ nhất! Khi phân trang lấy 50 dòng mới nhất (`WHERE node_id = 2 AND id < before_id ORDER BY id DESC LIMIT 50`), MySQL nhảy thẳng vào đúng vị trí trong cây B+Tree và đọc trượt 50 lá liên tiếp trong chưa đầy **1 mili-giây**!

---

## Phần 9: Giải Thích Từng Dòng `server/app/models.py` Đối Chiếu Trực Tiếp `server/sql/schema.sql`

> Lưu ý thú vị ở dòng 1 của `models.py`: Tệp `server/sql/schema.sql` được sinh tự động trực tiếp từ chính `server/app/models.py` (qua công cụ `tools/gen_schema.py`), nên **cấu trúc 9 bảng giữa Python ORM và MySQL 8.0 DDL khớp nhau 100% đến từng tên cột, kiểu dữ liệu và tên chỉ mục**! Dưới đây ta sẽ mổ xẻ từng cụm dòng của cả hai tệp song song.

### 9.1. Phần Khởi Đầu, Biến Kiểu Đa Hệ `DT3`, `BigPK` & Tùy Chọn MySQL (`models.py` dòng 1–35 & `schema.sql` dòng 1–13)

#### Mã nguồn `server/app/models.py` (dòng 1–35)

```python
"""Models SQLAlchemy 2.x — portable MySQL 8 / SQLite. sql/schema.sql được sinh từ file này (tools/gen_schema.py)."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

# DATETIME(3) trên MySQL; DateTime thường trên SQLite
DT3 = DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql")
# BIGINT AUTO_INCREMENT trên MySQL; INTEGER PK trên SQLite (để tự tăng)
BigPK = BigInteger().with_variant(Integer, "sqlite")

_MYSQL_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}
```

#### Đối chiếu `server/sql/schema.sql` (dòng 1–13)

```sql
-- ============================================================================
-- WSN Zigbee Multi-hop Temperature Monitoring System (ESP32-C6 / ESP32-H2)
-- MySQL 8.0 Schema — Khớp 100% với server/app/models.py (Idempotent DDL)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS wsn_zigbee
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE wsn_zigbee;

SET NAMES utf8mb4;
```

#### Giải thích từng dòng
- **`models.py` dòng 1–23**: Import các kiểu cột chuẩn của SQLAlchemy 2.0, riêng `mysql` từ `sqlalchemy.dialects` dùng để cấu hình đặc thù `DATETIME(fsp=3)` của MySQL. `Mapped` và `mapped_column` là cú pháp khai báo cột hiện đại của SQLAlchemy 2.0 kết hợp chặt với Type Hints. `Base` được lấy từ `.db`.
- **`models.py` dòng 26 (`DT3 = DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql")`)**:
  - Kỹ thuật **Dialect Variant** cực hay của SQLAlchemy: Mặc định trên các hệ CSDL khác (như SQLite) cột này là `DateTime()` chuẩn; nhưng hễ kết nối vào `"mysql"`, nó tự động biến hình thành `DATETIME(3)` (`fsp=3`)!
- **`models.py` dòng 28 (`BigPK = BigInteger().with_variant(Integer, "sqlite")`)**:
  - Trên MySQL 8.0, khóa chính các bảng lớn xuất ra là `BIGINT NOT NULL AUTO_INCREMENT`.
  - Tại sao trên SQLite phải dùng `.with_variant(Integer, "sqlite")`? Vì trong đặc tả của SQLite, một cột chỉ được tự động tăng (`AUTOINCREMENT` rowid alias) khi kiểu khai báo chính xác là chữ `INTEGER` (chứ nếu khai báo `BIGINT PRIMARY KEY` trên SQLite thì khi chèn bản ghi không truyền `id`, SQLite sẽ báo lỗi `NOT NULL constraint failed`!). Một dòng duy nhất giúp code chạy mượt trên cả MySQL 8.0 thật lẫn SQLite test!
- **`models.py` dòng 30–34 (`_MYSQL_OPTS`)**: Từ điển nội bộ cấu hình 3 thuộc tính đuôi của mọi lệnh `CREATE TABLE` trên MySQL (`ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci`), còn trên SQLite thì SQLAlchemy tự động phớt lờ các tùy chọn có tiền tố `mysql_`.
- **`schema.sql` dòng 6–12**:
  - `CREATE DATABASE IF NOT EXISTS wsn_zigbee CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;`: Tạo CSDL `wsn_zigbee` với tính chất **Idempotent DDL** (chạy lại file SQL này bao nhiêu lần cũng an toàn, nếu có rồi thì bỏ qua không báo lỗi, không làm mất dữ liệu cũ).
  - `USE wsn_zigbee;`: Chọn CSDL vừa tạo làm không gian làm việc hiện tại.
  - `SET NAMES utf8mb4;`: Thiết lập bộ mã hóa phiên kết nối client-server hiện tại sang `utf8mb4`.

---

### 9.2. Bảng 1: `Gateway` (`gateways`) — Quản Lý Trạng Thái Bo Mạch Thu Thập Trung Tâm ESP32-C6

#### Mã nguồn `models.py` (dòng 37–51) & `schema.sql` (dòng 41–55)

```python
# --- models.py (dòng 37–51) ---
class Gateway(Base):
    __tablename__ = "gateways"
    __table_args__ = (_MYSQL_OPTS,)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gw_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DT3)
    uptime_s: Mapped[Optional[int]] = mapped_column(BigInteger)
    wifi_rssi: Mapped[Optional[int]] = mapped_column(SmallInteger)
    pan_id: Mapped[Optional[int]] = mapped_column(Integer)
    channel: Mapped[Optional[int]] = mapped_column(SmallInteger)
    permit_join_s: Mapped[Optional[int]] = mapped_column(Integer)
    nodes_known: Mapped[Optional[int]] = mapped_column(Integer)
    gw_epoch_ok: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DT3, nullable=False)
```

```sql
-- --- schema.sql (dòng 41–55) ---
CREATE TABLE IF NOT EXISTS gateways (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	gw_id VARCHAR(64) NOT NULL, 
	last_seen_at DATETIME(3), 
	uptime_s BIGINT, 
	wifi_rssi SMALLINT, 
	pan_id INTEGER, 
	channel SMALLINT, 
	permit_join_s INTEGER, 
	nodes_known INTEGER, 
	gw_epoch_ok BOOL NOT NULL, 
	created_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (gw_id)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột
- `class Gateway(Base):` (dòng 37): Tên lớp `PascalCase` số ít (`Gateway`), ánh xạ tới bảng SQL tên số nhiều `__tablename__ = "gateways"` (dòng 38). `__table_args__ = (_MYSQL_OPTS,)` (dòng 39 — chú ý dấu phẩy tạo tuple 1 phần tử) gắn cấu hình InnoDB + utf8mb4.
- `id` (dòng 41 / SQL dòng 42, 53): Khóa chính nội bộ `INTEGER NOT NULL AUTO_INCREMENT`.
- `gw_id` (dòng 42 / SQL dòng 43, 54): Định danh chuỗi duy nhất của Gateway (ví dụ `"gw-esp32c6-01"` hoặc địa chỉ MAC), kiểu `VARCHAR(64) NOT NULL`, có ràng buộc `UNIQUE (gw_id)`.
- `last_seen_at` (dòng 43 / SQL dòng 44): Mốc giờ UTC (`DATETIME(3)`) lần gần nhất Gateway gọi lên `/api/v1/gw/sync`.
- `uptime_s` (dòng 44 / SQL dòng 45): Số giây Gateway đã chạy liên tục kể từ lần cấp điện gần nhất (`BIGINT`).
- `wifi_rssi` (dòng 45 / SQL dòng 46): Cường độ sóng Wi-Fi giữa ESP32-C6 và bộ phát Router Wi-Fi (đơn vị dBm, ví dụ `-55`, kiểu `SMALLINT`).
- `pan_id` (dòng 46 / SQL dòng 47): Mã mạng Zigbee PAN ID 16-bit (ví dụ `0x1A62` lưu dạng số nguyên `INTEGER`).
- `channel` (dòng 47 / SQL dòng 48): Kênh tần số vô tuyến IEEE 802.15.4 đang hoạt động (`11..26`, kiểu `SMALLINT`).
- `permit_join_s` (dòng 48 / SQL dòng 49): Số giây còn lại mà Coordinator đang mở cửa cho thiết bị Zigbee mới gia nhập mạng (`0` = đã khóa mạng).
- `nodes_known` (dòng 49 / SQL dòng 50): Tổng số nút cảm biến mà Gateway đang quản lý trong bảng thiết bị của nó.
- `gw_epoch_ok` (dòng 50 / SQL dòng 51): Cờ `BOOL NOT NULL` (mặc định `True` trên ORM). Bằng `False` nếu đồng hồ nội bộ trên ESP32-C6 chưa lấy được giờ chuẩn SNTP (gửi timestamp < năm 2020), để Dashboard cảnh báo trạng thái đồng hồ Gateway.
- `created_at` (dòng 51 / SQL dòng 52): Thời điểm Gateway lần đầu tiên xuất hiện trên Server (`DATETIME(3) NOT NULL`).

---

### 9.3. Bảng 2: `Node` (`nodes`) — Ảnh Chụp Trạng Thái Hiện Tại Của Từng Nút Cảm Biến Zigbee

Bảng `nodes` đóng vai trò là **"Bảng trạng thái tức thời (Current State Snapshot)"**: mỗi nút phần cứng ESP32-H2 chỉ có **đúng 1 dòng** trong bảng này, luôn lưu nhiệt độ mới nhất, cha định tuyến hiện tại, số bước nhảy `hops` và cấu hình hiện hành để Dashboard tải trang Tổng quan siêu nhanh mà không cần quét bảng lịch sử `readings` hàng triệu dòng!

#### Mã nguồn `models.py` (dòng 54–83) & `schema.sql` (dòng 57–84)

```python
# --- models.py (dòng 54–83) ---
class Node(Base):
    __tablename__ = "nodes"
    __table_args__ = (_MYSQL_OPTS,)

    node_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ieee: Mapped[Optional[str]] = mapped_column(String(32))
    short_addr: Mapped[Optional[int]] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(16), default="leaf", nullable=False)
    parent_short: Mapped[Optional[int]] = mapped_column(Integer)
    parent_node_id: Mapped[Optional[int]] = mapped_column(Integer)  # 0 = gateway, NULL = chưa biết
    hops: Mapped[Optional[int]] = mapped_column(SmallInteger)
    lqi: Mapped[Optional[int]] = mapped_column(SmallInteger)
    rssi: Mapped[Optional[int]] = mapped_column(SmallInteger)
    online: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DT3)  # giờ server khi có dữ liệu mới
    gw_last_seen_ms: Mapped[Optional[int]] = mapped_column(BigInteger)  # last_seen_ms gateway báo
    offline_since: Mapped[Optional[datetime]] = mapped_column(DT3)
    period_s: Mapped[Optional[int]] = mapped_column(Integer)  # period_s trong reading
    report_period_s: Mapped[Optional[int]] = mapped_column(Integer)
    sample_period_s: Mapped[Optional[int]] = mapped_column(Integer)
    alert_high_c: Mapped[Optional[float]] = mapped_column(Float)
    alert_low_c: Mapped[Optional[float]] = mapped_column(Float)
    fw: Mapped[Optional[str]] = mapped_column(String(32))
    last_temp_c: Mapped[Optional[float]] = mapped_column(Float)
    last_flags: Mapped[Optional[int]] = mapped_column(Integer)
    last_reading_id: Mapped[Optional[int]] = mapped_column(BigPK)
    last_reading_at: Mapped[Optional[datetime]] = mapped_column(DT3)
    created_at: Mapped[datetime] = mapped_column(DT3, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DT3, nullable=False)
```

```sql
-- --- schema.sql (dòng 57–84) ---
CREATE TABLE IF NOT EXISTS nodes (
	node_id INTEGER NOT NULL, 
	ieee VARCHAR(32), 
	short_addr INTEGER, 
	`role` VARCHAR(16) NOT NULL, 
	parent_short INTEGER, 
	parent_node_id INTEGER, 
	hops SMALLINT, 
	lqi SMALLINT, 
	rssi SMALLINT, 
	online BOOL NOT NULL, 
	last_seen_at DATETIME(3), 
	gw_last_seen_ms BIGINT, 
	offline_since DATETIME(3), 
	period_s INTEGER, 
	report_period_s INTEGER, 
	sample_period_s INTEGER, 
	alert_high_c FLOAT, 
	alert_low_c FLOAT, 
	fw VARCHAR(32), 
	last_temp_c FLOAT, 
	last_flags INTEGER, 
	last_reading_id BIGINT, 
	last_reading_at DATETIME(3), 
	created_at DATETIME(3) NOT NULL, 
	updated_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (node_id)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột
- `node_id` (dòng 58 / SQL dòng 58, 83): Khóa chính `INTEGER NOT NULL` với **`autoincrement=False`** vì mã nút logic (`1, 2, 3...`) do hệ thống phần cứng gắn cố định.
- `ieee` (dòng 59 / SQL dòng 59): Địa chỉ phần cứng MAC IEEE 64-bit duy nhất toàn cầu của chip Zigbee (ví dụ `"0x404cca400001a2b3"`, kiểu `VARCHAR(32)`).
- `short_addr` (dòng 60 / SQL dòng 60): Địa chỉ mạng ngắn 16-bit do Zigbee Coordinator cấp động khi gia nhập mạng (ví dụ `0x1234` lưu dạng `INTEGER`).
- `role` (dòng 61 / SQL dòng 61): Vai trò trong topo mạng Zigbee: `"leaf"` (nút đầu cuối / End Device, mặc định) hoặc `"relay"` (nút chuyển tiếp đa chặng / Zigbee Router).
  > **Chi tiết SQL đắt giá ở dòng 61 của `schema.sql`**: Tại sao tên cột `` `role` `` lại được bọc trong cặp dấu huyền (backtick)? Vì trong **MySQL 8.0**, chữ `ROLE` đã trở thành từ khóa SQL (dùng cho tính năng phân quyền `CREATE ROLE`). Bọc `` `role` `` giúp MySQL hiểu rõ đây là **tên cột** chứ không phải lệnh hệ thống!
- `parent_short` & `parent_node_id` (dòng 62–63 / SQL dòng 62–63):
  - `parent_short`: Địa chỉ ngắn 16-bit của nút cha trực tiếp mà node này gửi sóng tới (`0x0000` nếu nối thẳng về Coordinator/Gateway).
  - `parent_node_id`: Đã được Server phân giải từ `parent_short` sang `node_id` của nút Relay cha (`0` nghĩa là nối trực tiếp về Gateway, `NULL` nghĩa là chưa xác định được cha) — giúp trang vẽ sơ đồ cây **Topology** dựng đồ thị ngay lập tức!
- `hops`, `lqi`, `rssi` (dòng 64–66 / SQL dòng 64–66): Số bước nhảy truyền đa chặng (`hops = 1` là 1-hop trực tiếp, `hops = 2` là đi qua 1 Relay...), chỉ số chất lượng liên kết `lqi` (`0..255`) và cường độ tín hiệu thu `rssi` (dBm) — cả 3 dùng `SMALLINT`.
- `online`, `last_seen_at`, `gw_last_seen_ms`, `offline_since` (dòng 67–70 / SQL dòng 67–70):
  - `online`: Đang trực tuyến (`True`) hay mất kết nối (`False`).
  - `last_seen_at`: Thời điểm đồng hồ Server gần nhất nhận được tin tức mới từ node này (dùng để Watchdog đối chiếu tính timeout).
  - `gw_last_seen_ms`: Giá trị mili-giây cuối cùng mà Gateway báo nhìn thấy node (Server dùng cột này so sánh xem trong bản tin snapshot `nodes[]` kế tiếp Gateway có thực sự vừa nghe thấy gói mới từ node hay chỉ gửi lại thông tin cũ!).
  - `offline_since`: Thời điểm bắt đầu rớt mạng (bằng `None` khi node đang `online=True`).
- `period_s`, `report_period_s`, `sample_period_s`, `alert_high_c`, `alert_low_c`, `fw` (dòng 71–76 / SQL dòng 71–76): Các thông số cấu hình mà node đang chạy: chu kỳ gửi thực tế trong gói reading (`period_s`), chu kỳ báo cáo (`report_period_s`), chu kỳ đo cảm biến (`sample_period_s`), ngưỡng cảnh báo cài dưới firmware (`alert_high_c`, `alert_low_c`), và phiên bản firmware (`fw`, ví dụ `"1.0.2"`).
- `last_temp_c`, `last_flags`, `last_reading_id`, `last_reading_at` (dòng 77–80 / SQL dòng 77–80): Bản sao đệm (denormalized cache) của mẫu đo nhiệt độ mới nhất (`last_temp_c`), cờ bitmask mới nhất (`last_flags`), ID bản ghi `readings` mới nhất (`BigPK` $\rightarrow$ `BIGINT`), và thời điểm đo mới nhất (`last_reading_at`).
- `created_at`, `updated_at` (dòng 81–82 / SQL dòng 81–82): Thời điểm tạo mới và cập nhật dòng trạng thái node.

---

### 9.4. Bảng 3: `Reading` (`readings`) — Chuỗi Thời Gian Lịch Sử Nhiệt Độ & Vô Tuyến Đa Chặng

Đây là bảng lớn nhất và quan trọng nhất của toàn hệ thống, lưu trữ toàn bộ lịch sử đo đạc theo thời gian thực.

#### Mã nguồn `models.py` (dòng 85–114) & `schema.sql` (dòng 143–165)

```python
# --- models.py (dòng 85–114) ---
class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (
        UniqueConstraint("node_id", "boot_id", "seq", name="uq_readings_node_boot_seq"),
        _MYSQL_OPTS,
    )

    id: Mapped[int] = mapped_column(BigPK, primary_key=True, autoincrement=True)
    node_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("nodes.node_id", ondelete="CASCADE"), nullable=False
    )
    boot_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gw_rx_at: Mapped[datetime] = mapped_column(DT3, nullable=False)  # UTC
    node_uptime_ms: Mapped[Optional[int]] = mapped_column(BigInteger)
    temp_c: Mapped[Optional[float]] = mapped_column(Float)
    flags: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    retry: Mapped[Optional[int]] = mapped_column(SmallInteger)
    period_s: Mapped[Optional[int]] = mapped_column(Integer)
    hops: Mapped[Optional[int]] = mapped_column(SmallInteger)
    parent_short: Mapped[Optional[int]] = mapped_column(Integer)
    rssi: Mapped[Optional[int]] = mapped_column(SmallInteger)
    lqi: Mapped[Optional[int]] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(DT3, nullable=False)  # giờ server khi lưu


Index("ix_readings_node_id_id", Reading.node_id, Reading.id.desc())
Index("ix_readings_node_rx", Reading.node_id, Reading.gw_rx_at)
Index("ix_readings_rx", Reading.gw_rx_at)
```

```sql
-- --- schema.sql (dòng 143–165) ---
CREATE TABLE IF NOT EXISTS readings (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	node_id INTEGER NOT NULL, 
	boot_id BIGINT NOT NULL, 
	seq BIGINT NOT NULL, 
	gw_rx_at DATETIME(3) NOT NULL, 
	node_uptime_ms BIGINT, 
	temp_c FLOAT, 
	flags INTEGER NOT NULL, 
	retry SMALLINT, 
	period_s INTEGER, 
	hops SMALLINT, 
	parent_short INTEGER, 
	rssi SMALLINT, 
	lqi SMALLINT, 
	created_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_readings_node_boot_seq UNIQUE (node_id, boot_id, seq), 
	FOREIGN KEY(node_id) REFERENCES nodes (node_id) ON DELETE CASCADE, 
	INDEX ix_readings_node_id_id (node_id, id DESC), 
	INDEX ix_readings_node_rx (node_id, gw_rx_at), 
	INDEX ix_readings_rx (gw_rx_at)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột, ràng buộc và 3 chỉ mục tối ưu
- `__table_args__` (dòng 87–90 / SQL dòng 160): Khai báo `UniqueConstraint("node_id", "boot_id", "seq", name="uq_readings_node_boot_seq")`.
  - Tại sao phải có cả **`boot_id`** bên cạnh `node_id` và `seq`? Giả sử Node 1 gửi các gói `seq = 1, 2, 3... 100`, sau đó bị rút điện khởi động lại! Khi khởi động lại, biến đếm `seq` trong RAM của ESP32-H2 quay về đếm lại từ `1`! Nếu chỉ đặt `UNIQUE(node_id, seq)` thì gói `seq = 1` của lần bật nguồn mới sẽ bị tưởng nhầm là trùng với gói `seq = 1` hôm qua và bị vứt bỏ! Nhờ firmware tăng số lần khởi động `boot_id` lưu trong bộ nhớ Flash NVS (hoặc sinh mã phiên khởi động mới), bộ ba `(node_id, boot_id, seq)` định danh **duy nhất tuyệt đối** mọi mẫu đo suốt vòng đời thiết bị, vừa chống trùng lặp gói retry, vừa giúp thuật toán `stats.py` tính tỷ lệ giao gói thành công **PDR (Packet Delivery Ratio)** chính xác theo từng phiên khởi động!
- `id` (dòng 92 / SQL dòng 144): Khóa chính `BigPK` (`BIGINT AUTO_INCREMENT`).
- `node_id` (dòng 93–95 / SQL dòng 145, 161): Khóa ngoại trỏ lên `nodes.node_id` với `ondelete="CASCADE"`. Trong `schema.sql`, bảng `nodes` được đặt ở dòng 57 **trước** bảng `readings` (dòng 143) chính là để MySQL tạo bảng cha trước rồi mới tạo khóa ngoại ở bảng con!
- `boot_id` & `seq` (dòng 96–97 / SQL dòng 146–147): Số hiệu lần khởi động và số thứ tự gói tin tăng dần (`BIGINT NOT NULL`).
- `gw_rx_at` vs `created_at` (dòng 98 & 108 / SQL dòng 148 & 158):
  - `gw_rx_at`: Thời điểm thực sự **Gateway thu được gói sóng Zigbee** từ Node.
  - `created_at`: Thời điểm **Server lưu bản ghi vào MySQL**. Nếu Wi-Fi giữa Gateway và Server bị đứt 2 phút, Gateway lưu tạm các gói vào bộ đệm RAM/Flash rồi 2 phút sau mới đẩy lên `/sync`: khi đó `gw_rx_at` vẫn giữ nguyên giờ đo thật cách đây 2 phút để vẽ biểu đồ không bị méo, còn `created_at` ghi nhận giờ thực tế vào DB!
- `node_uptime_ms` (dòng 99 / SQL dòng 149): Thời gian hoạt động của Node tại lúc gửi gói (ms).
- `temp_c` (dòng 100 / SQL dòng 150): Giá trị nhiệt độ (°C, kiểu `FLOAT`). Cho phép `Optional[float]` (`NULL`) vì nếu cảm biến hỏng dây I2C (`FLAG_SENSOR_ERR`), node vẫn gửi gói báo lỗi trạng thái về với `temp_c = None`!
- `flags`, `retry`, `period_s`, `hops`, `parent_short`, `rssi`, `lqi` (dòng 101–107 / SQL dòng 151–157): Lưu lại toàn bộ thông số đường truyền vô tuyến tại đúng khoảnh khắc gói tin đó được gửi đi, phục vụ phân tích chất lượng mạng đa chặng theo thời gian.
- **3 Chỉ mục chiến lược (dòng 111–113 / SQL dòng 162–164)**:
  1. `ix_readings_node_id_id (node_id, id DESC)`: Tăng tốc phân trang con trỏ (`Cursor Pagination: WHERE node_id = ? AND id < ? ORDER BY id DESC LIMIT ?`) cho bảng lịch sử chi tiết từng node.
  2. `ix_readings_node_rx (node_id, gw_rx_at)`: Tăng tốc truy vấn vẽ biểu đồ nhiệt độ theo khoảng thời gian của 1 node (`WHERE node_id = ? AND gw_rx_at BETWEEN ? AND ? ORDER BY gw_rx_at`) và tính PDR trong `stats.py`.
  3. `ix_readings_rx (gw_rx_at)`: Tăng tốc truy vấn lọc dữ liệu toàn mạng theo khoảng thời gian (ví dụ khi xuất báo cáo CSV/Excel cho tất cả các node từ ngày A đến ngày B).

---

### 9.5. Bảng 4: `Alert` (`alerts`) — Quản Lý Vòng Đời Cảnh Báo (`open` $\rightarrow$ `acked` $\rightarrow$ `closed`)

#### Mã nguồn `models.py` (dòng 116–139) & `schema.sql` (dòng 123–141)

```python
# --- models.py (dòng 116–139) ---
class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (_MYSQL_OPTS,)

    id: Mapped[int] = mapped_column(BigPK, primary_key=True, autoincrement=True)
    node_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("nodes.node_id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(24), nullable=False)
    severity: Mapped[str] = mapped_column(String(12), nullable=False)  # info|warning|high|critical
    state: Mapped[str] = mapped_column(String(8), default="open", nullable=False)  # open|closed
    message: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    value: Mapped[Optional[float]] = mapped_column(Float)
    threshold: Mapped[Optional[float]] = mapped_column(Float)
    opened_at: Mapped[datetime] = mapped_column(DT3, nullable=False)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DT3)
    acked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acked_by: Mapped[Optional[str]] = mapped_column(String(64))
    acked_at: Mapped[Optional[datetime]] = mapped_column(DT3)


Index("ix_alerts_state_id", Alert.state, Alert.id.desc())
Index("ix_alerts_node_type_state", Alert.node_id, Alert.type, Alert.state)
```

```sql
-- --- schema.sql (dòng 123–141) ---
CREATE TABLE IF NOT EXISTS alerts (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	node_id INTEGER NOT NULL, 
	type VARCHAR(24) NOT NULL, 
	severity VARCHAR(12) NOT NULL, 
	state VARCHAR(8) NOT NULL, 
	message VARCHAR(255) NOT NULL, 
	value FLOAT, 
	threshold FLOAT, 
	opened_at DATETIME(3) NOT NULL, 
	closed_at DATETIME(3), 
	acked BOOL NOT NULL, 
	acked_by VARCHAR(64), 
	acked_at DATETIME(3), 
	PRIMARY KEY (id), 
	FOREIGN KEY(node_id) REFERENCES nodes (node_id) ON DELETE CASCADE, 
	INDEX ix_alerts_node_type_state (node_id, type, state), 
	INDEX ix_alerts_state_id (state, id DESC)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột & 2 chỉ mục
- `id` & `node_id` (dòng 120–123): Khóa chính `BIGINT` và khóa ngoại tham chiếu `nodes.node_id` (`ON DELETE CASCADE`).
- `type` (dòng 124): Một trong 6 loại thuộc `ALERT_TYPES` (`temp_high`, `temp_low`, `node_offline`, `relay_lost`, `hw_alert`, `sensor_err`).
- `severity` (dòng 125): Mức độ nghiêm trọng (`info`, `warning`, `high`, `critical`) để giao diện Web tô màu huy hiệu (xanh / vàng / cam / đỏ nhấp nháy).
- `state` (dòng 126): Trạng thái vòng đời cảnh báo: `"open"` (sự cố đang diễn ra) hoặc `"closed"` (sự cố đã tự hồi phục, ví dụ nhiệt độ đã hạ xuống qua ngưỡng Hysteresis hoặc node đã online trở lại).
- `message`, `value`, `threshold` (dòng 127–129): Nội dung mô tả tiếng Việt/Anh dễ đọc (`VARCHAR(255)`), giá trị thực đo lúc vi phạm (`value`, ví dụ `36.8°C`), và ngưỡng bị vi phạm (`threshold`, ví dụ `35.0°C`).
- `opened_at`, `closed_at` (dòng 130–131): Thời điểm sự cố bắt đầu phát sinh và thời điểm sự cố kết thúc (`closed_at` là `NULL` chừng nào cảnh báo còn đang `"open"`).
- `acked`, `acked_by`, `acked_at` (dòng 132–134): Cơ chế **Xác nhận đã tiếp nhận xử lý (Acknowledge)** trong công nghiệp giám sát SCADA/IoT: khi chuông cảnh báo kêu, trực ca Admin bấm nút "Xác nhận (ACK)" để ghi nhận `acked=True`, lưu tên tài khoản `acked_by="admin"` và giờ xác nhận `acked_at`.
- **2 Chỉ mục tối ưu (dòng 137–138 / SQL dòng 139–140)**:
  - `ix_alerts_state_id (state, id DESC)`: Phục vụ Dashboard lọc danh sách cảnh báo đang mở (`WHERE state = 'open' ORDER BY id DESC`).
  - `ix_alerts_node_type_state (node_id, type, state)`: Phục vụ `alert_engine.py` tra cứu cực nhanh xem Node X hiện đã có cảnh báo loại Y nào đang `'open'` chưa (`WHERE node_id = X AND type = Y AND state = 'open'`) để không tạo trùng 2 cảnh báo mở cùng lúc!

---

### 9.6. Bảng 5: `Event` (`events`) — Nhật Ký Sự Kiện Mạng & Hệ Thống

#### Mã nguồn `models.py` (dòng 141–155) & `schema.sql` (dòng 29–39)

```python
# --- models.py (dòng 141–155) ---
class Event(Base):
    __tablename__ = "events"
    __table_args__ = (_MYSQL_OPTS,)

    id: Mapped[int] = mapped_column(BigPK, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DT3, nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    node_id: Mapped[Optional[int]] = mapped_column(Integer)
    detail: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="gateway", nullable=False)  # gateway|server


Index("ix_events_ts", Event.ts)
Index("ix_events_node_ts", Event.node_id, Event.ts)
```

```sql
-- --- schema.sql (dòng 29–39) ---
CREATE TABLE IF NOT EXISTS events (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	ts DATETIME(3) NOT NULL, 
	type VARCHAR(32) NOT NULL, 
	node_id INTEGER, 
	detail VARCHAR(255) NOT NULL, 
	source VARCHAR(16) NOT NULL, 
	PRIMARY KEY (id), 
	INDEX ix_events_node_ts (node_id, ts), 
	INDEX ix_events_ts (ts)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột & chỉ mục
- `id` (dòng 145): Khóa chính `BIGINT AUTO_INCREMENT`.
- `ts` (dòng 146): Viết tắt của *Timestamp* (`DATETIME(3) NOT NULL`) — thời điểm diễn ra sự kiện.
- `type` (dòng 147): Loại sự kiện (nằm trong `EVENT_TYPES` như `gw_boot`, `node_joined`, `route_changed`, `permit_join`...).
- `node_id` (dòng 148): Cho phép `NULL` (`Optional[int]`) và **cố ý không ràng khóa ngoại cứng** vì nhiều sự kiện thuộc về cấp độ toàn Gateway (như `gw_boot`, `wifi_reconnect`, `permit_join` không gắn với `node_id` nào, hoặc sự kiện từ một node vừa mới lóe lên chưa kịp tạo hồ sơ).
- `detail` (dòng 149): Mô tả chi tiết sự kiện (ví dụ `"parent 0x0000 -> 0x1234 (hops=2)"`).
- `source` (dòng 150): Nguồn phát sinh sự kiện: `"gateway"` (do ESP32-C6 gửi lên trong mảng `events[]` của gói `/sync`) hoặc `"server"` (do chính Backend Python phát hiện và tự ghi, như Watchdog phát hiện `node_offline` hay phát hiện đổi đường đi `route_changed`).
- **2 Chỉ mục** `ix_events_ts (ts)` và `ix_events_node_ts (node_id, ts)` (dòng 153–154 / SQL dòng 37–38): Tăng tốc lọc dòng thời gian sự kiện toàn hệ thống hoặc theo từng node.

---

### 9.7. Bảng 6: `Ping` (`pings`) — Kết Quả Đo Độ Trễ Khứ Hồi RTT Đa Chặng

#### Mã nguồn `models.py` (dòng 157–173) & `schema.sql` (dòng 86–98)

```python
# --- models.py (dòng 157–173) ---
class Ping(Base):
    __tablename__ = "pings"
    __table_args__ = (_MYSQL_OPTS,)

    id: Mapped[int] = mapped_column(BigPK, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DT3, nullable=False)
    node_id: Mapped[int] = mapped_column(Integer, nullable=False)
    token: Mapped[Optional[int]] = mapped_column(BigInteger)
    rtt_ms: Mapped[Optional[float]] = mapped_column(Float)
    aps_ack_ms: Mapped[Optional[float]] = mapped_column(Float)
    hops: Mapped[Optional[int]] = mapped_column(SmallInteger)
    ok: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


Index("ix_pings_node_ts", Ping.node_id, Ping.ts)
Index("ix_pings_ts", Ping.ts)
```

```sql
-- --- schema.sql (dòng 86–98) ---
CREATE TABLE IF NOT EXISTS pings (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	ts DATETIME(3) NOT NULL, 
	node_id INTEGER NOT NULL, 
	token BIGINT, 
	rtt_ms FLOAT, 
	aps_ack_ms FLOAT, 
	hops SMALLINT, 
	ok BOOL NOT NULL, 
	PRIMARY KEY (id), 
	INDEX ix_pings_node_ts (node_id, ts), 
	INDEX ix_pings_ts (ts)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột & chỉ mục
- `id`, `ts`, `node_id` (dòng 161–163): Khóa chính `BIGINT`, thời điểm đo `DATETIME(3)`, và mã nút đích được ping.
- `token` (dòng 164): Mã số đối chiếu gói ping (`BIGINT`, tương ứng `uint32_t` trên firmware) để Gateway ghép đúng gói Pong trả về với gói Ping đã phát đi.
- `rtt_ms` & `aps_ack_ms` (dòng 165–166):
  - `rtt_ms`: **Round-Trip Time** ở tầng ứng dụng (từ lúc Gateway bắn gói Ping qua Zigbee tới Node đến khi nhận được gói phản hồi Pong từ Node quay về, tính bằng mili-giây `FLOAT`).
  - `aps_ack_ms`: Thời gian nhận xác nhận tầng giao vận Zigbee APS ACK (ms).
- `hops` (dòng 167): Số chặng đường truyền tại thời điểm ping (giúp so sánh thực nghiệm độ trễ 1-hop trực tiếp vs 2-hop qua Relay trong báo cáo đồ án!).
- `ok` (dòng 168): `True` nếu nhận được phản hồi thành công, `False` nếu ping bị mất gói / hết thời gian chờ.
- **2 Chỉ mục** `ix_pings_node_ts (node_id, ts)` và `ix_pings_ts (ts)` (dòng 171–172 / SQL dòng 96–97): Phục vụ module `stats.py` gom mẫu tính phân vị độ trễ trung vị `p50` và `p95` cho từng node trong cửa sổ thời gian!

---

### 9.8. Bảng 7: `Command` (`commands`) — Hàng Đợi Lệnh Điều Khiển Chiều Xuống (Downlink Queue)

Vì ESP32-C6 Gateway nằm sau lớp mạng Wi-Fi NAT nội bộ (Server không thể chủ động mở kết nối ngược vào IP của ESP32), hệ thống dùng mô hình **Piggyback Command Queue**: Admin tạo lệnh lưu vào bảng `commands` với `status="pending"`; ngay lần kế tiếp Gateway gọi `/api/v1/gw/sync`, Server tiện chuyến đính kèm danh sách lệnh đang chờ vào phần trả lời JSON để Gateway mang về thực thi rồi báo kết quả `cmd_acks` ở lần sync sau!

#### Mã nguồn `models.py` (dòng 175–192) & `schema.sql` (dòng 14–27)

```python
# --- models.py (dòng 175–192) ---
class Command(Base):
    __tablename__ = "commands"
    __table_args__ = (_MYSQL_OPTS,)

    id: Mapped[int] = mapped_column(BigPK, primary_key=True, autoincrement=True)  # = cmd_id
    type: Mapped[str] = mapped_column(String(24), nullable=False)
    node_id: Mapped[Optional[int]] = mapped_column(Integer)
    params: Mapped[Optional[Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10), default="pending", nullable=False)
    detail: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DT3, nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DT3)
    acked_at: Mapped[Optional[datetime]] = mapped_column(DT3)


Index("ix_commands_status", Command.status, Command.id)
```

```sql
-- --- schema.sql (dòng 14–27) ---
CREATE TABLE IF NOT EXISTS commands (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	type VARCHAR(24) NOT NULL, 
	node_id INTEGER, 
	params JSON, 
	status VARCHAR(10) NOT NULL, 
	detail VARCHAR(255) NOT NULL, 
	created_by VARCHAR(64), 
	created_at DATETIME(3) NOT NULL, 
	sent_at DATETIME(3), 
	acked_at DATETIME(3), 
	PRIMARY KEY (id), 
	INDEX ix_commands_status (status, id)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột & chỉ mục
- `id` (dòng 179 / SQL dòng 15): Khóa chính `BIGINT`, đồng thời chính là mã định danh lệnh `cmd_id` gửi xuống cho Gateway đối chiếu khi trả kết quả ACK.
- `type` (dòng 180 / SQL dòng 16): Loại lệnh thuộc `CMD_TYPES` (`set_config`, `ping`, `permit_join`, `identify`).
- `node_id` (dòng 181 / SQL dòng 17): Nút đích nhận lệnh; bằng `None` (`NULL`) đối với lệnh cấp toàn mạng như `permit_join` (hoặc mở trên Coordinator).
- `params` (dòng 182 / SQL dòng 18): Kiểu **`JSON`** (`Mapped[Optional[Any]]`). Khi lưu một `dict` Python như `{"report_period_s": 10, "high_c": 36.0}`, SQLAlchemy tự tuần tự hóa vào cột `JSON` của MySQL 8.0 và khi đọc ra lại tự giải mã thành `dict` Python nguyên vẹn!
- `status` (dòng 183 / SQL dòng 19): Trạng thái máy hữu hạn (State Machine) của lệnh: `"pending"` (mới tạo, chờ Gateway lấy) $\rightarrow$ `"sent"` (đã giao trong phản hồi `/sync`, chờ Gateway/Node thực thi) $\rightarrow$ `"ok"` / `"fail"` / `"timeout"`.
- `detail`, `created_by` (dòng 184–185 / SQL dòng 20–21): Thông tin kết quả phản hồi từ Gateway (ví dụ `"rtt=24.5ms"`) và tên Admin đã phát lệnh.
- `created_at`, `sent_at`, `acked_at` (dòng 186–188 / SQL dòng 22–24): 3 mốc dấu vết thời gian trọn vòng đời lệnh: lúc bấm tạo trên Web $\rightarrow$ lúc giao xuống Gateway $\rightarrow$ lúc nhận xác nhận hoàn tất.
- **Chỉ mục `ix_commands_status (status, id)`** (dòng 191 / SQL dòng 26): Mỗi lần Gateway gọi `/sync` (vài giây/lần), Server đều chạy câu truy vấn lấy các lệnh `WHERE status = 'pending' ORDER BY id ASC` (FIFO — lệnh nào tạo trước gửi trước) và quét các lệnh `'sent'` quá hạn. Chỉ mục ghép `(status, id)` giúp thao tác này luôn đạt tốc độ tức thời kể cả khi bảng lịch sử lệnh có hàng trăm nghìn dòng `ok` cũ!

---

### 9.9. Bảng 8: `Threshold` (`thresholds`) — Cấu Hình Ngưỡng Nhiệt Độ Chung & Riêng Từng Node

#### Mã nguồn `models.py` (dòng 194–204) & `schema.sql` (dòng 100–109)

```python
# --- models.py (dòng 194–204) ---
class Threshold(Base):
    __tablename__ = "thresholds"
    __table_args__ = (_MYSQL_OPTS,)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    node_id: Mapped[Optional[int]] = mapped_column(Integer, unique=True)  # NULL = mặc định chung
    high_c: Mapped[float] = mapped_column(Float, nullable=False)
    low_c: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DT3, nullable=False)
    updated_by: Mapped[Optional[str]] = mapped_column(String(64))
```

```sql
-- --- schema.sql (dòng 100–109) ---
CREATE TABLE IF NOT EXISTS thresholds (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	node_id INTEGER, 
	high_c FLOAT NOT NULL, 
	low_c FLOAT NOT NULL, 
	updated_at DATETIME(3) NOT NULL, 
	updated_by VARCHAR(64), 
	PRIMARY KEY (id), 
	UNIQUE (node_id)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột & cơ chế kế thừa ngưỡng (Override Pattern)
- `id` (dòng 198 / SQL dòng 101): Khóa chính `INTEGER AUTO_INCREMENT`.
- `node_id` (dòng 199 / SQL dòng 102, 108): Cột `INTEGER` cho phép `NULL` và có ràng buộc `UNIQUE (node_id)`.
  - Thiết kế cực kỳ gọn gàng: Bản ghi có **`node_id IS NULL`** đóng vai trò là **ngưỡng mặc định toàn cục (Global Default Threshold)** cho mọi node trong nhà kho/phòng máy (ví dụ `10.0°C .. 35.0°C`).
  - Nếu riêng Node số 3 đặt trong tủ lạnh bảo quản vắc-xin cần ngưỡng riêng (`2.0°C .. 8.0°C`), Admin tạo thêm 1 dòng `node_id = 3`. Nhờ `UNIQUE (node_id)`, mỗi node cụ thể chỉ có tối đa 1 cấu hình ghi đè duy nhất. Khi kiểm tra cảnh báo cho Node $X$, hệ thống ưu tiên tìm dòng `node_id = X`; nếu không có thì tự rơi về dùng dòng `node_id IS NULL`!
- `high_c`, `low_c` (dòng 200–201 / SQL dòng 103–104): Ngưỡng trên và ngưỡng dưới (°C, `FLOAT NOT NULL`).
- `updated_at`, `updated_by` (dòng 202–203 / SQL dòng 105–106): Thời điểm sửa ngưỡng gần nhất và tài khoản Admin thực hiện.

---

### 9.10. Bảng 9: `User` (`users`) — Tài Khoản Đăng Nhập & Phân Quyền Dashboard

#### Mã nguồn `models.py` (dòng 206–216) & `schema.sql` (dòng 111–121)

```python
# --- models.py (dòng 206–216) ---
class User(Base):
    __tablename__ = "users"
    __table_args__ = (_MYSQL_OPTS,)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(10), nullable=False)  # admin|viewer
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DT3, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DT3)
```

```sql
-- --- schema.sql (dòng 111–121) ---
CREATE TABLE IF NOT EXISTS users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	username VARCHAR(64) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	`role` VARCHAR(10) NOT NULL, 
	active BOOL NOT NULL, 
	created_at DATETIME(3) NOT NULL, 
	last_login_at DATETIME(3), 
	PRIMARY KEY (id), 
	UNIQUE (username)
) ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;
```

#### Giải thích từng dòng cột
- `id` (dòng 210 / SQL dòng 112): Khóa chính `INTEGER AUTO_INCREMENT`.
- `username` (dòng 211 / SQL dòng 113, 120): Tên đăng nhập duy nhất (`VARCHAR(64) NOT NULL`, `UNIQUE (username)`).
- `password_hash` (dòng 212 / SQL dòng 114): Chuỗi băm mật khẩu một chiều có muối (Salted Hash `pbkdf2_sha256$...` dài dưới 255 ký tự, sẽ học chi tiết ở Bài 02). **Tuyệt đối không bao giờ lưu mật khẩu dạng văn bản thuần (plaintext) vào Database!**
- `role` (dòng 213 / SQL dòng 115): Quyền hạn người dùng (`"admin"` hoặc `"viewer"`). Giống bảng `nodes`, trong `schema.sql` tên cột được bọc dấu backtick `` `role` `` để tránh trùng từ khóa MySQL 8.0.
- `active` (dòng 214 / SQL dòng 116): Cờ kích hoạt tài khoản (`BOOL NOT NULL`, mặc định `True`). Khi muốn khóa một nhân viên nghỉ việc mà vẫn giữ lại lịch sử `acked_by` / `created_by` của họ, chỉ cần đổi `active = False` thay vì xóa bản ghi!
- `created_at`, `last_login_at` (dòng 215–216 / SQL dòng 117–118): Thời điểm tạo tài khoản và lần đăng nhập thành công gần nhất (`NULL` nếu chưa từng đăng nhập).

---

## Sơ Đồ Tổng Quan Quan Hệ Thực Thể (ERD) Của 9 Bảng MySQL 8.0

```mermaid
erDiagram
    NODES ||--o{ READINGS : "1 node có nhiều mẫu đo (ON DELETE CASCADE)"
    NODES ||--o{ ALERTS : "1 node có nhiều cảnh báo (ON DELETE CASCADE)"
    NODES ||--o| THRESHOLDS : "ngưỡng riêng theo node_id (NULL = mặc định)"
    NODES ||--o{ PINGS : "đo RTT theo node_id"
    NODES ||--o{ EVENTS : "nhật ký mạng theo node_id (hoặc NULL)"
    NODES ||--o{ COMMANDS : "lệnh downlink theo node_id (hoặc NULL)"

    GATEWAYS {
        int id PK
        varchar gw_id UK
        datetime3 last_seen_at
        bigint uptime_s
        smallint wifi_rssi
        int pan_id
        smallint channel
        bool gw_epoch_ok
    }
    NODES {
        int node_id PK
        varchar ieee
        int short_addr
        varchar role
        int parent_short
        int parent_node_id
        smallint hops
        bool online
        float last_temp_c
    }
    READINGS {
        bigint id PK
        int node_id FK
        bigint boot_id
        bigint seq
        datetime3 gw_rx_at
        float temp_c
        int flags
    }
    ALERTS {
        bigint id PK
        int node_id FK
        varchar type
        varchar severity
        varchar state
        bool acked
    }
    COMMANDS {
        bigint id PK
        varchar type
        int node_id
        json params
        varchar status
    }
    THRESHOLDS {
        int id PK
        int node_id UK
        float high_c
        float low_c
    }
    USERS {
        int id PK
        varchar username UK
        varchar password_hash
        varchar role
        bool active
    }
```

> **Tổng kết Bài 01**: Bạn đã nắm trọn vẹn từ cách cấu hình biến môi trường `.env`, khởi chạy Uvicorn qua `run.ps1`, các hằng số cờ bitmask Zigbee, quy chuẩn thời gian UTC mili-giây, cơ chế Connection Pool & `yield` Generator của SQLAlchemy 2.0 cho tới từng dòng của 9 bảng ORM và lược đồ MySQL 8.0 `schema.sql`. Tiếp theo ở **Bài 02**, chúng ta sẽ khám phá tầng kiểm duyệt dữ liệu JSON (**Pydantic Schemas**), mật mã học (**PBKDF2 + Timing-safe HMAC + JWT**), hệ thống **Dependency Injection (`Depends`)**, bộ chuyển đổi **Serializers** và điểm khởi chạy trung tâm **`main.py`**!
