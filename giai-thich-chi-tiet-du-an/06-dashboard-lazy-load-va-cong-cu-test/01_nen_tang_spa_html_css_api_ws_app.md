# BÀI 01: NỀN TẢNG WEB DASHBOARD SPA — HTML, CSS THEME, API WRAPPER, WEBSOCKET PUB/SUB & BỘ ĐỊNH TUYẾN LAZY LOADING (TẦNG 1)

> **Đối tượng người đọc**: Sinh viên mới bắt đầu học lập trình Web (HTML, CSS, JavaScript ES6+), đặc biệt là sinh viên Điện tử – Viễn thông / Hệ thống nhúng quen với ngôn ngữ C trên vi điều khiển ESP32 nhưng lần đầu tiếp cận kiến trúc **Single-Page Application (SPA)** hiện đại không dùng Framework nặng (như React hay Angular).
>
> **Phạm vi tài liệu này**: Giải thích **từng dòng code từ đầu đến cuối (100% không bỏ sót dòng nào)** của 5 file cốt lõi tạo nên bộ khung (Core Shell) của giao diện Web Dashboard:
> 1. `server/app/static/index.html` (104 dòng)
> 2. `server/app/static/css/app.css` (720 dòng)
> 3. `server/app/static/js/api.js` (241 dòng)
> 4. `server/app/static/js/ws.js` (119 dòng)
> 5. `server/app/static/js/app.js` (260 dòng)

---

## PHẦN MỞ ĐẦU: CẨM NANG JAVASCRIPT ES6+ & KIẾN TRÚC SPA CHO NGƯỜI MỚI BẮT ĐẦU

Trước khi đi vào từng dòng code, chúng ta hãy trang bị thật vững 4 trụ cột kiến thức xuất hiện xuyên suốt trong toàn bộ mã nguồn Frontend của dự án.

### 1. SPA (Single-Page Application) Thuần ES Modules là gì?

- **Web truyền thống (Multi-Page Application)**: Mỗi lần bạn bấm sang trang khác (`/topology`, `/alerts`), trình duyệt phải xóa trắng màn hình, tải lại từ đầu toàn bộ HTML, CSS, JavaScript, kết nối lại từ đầu — gây nháy trắng trang và ngắt kết nối thời gian thực.
- **Web SPA (Single-Page Application) trong dự án này**:
  - Trình duyệt **chỉ tải duy nhất 1 file `index.html`** một lần khi mở trang.
  - Kết nối thời gian thực **WebSocket (`/ws/live`)** được giữ sống liên tục ở tầng nền.
  - Khi người dùng bấm chuyển tab (`#/overview`, `#/node/1`, `#/topology`, `#/alerts`, `#/network`, `#/admin`), JavaScript chỉ thay đổi phần đuôi sau dấu `#` trên thanh địa chỉ (**Hash Routing**), dọn dẹp màn hình cũ và **nạp động (Lazy Load)** đúng file `.js` của màn hình mới vào vùng `<main id="view-root">`.
  - Đặc biệt, dự án sử dụng **Native ES Modules** (`<script type="module">`) có sẵn trong mọi trình duyệt hiện đại — **không cần Node.js bundler (Webpack/Vite)** và **không phụ thuộc CDN Internet**, giúp hệ thống chạy mượt mà ngay cả trong mạng LAN phòng thí nghiệm không có Internet!

### 2. Biến, Kiểu dữ liệu & Phạm vi trong JavaScript ES6+ (`const` vs `let` vs `var`)

Nếu bạn từng học C (`int`, `const int*`) hoặc thấy code JS cũ trên mạng dùng `var`, hãy nắm rõ quy tắc vàng của JS hiện đại (ES6+):

| Từ khóa | Phạm vi (Scope) | Gán lại biến (`x = ...`)? | Sửa dữ liệu bên trong Object/Array/Map/Set? | Khi nào dùng? |
| :--- | :--- | :--- | :--- | :--- |
| **`const`** | Phạm vi khối `{ ... }` (Block Scope) | **KHÔNG** (Báo lỗi `TypeError`) | **CÓ!** (`obj.a = 1`, `arr.push(2)`, `map.set(...)`) | **Mặc định dùng 90% thời gian** cho mọi hằng số, hàm, DOM element, Object, Array, Map, Set. |
| **`let`** | Phạm vi khối `{ ... }` (Block Scope) | **CÓ** | **CÓ** | Chỉ dùng khi biến đó thực sự cần **gán lại giá trị mới** (ví dụ biến đếm `let routeSeq = 0;`, cờ `let done = false;`, con trỏ `let currentUser = null;`). |
| **`var`** *(Cũ - CẤM DÙNG)* | Phạm vi hàm (Function Scope) | Có | Có | **Không bao giờ dùng trong code mới!** `var` bị lỗi *hoisting* (dùng trước khi khai báo không báo lỗi mà ra `undefined`) và tràn ra khỏi khối `if (...) { var x = 1; }` hoặc vòng lặp `for`. |

> **Hiểu sâu bản chất `const` với Object (liên hệ con trỏ hằng `Object * const ptr` trong C)**:
> Khi bạn viết:
> ```js
> const loadedModules = new Set(['core']);
> ```
> Biến `loadedModules` giữ **địa chỉ tham chiếu** trỏ tới đối tượng `Set` nằm trên vùng nhớ Heap.
> - Từ khóa `const` chỉ **khóa cứng sợi dây tham chiếu** đó: bạn **không thể** viết `loadedModules = new Set()` (đổi sang vùng nhớ khác).
> - Nhưng đối tượng `Set` ở đầu bên kia sợi dây **hoàn toàn thay đổi được nội dung**: bạn gọi `loadedModules.add('topology')` hay `loadedModules.clear()` thoải mái! Tương tự, `const state = { token: '' }` vẫn cho phép sửa `state.token = 'abc'`.

### 3. Các Cấu trúc Dữ liệu & Toán tử ES6+ Quan trọng trong Dự án

1. **`Map` (Bảng băm Khóa – Giá trị)**:
   - Khác với Object thường `{}` (chỉ nhận key dạng chuỗi/symbol), `new Map()` nhận key thuộc **bất kỳ kiểu dữ liệu nào** (ví dụ số nguyên `node_id = 1`, `2`, `3`) và giữ đúng thứ tự chèn, tốc độ tra cứu $O(1)$.
   - Các phương thức: `map.set(key, val)`, `map.get(key)`, `map.has(key)`, `map.delete(key)`, `map.clear()`, `map.values()`.
2. **`Set` (Tập hợp không trùng lặp)**:
   - `new Set()` lưu danh sách các phần tử **duy nhất** (tự động loại trùng), kiểm tra tồn tại `set.has(x)` với tốc độ $O(1)$ thay vì phải duyệt mảng $O(N)$.
   - Dự án dùng `Set` để lưu danh sách hàm lắng nghe WebSocket (`ws.js`), các module đã nạp (`app.js`), và các `id` bản ghi đã vẽ lên bảng (`seenIds` trong `node_detail.js`, `alerts.js`) để chống nhân đôi dòng khi vừa cuộn trang vừa nhận tin WebSocket realtime!
3. **Các hàm xử lý Mảng (`Array`) theo phong cách Lập trình Hàm**:
   - `arr.map((x) => ...)`: Biến đổi từng phần tử của mảng cũ thành mảng mới có cùng độ dài (ví dụ biến mảng object Node thành mảng chuỗi HTML `<tr>...</tr>`).
   - `arr.filter((x) => điều_kiện)`: Lọc giữ lại các phần tử thỏa điều kiện `true`.
   - `arr.reduce((tích_lũy, x) => ..., giá_trị_đầu)`: Gom cả mảng thành 1 con số duy nhất (ví dụ tính tổng nhiệt độ hoặc tổng số cảnh báo).
   - `arr.some((x) => điều_kiện)`: Trả về `true` ngay khi có **ít nhất 1 phần tử** thỏa điều kiện.
   - `arr.sort((a, b) => a.node_id - b.node_id)`: Sắp xếp tăng dần theo `node_id` (nếu hiệu `< 0` thì `a` đứng trước `b`).
4. **Cú pháp viết gọn hiện đại**:
   - **Template Literals** (Dấu huyền `` `...` ``): Cho phép nhúng biến trực tiếp bằng `${biến}` và viết chuỗi HTML nhiều dòng mà không cần cộng chuỗi `'a' + b + 'c'`.
   - **Destructuring (Phân rã Object / Array)**:
     - Object: `const { view, params } = parseRoute();` tương đương `const tmp = parseRoute(); const view = tmp.view; const params = tmp.params;`.
     - Array: `const [Chart, series] = await Promise.all([p1, p2]);` lấy phần tử `[0]` gán vào `Chart`, phần tử `[1]` gán vào `series`.
   - **Optional Chaining (`?.`)**: `node?.last_temp_c` hoặc `document.getElementById('btn')?.addEventListener(...)`. Nếu vế trước dấu `?.` là `null` hoặc `undefined`, biểu thức dừng lại êm ái và trả về `undefined` thay vì làm sập chương trình với lỗi `TypeError: Cannot read properties of null`!
   - **Nullish Coalescing (`??`) vs Logical OR (`||`)**:
     - `a || '--'` sẽ trả về `'--'` nếu `a` là bất kỳ giá trị *falsy* nào: `null`, `undefined`, `''`, `false`, **HOẶC SỐ `0`**! (Rất nguy hiểm: nếu nhiệt độ là `0 °C` hay `retry = 0` mà dùng `r.retry || '--'` thì nó lại in ra `'--'`!).
     - `a ?? '--'` **CHỈ** lấy vế phải `'--'` khi `a` thực sự là `null` hoặc `undefined`. Nếu `a === 0`, `0 ?? '--'` giữ nguyên số `0` chính xác!

### 4. Bất đồng bộ (`async/await`), Callback (Con trỏ hàm) & Closure Dọn dẹp Bộ nhớ

- **Callback & Event Listener (Tương đương Con trỏ hàm `void (*fn)(Event*)` trong C)**:
  Trong JavaScript, **hàm là công dân hạng nhất (First-class citizen)** — bạn có thể truyền một hàm vào làm tham số cho hàm khác. Ví dụ:
  ```js
  btn.addEventListener('click', (ev) => { /* code chạy khi user click */ });
  ```
  Trình duyệt không chạy hàm mũi tên `(ev) => { ... }` ngay lúc đăng ký, mà cất "địa chỉ hàm" đó đi; tới khi người dùng bấm chuột mới gọi ngược lại (**Callback**).
- **`Promise` và `async` / `await`**:
  Khi gọi mạng `fetch('/api/v1/nodes')`, mạng tốn vài chục mili-giây mới trả lời. JS chạy đơn luồng (Single-threaded) nên không được phép "đứng hình chờ" làm đơ giao diện. Thay vào đó, `fetch()` trả về ngay một đối tượng **`Promise`** (lời hứa sẽ có kết quả trong tương lai). Từ khóa `await` tạm dừng riêng hàm `async` đó (nhường CPU cho trình duyệt vẫn cuộn trang, vẽ hiệu ứng mượt mà), khi gói HTTP về tới nơi mới đánh thức hàm `async` chạy tiếp dòng sau!
- **Closure (Bao đóng) & Hàm dọn dẹp `cleanup` / `destroy`**:
  Khi một hàm con được tạo ra bên trong một hàm cha `mount()`, hàm con đó **nhớ và giữ tham chiếu** tới toàn bộ các biến cục bộ của hàm cha (`cleanups`, `charts`, `io`, `timer`) ngay cả sau khi hàm `mount()` đã chạy xong! Cơ chế đó gọi là **Closure**. Nhờ Closure, mỗi màn hình `mount()` trả về một hàm dọn dẹp `() => { ... }`: khi sinh viên bấm chuyển từ tab *Tổng quan* sang tab *Topology*, `app.js` gọi hàm dọn dẹp này để hủy các `Chart`, ngắt `IntersectionObserver` và gỡ lắng nghe WebSocket của tab cũ — **chống rò rỉ bộ nhớ (Memory Leak) tuyệt đối!**

### 5. Toàn cảnh Kiến trúc 3 Tầng Lazy Loading của Dự án

```mermaid
flowchart TD
    A["Trình duyệt mở index.html"] -->|"Chỉ nạp Core nhỏ gọn: app.js + api.js + ws.js"| B["Tier-1: Route/Tab Code-Splitting (app.js)"]
    B -->|"Click tab lần đầu: await import('./views/xxx.js')"| C["Chỉ tải đúng file JS của tab đang xem"]
    C --> D["Tier-2: Viewport Lazy Loading (overview.js + api.js)"]
    D -->|"IntersectionObserver thấy thẻ .node-card lọt vào màn hình"| E["Nạp động Singleton chart.umd.min.js + Gọi API /series vẽ biểu đồ"]
    C --> F["Tier-3: Data Cursor Infinite Scroll (node_detail.js & alerts.js)"]
    F -->|"Cuộn bảng chạm thẻ .scroll-sentinel ở đáy"| G["Gọi tiếp ?limit=50&before_id=cursor nối thêm <tr> vào <tbody>"]
```

---

## PHẦN 1: GIẢI THÍCH TỪNG DÒNG `server/app/static/index.html` (104 DÒNG)

File `index.html` là bộ khung DOM duy nhất của toàn bộ ứng dụng SPA. Hãy đọc và mổ xẻ từng khối dòng thực tế:

### 1.1. Khai báo Tài liệu & Thẻ `<head>` (Dòng 1–8)

```html
1: <!DOCTYPE html>
2: <html lang="vi" data-theme="dark">
3: <head>
4:   <meta charset="UTF-8" />
5:   <meta name="viewport" content="width=device-width, initial-scale=1.0" />
6:   <title>WSN Zigbee Mesh — Giám sát Nhiệt độ Đa chặng</title>
7:   <link rel="stylesheet" href="/css/app.css" />
8: </head>
```

- **Dòng 1 (`<!DOCTYPE html>`)**: Báo cho trình duyệt bật chế độ chuẩn **HTML5 Standards Mode** (không rơi vào chế độ tương thích cũ Quirks Mode làm lệch kích thước hộp CSS).
- **Dòng 2 (`<html lang="vi" data-theme="dark">`)**:
  - `lang="vi"`: Khai báo ngôn ngữ tiếng Việt cho trình duyệt và công cụ hỗ trợ đọc màn hình.
  - `data-theme="dark"`: Thuộc tính dữ liệu tùy chỉnh (`data-*` attribute). File `app.css` sẽ đọc thuộc tính `[data-theme="dark"]` hoặc `[data-theme="light"]` trên thẻ gốc `<html>` này để đổi toàn bộ bảng màu Sáng/Tối tức thì! Mặc định khởi động ở giao diện Tối (`dark`) chuẩn phòng điều hành kỹ thuật.
- **Dòng 4 (`<meta charset="UTF-8" />`)**: Bảng mã Unicode UTF-8 để hiển thị tiếng Việt có dấu và các ký hiệu kỹ thuật (`°C`, `⇄`, `µA`) không bị lỗi font.
- **Dòng 5 (`<meta name="viewport" ... />`)**: Thiết lập khung nhìn chuẩn Responsive trên điện thoại/máy tính bảng: chiều rộng trang khớp chiều rộng màn hình thiết bị (`device-width`) và tỷ lệ thu phóng ban đầu là `1.0` (100%).
- **Dòng 6 (`<title>`)**: Tiêu đề hiển thị trên tab của trình duyệt.
- **Dòng 7 (`<link rel="stylesheet" href="/css/app.css" />`)**: Tải file CSS nội bộ từ FastAPI static mount. Lưu ý đường dẫn tuyệt đối từ gốc tên miền `/css/app.css`, hoàn toàn không gọi font hay CSS ngoài Internet.

### 1.2. Màn hình Phủ Đăng nhập — `#login-overlay` (Dòng 9–48)

```html
9: <body>
10:   <!-- Màn hình đăng nhập -->
11:   <div id="login-overlay" class="login-overlay hidden">
12:     <div class="login-card">
13:       <div class="login-brand">
14:         <div class="brand-icon">
15:           <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="2">
16:             <circle cx="12" cy="5" r="2.5"></circle>
17:             <circle cx="6" cy="13" r="2.5"></circle>
18:             <circle cx="18" cy="13" r="2.5"></circle>
19:             <circle cx="4" cy="20" r="2"></circle>
20:             <circle cx="12" cy="20" r="2"></circle>
21:             <circle cx="20" cy="20" r="2"></circle>
22:             <path d="M10.5 7L7.2 11M13.5 7L16.8 11M5.5 15.3L4.5 18M7.5 15L11 18.3M18.5 15.3L19.5 18M16.5 15L13 18.3"></path>
23:           </svg>
24:         </div>
25:         <div>
26:           <h1>WSN Zigbee Temperature Mesh</h1>
27:           <p>Hệ thống Giám sát Nhiệt độ Đa chặng — ESP32-C6 &amp; ESP32-H2</p>
28:         </div>
29:       </div>
```

- **Dòng 11 (`<div id="login-overlay" class="login-overlay hidden">`)**:
  - Khối bao toàn màn hình đăng nhập.
  - Tại sao ban đầu cả `#login-overlay` (dòng 11) lẫn `#app-shell` (dòng 51) đều gắn class `hidden` (`display: none !important`)? **Kỹ thuật chống nháy giao diện (Anti-FOUC / Anti-flicker)**: Khi trang vừa mở, JS chưa kịp kiểm tra xem trong `localStorage` đã có JWT token hay chưa. Nếu để hiện sẵn form đăng nhập, người dùng đã đăng nhập rồi mà bấm F5 sẽ bị nháy thấy form đăng nhập trong 0.1 giây rồi mới biến mất! Ẩn cả hai để `boot()` trong `app.js` kiểm tra token xong mới bật đúng 1 trong 2 màn hình.
- **Dòng 12–29**: Hộp thẻ đăng nhập `.login-card` với phần thương hiệu `.login-brand`:
  - **Dòng 15–23 (Đồ họa Vector `<svg>` vẽ biểu tượng cây mạng Mesh 3 tầng)**:
    - Hệ tọa độ `viewBox="0 0 24 24"`, kích thước `26x26` pixel, `stroke="currentColor"` (tự động ăn theo màu chữ CSS `color: var(--accent)` của thẻ cha `.brand-icon`!).
    - Dòng 16: `<circle cx="12" cy="5" r="2.5">` — Nút gốc Coordinator ở đỉnh giữa `(12, 5)`.
    - Dòng 17–18: Hai nút Relay tầng giữa tại `(6, 13)` và `(18, 13)`.
    - Dòng 19–21: Ba nút Leaf tầng đáy tại `(4, 20)`, `(12, 20)`, `(20, 20)`.
    - Dòng 22: `<path d="M10.5 7L7.2 11 ...">` — Lệnh vẽ SVG Path: `M x y` là *Move to* (đặt bút tại tọa độ `x, y`), `L x y` là *Line to* (kẻ đoạn thẳng tới `x, y`), vẽ 6 cạnh nối cây đa chặng từ đỉnh xuống 2 Relay rồi tỏa xuống 3 Leaf!
  - **Dòng 27**: Ký tự `&amp;` là HTML Entity chuẩn để biểu diễn dấu `&` trong văn bản HTML (`ESP32-C6 & ESP32-H2`).

```html
31:       <form id="login-form" class="login-form" autocomplete="on">
32:         <div class="form-group">
33:           <label for="login-username">Tài khoản</label>
34:           <input id="login-username" name="username" type="text" required placeholder="admin hoặc viewer" value="admin" />
35:         </div>
36:         <div class="form-group">
37:           <label for="login-password">Mật khẩu</label>
38:           <input id="login-password" name="password" type="password" required placeholder="Nhập mật khẩu..." value="admin123" />
39:         </div>
40:         <div id="login-error" class="form-error hidden"></div>
41:         <button type="submit" id="login-submit" class="btn btn-primary btn-block">Đăng nhập Hệ thống</button>
42:       </form>
43: 
44:       <div class="login-hint">
45:         <span>Phân quyền: <strong>admin</strong> (toàn quyền cấu hình &amp; điều khiển) · <strong>viewer</strong> (chỉ giám sát &amp; xuất báo cáo)</span>
46:       </div>
47:     </div>
48:   </div>
```

- **Dòng 31 (`<form id="login-form" ...>`)**: Dùng thẻ `<form>` chuẩn ngữ nghĩa thay vì chỉ dùng `<div>` + `<button>` rời rạc, giúp người dùng gõ mật khẩu xong nhấn phím **Enter** là tự động kích hoạt sự kiện `submit`, đồng thời trình duyệt hỗ trợ lưu mật khẩu (`autocomplete="on"`).
- **Dòng 33–34 & 37–38**:
  - Thuộc tính `for="login-username"` của `<label>` liên kết với `id="login-username"` của `<input>`: khi bấm chuột vào chữ "Tài khoản", con trỏ tự động nhảy vào ô nhập.
  - `required`: Trình duyệt tự kiểm tra không cho gửi form nếu ô trống.
  - `type="password"`: Tự động che ký tự mật khẩu thành dấu chấm tròn `••••••`.
  - `value="admin"` và `value="admin123"`: Điền sẵn tài khoản demo phòng thí nghiệm để giảng viên/sinh viên chấm bài nhanh.
- **Dòng 40 (`<div id="login-error" class="form-error hidden"></div>`)**: Khung báo lỗi màu đỏ (mặc định ẩn bằng `.hidden`), khi sai mật khẩu JS sẽ nhét thông báo lỗi vào đây và gỡ class `hidden`.
- **Dòng 41 (`<button type="submit" ...>`)**: Nút bấm kích hoạt gửi form.
- **Dòng 44–46**: Ghi chú giải thích rõ 2 vai trò RBAC (`admin` vs `viewer`).

### 1.3. Khung Ứng dụng Chính — `#app-shell`, `header.topbar`, `nav.tabbar`, `main#view-root` (Dòng 50–104)

```html
50:   <!-- Khung ứng dụng chính -->
51:   <div id="app-shell" class="app-shell hidden">
52:     <header class="topbar">
53:       <div class="topbar-left">
54:         <a href="#/overview" class="brand-link">
55:           <span class="brand-badge">ZB</span>
56:           <div>
57:             <div class="brand-title">WSN Zigbee Mesh Dashboard</div>
58:             <div class="brand-sub">ESP32-C6 Coordinator ⇄ 5× ESP32-H2 Multi-hop</div>
59:           </div>
60:         </a>
61:       </div>
62: 
63:       <div class="topbar-right">
64:         <div id="lazy-status" class="pill pill-muted" title="Các module đã nạp theo cơ chế Lazy Loading">
65:           Lazy: 1 module
66:         </div>
67:         <a href="#/alerts" id="header-alert-badge" class="pill pill-ok" title="Số cảnh báo đang mở">
68:           0 Cảnh báo
69:         </a>
70:         <div id="ws-badge" class="pill pill-warn" title="Trạng thái kết nối WebSocket /ws/live">
71:           <span class="dot"></span>
72:           <span id="ws-text">WS Đang kết nối</span>
73:         </div>
74:         <button id="theme-toggle" class="btn btn-ghost btn-sm" type="button" title="Chuyển giao diện Sáng / Tối">
75:           Giao diện Sáng
76:         </button>
77:         <div class="user-box">
78:           <span id="user-label" class="user-name">admin</span>
79:           <span id="role-badge" class="role-badge role-admin">ADMIN</span>
80:           <button id="logout-btn" class="btn btn-ghost btn-sm" type="button">Đăng xuất</button>
81:         </div>
82:       </div>
83:     </header>
```

- **Dòng 51 (`#app-shell`)**: Khung bao ngoài cùng của Dashboard sau khi đăng nhập thành công.
- **Dòng 52–61 (`.topbar-left`)**: Logo chữ `ZB` đặt trong liên kết `<a href="#/overview">` — bấm vào logo ở bất kỳ đâu sẽ quay về màn hình Tổng quan mà không tải lại trang.
- **Dòng 63–82 (`.topbar-right`)** — Cụm huy hiệu trạng thái trực quan trên thanh Header:
  - **Dòng 64–66 (`#lazy-status`)**: Huy hiệu minh chứng cơ chế **Lazy Loading** ngay trên giao diện! Khi mới vào chỉ hiện `Lazy: 2 module` (`core`, `overview`). Khi rê chuột lên (`title="..."`), tooltip liệt kê chính xác những module nào đã được nạp vào RAM trình duyệt.
  - **Dòng 67–69 (`#header-alert-badge`)**: Nút dẫn thẳng tới `#/alerts`, đổi màu xanh (`pill-ok`) khi `0 Cảnh báo` và đỏ rực (`pill-danger`) khi có cảnh báo đang mở.
  - **Dòng 70–73 (`#ws-badge`)**: Đèn báo trạng thái kênh WebSocket thời gian thực (`WS LIVE` màu xanh lá hoặc `WS Đang kết nối lại...` màu vàng cam kèm chấm tròn `.dot`).
  - **Dòng 74–76 (`#theme-toggle`)**: Nút chuyển đổi giao diện Sáng / Tối. Lưu ý `type="button"` để khẳng định đây là nút bấm thường, không bao giờ vô tình submit form.
  - **Dòng 77–81 (`.user-box`)**: Hiển thị tên tài khoản (`#user-label`), nhãn quyền hạn (`#role-badge`: `ADMIN` tím hoặc `VIEWER` xanh dương) và nút `Đăng xuất` (`#logout-btn`).

```html
85:     <nav class="tabbar" aria-label="Điều hướng chính">
86:       <a href="#/overview" data-tab="overview" class="tab-link active">Tổng quan 5 Node</a>
87:       <a href="#/node/1" data-tab="node_detail" class="tab-link">Chi tiết Node &amp; Pin</a>
88:       <a href="#/topology" data-tab="topology" class="tab-link">Sơ đồ Topology Đa chặng</a>
89:       <a href="#/alerts" data-tab="alerts" class="tab-link">Cảnh báo &amp; Sự kiện</a>
90:       <a href="#/network" data-tab="network" class="tab-link">Chất lượng Mạng (PDR/RTT)</a>
91:       <a href="#/admin" data-tab="admin" class="tab-link" id="nav-admin-tab">Quản trị Từ xa</a>
92:     </nav>
93: 
94:     <main id="view-root" class="view-root">
95:       <div class="loading-box">Đang khởi tạo ứng dụng...</div>
96:     </main>
97:   </div>
98: 
99:   <!-- Khay thông báo nhanh (Toast) -->
100:   <div id="toast-container" class="toast-container"></div>
101: 
102:   <script type="module" src="/js/app.js"></script>
103: </body>
104: </html>
```

- **Dòng 85–92 (`<nav class="tabbar">`)**: Thanh điều hướng 6 tab ứng với 6 màn hình View:
  - Mỗi thẻ `<a>` có `href="#/..."` (Hash URL) và thuộc tính `data-tab="..."` (trong JS đọc bằng `a.dataset.tab`).
  - Khi click vào `<a href="#/topology">`, trình duyệt đổi `location.hash` thành `#/topology` và bắn sự kiện `window` `'hashchange'`, kích hoạt hàm `navigate()` trong `app.js` để tô sáng tab (`class="tab-link active"`) và nạp động `topology.js`!
  - Tab thứ 6 có thêm `id="nav-admin-tab"` để nếu đăng nhập bằng tài khoản `viewer`, JS sẽ tự đổi nhãn chữ từ `"Quản trị Từ xa"` thành `"Cấu hình (Chỉ xem)"`.
- **Dòng 94–96 (`<main id="view-root" class="view-root">`)**: **"Sân khấu chính" (Mount Point)** của SPA! Toàn bộ giao diện của 6 màn hình sẽ được lắp (`mount`) vào bên trong thẻ `<main>` này.
- **Dòng 100 (`<div id="toast-container">`)**: Khay cố định ở góc dưới bên phải màn hình để bật các thông báo nổi (Toast) khi có cảnh báo quá nhiệt, rớt Relay hoặc ACK lệnh từ Gateway gửi lên qua WebSocket.
- **Dòng 102 (`<script type="module" src="/js/app.js"></script>`)**:
  - `type="module"` là chìa khóa kích hoạt chuẩn **ES6 Modules** trên trình duyệt!
  - Nhờ `type="module"`, code trong `app.js` có thể dùng `import { ... } from './api.js'` và đặc biệt là dùng **`import('./views/...')` động** (Lazy Loading Tầng 1), chạy ở chế độ nghiêm ngặt (`'use strict'` tự động), biến toàn cục trong file không làm bẩn `window`, và thẻ `<script type="module">` tự động có hành vi `defer` (chờ trình duyệt dựng xong toàn bộ cây DOM HTML từ dòng 1 đến 101 rồi mới thực thi `app.js`).

---

## PHẦN 2: GIẢI THÍCH CHI TIẾT `server/app/static/css/app.css` (720 DÒNG)

File `app.css` tự xây dựng một Design System gọn nhẹ, sắc nét, hỗ trợ 2 chế độ **Dark / Light Theme** bằng biến CSS thuần mà không cần tải Bootstrap hay Tailwind nặng nề.

### 2.1. Hệ thống Biến Màu CSS Custom Properties cho Dark & Light Theme (Dòng 1–51)

```css
1: /* Giao diện kỹ thuật WSN Zigbee Mesh — Hỗ trợ Dark / Light rõ nét, không phụ thuộc CDN */
2: :root,
3: [data-theme="dark"] {
4:   --bg: #0b1120;
5:   --bg-elev: #111827;
6:   --bg-card: #151e30;
7:   --bg-hover: #1e293b;
8:   --bg-input: #0f172a;
9:   --border: #24324a;
10:   --border-strong: #334155;
11:   --text: #f1f5f9;
12:   --text-muted: #94a3b8;
13:   --text-soft: #64748b;
14:   --accent: #38bdf8;
15:   --accent-strong: #0284c7;
16:   --accent-bg: rgba(56, 189, 248, 0.14);
17:   --ok: #22c55e;
18:   --ok-bg: rgba(34, 197, 94, 0.15);
19:   --warn: #f59e0b;
20:   --warn-bg: rgba(245, 158, 11, 0.16);
21:   --danger: #ef4444;
22:   --danger-bg: rgba(239, 68, 68, 0.16);
23:   --relay: #a78bfa;
24:   --relay-bg: rgba(167, 139, 250, 0.16);
25:   --shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
26: }
27: 
28: [data-theme="light"] {
29:   --bg: #f1f5f9;
...
50:   --shadow: 0 4px 16px rgba(15, 23, 42, 0.07);
51: }
```

- **Cơ chế CSS Custom Properties (`--tên-biến`)**:
  - Trong CSS hiện đại, bất kỳ thuộc tính nào bắt đầu bằng hai dấu gạch ngang `--` (ví dụ `--bg`, `--accent`) là một **biến CSS**. Khi cần dùng, ta gọi hàm `var(--bg)`.
  - **Dòng 2–26 (`:root, [data-theme="dark"]`)**: `:root` chính là thẻ `<html>`. Bộ 22 biến màu ở đây định nghĩa bảng màu Tối (nền xanh đen sâu `#0b1120`, thẻ nổi `#151e30`, chữ sáng `#f1f5f9`, xanh điểm nhấn `#38bdf8`, xanh lá trực tuyến `--ok: #22c55e`, cam cảnh báo `--warn: #f59e0b`, đỏ nguy hiểm `--danger: #ef4444`, tím đặc trưng của nút Relay Router `--relay: #a78bfa`).
  - Lưu ý các biến `*-bg` như `--ok-bg: rgba(34, 197, 94, 0.15)` dùng kênh độ trong suốt Alpha `0.15` (15%) để tạo nền màu dịu mắt phía sau chữ màu đậm, giúp huy hiệu (`.pill`) nổi bật trên cả nền tối lẫn nền sáng!
  - **Dòng 28–51 (`[data-theme="light"]`)**: Ghi đè lại đúng 22 tên biến đó bằng tông màu Sáng (nền xám nhạt `#f1f5f9`, thẻ trắng `#ffffff`, chữ đen xanh `#0f172a`, các màu nhấn đậm hơn một bậc để đảm bảo độ tương phản đọc chữ ngoài trời sáng). Khi JS đổi `<html data-theme="light">`, **toàn bộ 700 dòng CSS bên dưới tự động cập nhật màu ngay lập tức** mà không cần viết lại bất kỳ class nào!

### 2.2. Reset Khung Hộp & Kiểu chữ Cơ sở (Dòng 53–78)

```css
53: * {
54:   box-sizing: border-box;
55: }
56: 
57: html, body {
58:   margin: 0;
59:   padding: 0;
60:   background: var(--bg);
61:   color: var(--text);
62:   font-family: 'Segoe UI', Inter, -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
63:   font-size: 14px;
64:   line-height: 1.5;
65: }
66: 
67: .mono {
68:   font-family: 'JetBrains Mono', 'Cascadia Code', Consolas, monospace;
69: }
70: 
71: .hidden {
72:   display: none !important;
73: }
74: 
75: a {
76:   color: var(--accent);
77:   text-decoration: none;
78: }
```

- **Dòng 53–55 (`* { box-sizing: border-box; }`)**: Quy tắc sống còn trong CSS! Mặc định (`content-box`), một thẻ `width: 100%` mà thêm `padding: 16px` và `border: 1px` sẽ phình thành `100% + 34px` gây vỡ khung tràn ngang. Với `border-box`, tổng chiều rộng **đã bao gồm cả padding và border**, tính toán bố cục chính xác tuyệt đối.
- **Dòng 57–65**: Xóa lề mặc định của trình duyệt (`margin: 0`), áp màu nền `var(--bg)`, màu chữ `var(--text)` và chuỗi font hệ thống (System Font Stack: ưu tiên `Segoe UI` trên Windows, `-apple-system` trên macOS, `Roboto` trên Android/Linux) để hiển thị sắc nét mà không tốn băng thông tải font ngoài.
- **Dòng 67–69 (`.mono`)**: Font đơn cách (Monospace — mọi chữ số rộng bằng nhau) dành riêng cho địa chỉ MAC IEEE `60:55:f9...`, địa chỉ Zigbee `0x1101`, RSSI, LQI, mã lệnh `#cmd_id` giúp các cột số thẳng hàng tăm tắp, không bị giật ngang khi số nhảy realtime.
- **Dòng 71–73 (`.hidden`)**: Class tiện ích ẩn hoàn toàn phần tử khỏi cây hiển thị (`!important` đảm bảo thắng mọi quy tắc `display: flex` hay `display: grid` khác).

### 2.3. Giao diện Màn hình Đăng nhập `.login-overlay` (Dòng 80–143)

```css
81: .login-overlay {
82:   min-height: 100vh;
83:   display: flex;
84:   align-items: center;
85:   justify-content: center;
86:   padding: 20px;
87:   background: radial-gradient(circle at 30% 20%, var(--accent-bg), transparent 55%), var(--bg);
88: }
```

- **Dòng 82–85**: Tổ hợp Flexbox kinh điển để **căn giữa tuyệt đối** hộp đăng nhập cả theo chiều dọc lẫn chiều ngang màn hình: `min-height: 100vh` (cao tối thiểu bằng 100% chiều cao cửa sổ Viewport Height), `display: flex`, `align-items: center` (giữa dọc), `justify-content: center` (giữa ngang).
- **Dòng 87**: Phối nền tinh tế bằng `radial-gradient` tỏa vầng sáng màu `--accent-bg` nhẹ tại tọa độ `30% 20%` chồng lên màu nền `--bg`.
- **Dòng 90–143 (`.login-card`, `.login-brand`, `.brand-icon`, `.login-form`, `.login-hint`)**:
  - `.login-card` dùng `width: 100%; max-width: 430px;` giúp hộp rộng tối đa 430px trên máy tính nhưng tự co vừa khít trên màn hình điện thoại nhỏ.
  - `.brand-icon` có `flex-shrink: 0` (dòng 116) để biểu tượng vuông `48x48px` không bao giờ bị bóp méo thành hình bầu dục khi chữ tiêu đề bên cạnh dài.
  - `.login-form` dùng `display: flex; flex-direction: column; gap: 14px;` để xếp dọc các ô nhập cách đều nhau 14px gọn gàng.

### 2.4. Khung Ứng dụng `.app-shell`, Thanh `.topbar` & Thanh `.tabbar` (Dòng 145–266)

```css
146: .app-shell {
147:   min-height: 100vh;
148:   display: flex;
149:   flex-direction: column;
150: }
...
232: .tabbar {
233:   background: var(--bg-elev);
234:   border-bottom: 1px solid var(--border);
235:   padding: 0 20px;
236:   display: flex;
237:   gap: 4px;
238:   overflow-x: auto;
239: }
...
255: .tab-link.active {
256:   color: var(--accent);
257:   border-bottom-color: var(--accent);
258: }
259: 
260: .view-root {
261:   flex: 1;
262:   max-width: 1440px;
263:   width: 100%;
264:   margin: 0 auto;
265:   padding: 18px 20px 36px;
266: }
```

- **Dòng 146–150 & 260–266**: `.app-shell` là cột dọc `flex-direction: column` cao `100vh`, còn `.view-root` đặt `flex: 1` để tự động giãn chiếm toàn bộ phần không gian còn lại bên dưới Header, đồng thời giới hạn `max-width: 1440px; margin: 0 auto;` để trên màn hình Ultra-Wide 2K/4K nội dung vẫn căn giữa cân đối, không bị bè quá rộng khó đọc.
- **Dòng 152–230 (`.topbar`, `.brand-badge`, `.topbar-right`, `.user-box`, `.role-badge`)**:
  - `.topbar` dùng `justify-content: space-between; flex-wrap: wrap;` đẩy Logo sang trái, cụm trạng thái sang phải và tự xuống dòng mượt trên màn hình hẹp.
  - `.brand-badge` (dòng 174) phối dải màu chéo `linear-gradient(135deg, var(--accent-strong), var(--relay))` kết hợp màu xanh Coordinator và màu tím Relay.
  - `.role-badge` dùng `border-radius: 999px` (mẹo CSS tạo hình viên thuốc tròn hoàn hảo ở 2 đầu bất kể chiều cao thẻ) và phân màu `.role-admin` (tím) vs `.role-viewer` (xanh).
- **Dòng 232–258 (`.tabbar` & `.tab-link`)**:
  - `overflow-x: auto` trên `.tabbar` kết hợp `white-space: nowrap` trên `.tab-link` cho phép trên điện thoại có thể vuốt ngang thanh 6 tab mượt như ứng dụng di động mà chữ không bị gãy dòng.
  - Bình thường `.tab-link` đã có sẵn `border-bottom: 2px solid transparent;` (viền trong suốt giữ chỗ sẵn 2px) để khi chuyển sang `.tab-link.active` chỉ đổi màu viền sang `var(--accent)` kèm hiệu ứng `transition: color 0.15s, border-color 0.15s` mà không làm chiều cao thanh tab bị giật nhảy 2px!

### 2.5. Huy hiệu Trạng thái `.pill`, Nút bấm `.btn` & Biểu mẫu Form (Dòng 268–409)

```css
269: .pill {
270:   display: inline-flex;
271:   align-items: center;
272:   gap: 6px;
273:   padding: 3px 10px;
274:   border-radius: 999px;
275:   font-size: 12px;
276:   font-weight: 600;
277:   border: 1px solid transparent;
278: }
279: 
280: .pill .dot {
281:   width: 7px;
282:   height: 7px;
283:   border-radius: 50%;
284:   background: currentColor;
285: }
```

- **Dòng 269–316 (`.pill` và 6 biến thể màu `.pill-ok`, `.pill-warn`, `.pill-danger`, `.pill-accent`, `.pill-relay`, `.pill-muted`)**:
  - Chú ý tuyệt chiêu ở **dòng 284 (`background: currentColor;`)** của chấm tròn `.pill .dot`: từ khóa `currentColor` tự động lấy đúng giá trị thuộc tính `color` hiện tại của thẻ cha `.pill`! Nhờ vậy `.pill-ok .dot` tự có màu xanh lá, `.pill-warn .dot` tự có màu vàng cam, `.pill-danger .dot` tự có màu đỏ mà không cần viết 6 class CSS riêng cho dấu chấm!
- **Dòng 319–374 (`.btn` và các trạng thái)**:
  - **Dòng 335 (`.btn:hover:not(:disabled)`)**: Bộ chọn giả `:not(:disabled)` rất tinh tế — chỉ đổi màu hiệu ứng rê chuột khi nút **đang được phép bấm**. Khi nút bị khóa (`btn.disabled = true`, ví dụ đang gửi request đăng nhập hoặc tài khoản `viewer`), dòng 340–343 làm mờ nút (`opacity: 0.5`) và đổi con trỏ chuột thành biển cấm `cursor: not-allowed`.
- **Dòng 376–408 (`.form-group`, `input, select`, `.form-error`)**: Định dạng đồng nhất các ô nhập số và hộp chọn `select`; khi người dùng bấm vào ô (`:focus`, dòng 398), viền sáng lên màu `var(--accent)`.

### 2.6. Hệ thống Lưới CSS Grid Tự động Co giãn: `.kpi-grid`, `.panel`, `.nodes-grid`, `.node-card` (Dòng 410–592)

```css
411: .kpi-grid {
412:   display: grid;
413:   grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
414:   gap: 12px;
415:   margin-bottom: 18px;
416: }
...
474: .nodes-grid {
475:   display: grid;
476:   grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
477:   gap: 14px;
478: }
```

- **Giải thích kỹ thuật CSS Grid Responsive không cần `@media` query**:
  - `grid-template-columns: repeat(auto-fit, minmax(200px, 1fr))` (dòng 413): Tự động chia số cột trên hàng sao cho mỗi thẻ KPI rộng tối thiểu `200px`, và phần dư chia đều (`1fr` = 1 phần bằng nhau). Màn hình PC rộng xếp 4 thẻ trên 1 hàng; thu hẹp cửa sổ tự nhảy xuống 2 cột rồi 1 cột cực mượt!
  - Sự khác biệt tinh tế giữa **`auto-fit`** (ở `.kpi-grid`) và **`auto-fill`** (ở `.nodes-grid`, dòng 476): Nếu chỉ có 1 hoặc 2 thẻ Node trên màn hình rộng `1400px`, `auto-fit` sẽ kéo dãn thẻ đó bè ra hết `1400px`, còn `auto-fill` vẫn giữ các khe cột ảo `minmax(340px, 1fr)` nên thẻ Node giữ nguyên kích thước chuẩn đẹp (~450px) chứ không bị kéo phình quá khổ!
- **Dòng 480–591 (`.node-card` và các thành phần bên trong thẻ cảm biến)**:
  - **Dòng 488–496**: Khi rê chuột lên thẻ cảm biến (`.node-card:hover`), thẻ nhấc nhẹ lên 2 pixel (`transform: translateY(-2px)`), sáng viền `var(--accent)` và đổ bóng `var(--shadow)` trong `0.14s` (dùng `transform` được GPU tăng tốc phần cứng nên đạt 60fps mượt mà).
  - **Dòng 498–505**: Phản hồi thị giác tức thời theo trạng thái mạng:
    - `.node-card.has-alert`: Đổi viền thẻ sang **màu đỏ** (`var(--danger)`) khi node đang quá nhiệt / dưới ngưỡng.
    - `.node-card.is-offline`: Đổi viền sang **màu cam** (`var(--warn)`) và hơi dịu độ sáng (`opacity: 0.92`) khi node rớt mạng.
  - **Dòng 535–545 (`.node-temp`)**: Chữ số nhiệt độ cỡ lớn `32px`, đậm `800` để kỹ sư đứng từ xa nhìn màn hình vẫn đọc rõ ngay nhiệt độ từng phòng/tủ.
  - **Dòng 547–570 (`.node-meta-grid`)**: Lưới con 2 cột (`repeat(2, 1fr)`) hiển thị 4 thông số kỹ thuật Zigbee (Parent, RSSI/LQI, Chu kỳ gửi, Thấy lần cuối).
  - **Dòng 571–585 (`.mini-chart-wrap` & `.mini-chart-placeholder`)**: Khung cao cố định `78px` dành sẵn cho biểu đồ mini Tier-2 Lazy Load (nhờ giữ chỗ trước `height: 78px`, khi Chart.js nạp xong vẽ `<canvas>` vào sẽ **không gây nhảy lệch bố cục — Zero Cumulative Layout Shift**!).

### 2.7. Bảng Cuộn Vô tận Sticky Header, Khung SVG Topology & Khay Toast (Dòng 593–720)

```css
594: .table-scroll {
595:   max-height: 460px;
596:   overflow: auto;
597:   border: 1px solid var(--border);
598:   border-radius: 10px;
599: }
...
615: .data-table th {
616:   position: sticky;
617:   top: 0;
618:   background: var(--bg-elev);
619:   color: var(--text-muted);
620:   font-weight: 700;
621:   z-index: 2;
622: }
...
628: .scroll-sentinel {
629:   padding: 10px;
630:   text-align: center;
631:   font-size: 12px;
632:   color: var(--text-muted);
633: }
```

- **Dòng 594–633 (Bảng dữ liệu & Cuộn vô tận Tier-3)**:
  - `.table-scroll` tạo vùng cuộn độc lập cao tối đa `460px` (`overflow: auto`). Đây cũng chính là khung `root: container` của `IntersectionObserver` ở Tầng 3 Lazy Loading.
  - `.data-table th` dùng **`position: sticky; top: 0; z-index: 2;`**: Khi sinh viên cuộn qua hàng nghìn dòng bản tin nhiệt độ bên dưới, thanh tiêu đề cột (`#ID`, `Thời gian nhận`, `Nhiệt độ`, `RSSI`...) luôn dính chặt ở mép trên của khung bảng để không bị nhầm cột!
  - `.scroll-sentinel` (dòng 628): Dòng chữ đặt dưới đáy bảng đóng vai trò **"Lính gác cuộn trang" (Sentinel)** — vừa báo trạng thái (`"Cuộn xuống để tải tiếp..."` / `"Đã hiển thị toàn bộ dữ liệu"`), vừa là mục tiêu để `IntersectionObserver` phát hiện người dùng đã cuộn chạm đáy!
- **Dòng 635–686 (`.chart-box`, `.topo-wrap`, `.topo-svg`, `.split-2`, `.form-grid`, `.banner-readonly`, `.loading-box`)**:
  - `.chart-box` (`position: relative; height: 290px; width: 100%;`): Bắt buộc với Chart.js khi đặt `maintainAspectRatio: false` để biểu đồ tự co giãn ngang theo màn hình nhưng giữ chiều cao chuẩn `290px`.
  - `.topo-wrap` + `.topo-svg` (`min-width: 720px; height: 430px;`): Đảm bảo sơ đồ cây SVG 5 nút + Gateway luôn đủ không gian hiển thị nhãn RSSI/LQI rõ ràng; nếu mở trên màn hình điện thoại hẹp hơn 720px sẽ cho phép kéo ngang trong `.topo-wrap`.
  - `.split-2` (`repeat(auto-fit, minmax(380px, 1fr))`): Chia đôi màn hình thành 2 cột song song trên Desktop và tự gộp thành 1 cột dọc trên Tablet/Mobile.
  - `.banner-readonly`: Hộp cảnh báo viền cam báo hiệu chế độ chỉ đọc của tài khoản `viewer`.
- **Dòng 688–720 (`.toast-container` & `.toast`)**:
  - `position: fixed; right: 18px; bottom: 18px; z-index: 1000;` ghim khay thông báo nổi cố định ở góc dưới phải màn hình, nổi lên trên mọi thành phần khác (`z-index: 1000`).
  - Mỗi `.toast` có vạch màu dày `border-left: 4px solid ...` phân biệt trực quan: xanh dương mặc định, đỏ (`.toast-danger`), xanh lá (`.toast-ok`), cam (`.toast-warn`).

---

## PHẦN 3: GIẢI THÍCH TỪNG DÒNG `server/app/static/js/api.js` (241 DÒNG)

File `api.js` là "Hộp đồ nghề trung tâm" của toàn bộ ứng dụng Frontend, đảm nhận 6 nhiệm vụ:
1. Lưu/đọc/xóa JWT Token trong `localStorage`.
2. Bọc hàm `fetch()` chuẩn kèm `Authorization: Bearer <token>` và bắt lỗi `401 Unauthorized`.
3. Tải file nhị phân `Blob` (`.csv`, `.xlsx`) có xác thực JWT.
4. Nạp động thư viện `chart.umd.min.js` theo mẫu **Singleton Promise** (chỉ tải đúng 1 lần khi cần vẽ biểu đồ).
5. Cung cấp 2 động cơ Lazy Loading cốt lõi: **`observeInViewport` (Tầng 2)** và **`createCursorScroller` (Tầng 3)**.
6. Giải mã bitmask cờ trạng thái cảm biến (`FLAG_DEFS`) và định dạng thời gian/nhiệt độ/chống XSS.

### 3.1. Quản lý Phiên Đăng nhập JWT trên `localStorage` (Dòng 1–32)

```js
1: // Tiện ích gọi API, quản lý JWT, nạp động Chart.js (Tier-2) và IntersectionObserver (Tier-2 & Tier-3)
2: 
3: const TOKEN_KEY = 'wsn_jwt_token';
4: const USER_KEY = 'wsn_user_info';
5: 
6: export function getToken() {
7:   return localStorage.getItem(TOKEN_KEY) || '';
8: }
9: 
10: export function setAuth(token, user) {
11:   localStorage.setItem(TOKEN_KEY, token);
12:   localStorage.setItem(USER_KEY, JSON.stringify(user));
13: }
14: 
15: export function clearAuth() {
16:   localStorage.removeItem(TOKEN_KEY);
17:   localStorage.removeItem(USER_KEY);
18: }
19: 
20: export function getStoredUser() {
21:   try {
22:     const raw = localStorage.getItem(USER_KEY);
23:     return raw ? JSON.parse(raw) : null;
24:   } catch {
25:     return null;
26:   }
27: }
28: 
29: let _onUnauthorized = null;
30: export function setUnauthorizedHandler(fn) {
31:   _onUnauthorized = fn;
32: }
```

- **Dòng 3–4 (`const TOKEN_KEY`, `const USER_KEY`)**: Khai báo hằng số khóa lưu trữ trong `window.localStorage` (bộ nhớ bền vững của trình duyệt, vẫn giữ nguyên sau khi nhấn F5 hoặc đóng mở lại tab).
- **Dòng 6–8 (`export function getToken()`)**: Từ khóa `export` cho phép các file khác (`ws.js`, `app.js`) `import` hàm này. `localStorage.getItem(...)` trả về `null` nếu chưa đăng nhập, nên toán tử `|| ''` chuẩn hóa về chuỗi rỗng `''`.
- **Dòng 10–13 (`setAuth`)**: `localStorage` chỉ lưu được kiểu chuỗi (`string`), nên đối tượng `user` (`{ username: 'admin', role: 'admin' }`) phải chuyển thành chuỗi JSON bằng `JSON.stringify(user)`.
- **Dòng 15–18 (`clearAuth`)**: Xóa sạch token và user khi bấm Đăng xuất hoặc khi phiên hết hạn.
- **Dòng 20–27 (`getStoredUser`)**: Đọc chuỗi JSON từ `localStorage` và khôi phục lại thành Object bằng `JSON.parse(raw)`. Bọc trong `try ... catch` để lỡ dữ liệu lưu trong trình duyệt bị hỏng (corrupted JSON) thì trả về `null` an toàn chứ không làm sập trang!
- **Dòng 29–32 (`let _onUnauthorized = null; setUnauthorizedHandler(fn)`)**:
  - Đây chính là **Con trỏ hàm (Callback Hook)**! Dùng `let` vì ban đầu nó là `null`, lát nữa khi `app.js` khởi động sẽ gọi `setUnauthorizedHandler(() => { clearAuth(); showLogin(); })` để gán hàm xử lý vào biến `_onUnauthorized`. Cách thiết kế này tránh lỗi **Circular Dependency** (`api.js` không cần import ngược lại `app.js`).

### 3.2. Hàm Bọc Giao tiếp HTTP `apiFetch` & Tải Báo cáo `downloadExport` (Dòng 34–78)

```js
34: export async function apiFetch(path, options = {}) {
35:   const headers = new Headers(options.headers || {});
36:   const token = getToken();
37:   if (token) {
38:     headers.set('Authorization', `Bearer ${token}`);
39:   }
40:   if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
41:     headers.set('Content-Type', 'application/json');
42:   }
43:   const res = await fetch(path, { ...options, headers });
44:   if (res.status === 401 && !path.includes('/auth/login')) {
45:     if (_onUnauthorized) _onUnauthorized();
46:     throw new Error('Phiên đăng nhập đã hết hạn');
47:   }
48:   const ct = res.headers.get('content-type') || '';
49:   const data = ct.includes('application/json') ? await res.json() : await res.text();
50:   if (!res.ok) {
51:     const msg = (data && data.detail) ? (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)) : `Lỗi HTTP ${res.status}`;
52:     throw new Error(msg);
53:   }
54:   return data;
55: }
```

- **Dòng 34 (`async function apiFetch(path, options = {})`)**: Tham số mặc định `options = {}` giúp khi gọi `GET` chỉ cần viết gọn `await apiFetch('/api/v1/nodes')`.
- **Dòng 35–39**: Khởi tạo đối tượng chuẩn `new Headers(...)`. Nếu đã có JWT token, tự động đính kèm header chuẩn RFC 6750: ``Authorization: Bearer ${token}``.
- **Dòng 40–42**: Nếu request có gửi dữ liệu `options.body` (như `POST`, `PUT`), không phải là `FormData` upload file, và chưa đặt `Content-Type`, thì tự động gắn `'Content-Type': 'application/json'` để FastAPI Pydantic ở Backend giải mã được body JSON.
- **Dòng 43 (`const res = await fetch(path, { ...options, headers })`)**:
  - Toán tử trải Object (`...options` — Spread syntax) sao chép mọi cấu hình như `method: 'POST'`, `body: ...` sang object mới và ghi đè thuộc tính `headers` bằng đối tượng `headers` vừa bổ sung JWT ở trên.
- **Dòng 44–47 (Tự động bắt lỗi hết hạn JWT 401)**:
  - Nếu Server trả mã `401 Unauthorized` (và không phải đang ở chính API `/auth/login` gõ sai mật khẩu), hàm gọi callback `_onUnauthorized()` để đá người dùng về màn hình đăng nhập ngay lập tức, rồi ném lỗi `throw new Error(...)`.
- **Dòng 48–54**:
  - Kiểm tra header phản hồi `content-type`: nếu là JSON thì giải mã `await res.json()`, ngược lại đọc chữ `await res.text()`.
  - `res.ok` chỉ bằng `true` khi HTTP status nằm trong khoảng `200..299`. Nếu lỗi (`400`, `403`, `404`, `422`, `500`), trích xuất thông báo lỗi từ trường chuẩn `data.detail` của FastAPI rồi `throw new Error(msg)` để khối `catch` ở giao diện hiển thị Toast báo lỗi tiếng Việt rõ ràng!

```js
57: export async function downloadExport(path, fallbackFilename = 'export.csv') {
58:   const headers = new Headers();
59:   const token = getToken();
60:   if (token) headers.set('Authorization', `Bearer ${token}`);
61:   const res = await fetch(path, { headers });
62:   if (!res.ok) {
63:     throw new Error(`Không thể xuất file (HTTP ${res.status})`);
64:   }
65:   const blob = await res.blob();
66:   const disp = res.headers.get('content-disposition') || '';
67:   const m = disp.match(/filename="?([^"]+)"?/i);
68:   const filename = m ? m[1] : fallbackFilename;
69: 
70:   const url = URL.createObjectURL(blob);
71:   const a = document.createElement('a');
72:   a.href = url;
73:   a.download = filename;
74:   document.body.appendChild(a);
75:   a.click();
76:   a.remove();
77:   setTimeout(() => URL.revokeObjectURL(url), 1500);
78: }
```

- **Tại sao không dùng thẻ `<a href="/api/v1/export/readings.csv">` thông thường để tải file?**
  - Vì khi bấm thẻ `<a>` thông thường, trình duyệt **không gửi kèm header `Authorization: Bearer <JWT>`** nên sẽ bị Backend chặn lỗi `401 Unauthorized`!
- **Giải pháp kỹ thuật chuẩn (Dòng 57–78)**:
  1. Dùng `fetch(path, { headers })` có gắn `Bearer` token để tải luồng nhị phân về RAM dưới dạng **`Blob` (Binary Large Object)** (`await res.blob()`, dòng 65).
  2. Đọc header `Content-Disposition` (ví dụ `attachment; filename="readings_2026.xlsx"`) bằng biểu thức chính quy `/filename="?([^"]+)"?/i` (dòng 67) để lấy đúng tên file do Server đặt.
  3. Tạo một đường dẫn ảo nội bộ `blob:http://localhost:8000/...` trỏ vào vùng nhớ RAM đó bằng `URL.createObjectURL(blob)` (dòng 70).
  4. Tạo động một thẻ `<a>` ẩn trong DOM, gán `a.href = url`, `a.download = filename`, giả lập cú click `a.click()` để trình duyệt bật hộp thoại lưu file xuống ổ cứng, rồi xóa ngay thẻ `<a>` (`a.remove()`).
  5. Sau 1.5 giây (`setTimeout(..., 1500)`), gọi `URL.revokeObjectURL(url)` để **giải phóng vùng nhớ Blob trong RAM trình duyệt**, tránh rò rỉ bộ nhớ khi xuất file Excel lớn nhiều lần!

### 3.3. Nạp Động Thư viện Chart.js theo Mẫu Singleton Promise (Dòng 80–104)

```js
80: // ---------------- Nạp động Chart.js theo nhu cầu (On-demand Lazy Load) ----------------
81: let _chartPromise = null;
82: export function isChartLoaded() {
83:   return Boolean(globalThis.Chart);
84: }
85: 
86: export async function loadChartJs() {
87:   if (globalThis.Chart) return globalThis.Chart;
88:   if (!_chartPromise) {
89:     _chartPromise = import('/lib/vendor/chart.umd.min.js')
90:       .then((mod) => globalThis.Chart || mod.Chart || mod.default)
91:       .catch(() => new Promise((resolve, reject) => {
92:         const s = document.createElement('script');
93:         s.src = '/lib/vendor/chart.umd.min.js';
94:         s.onload = () => resolve(globalThis.Chart);
95:         s.onerror = () => reject(new Error('Không nạp được chart.umd.min.js'));
96:         document.head.appendChild(s);
97:       }))
98:       .then((C) => {
99:         window.dispatchEvent(new CustomEvent('wsn:lazy-loaded', { detail: { name: 'chart.js' } }));
100:         return C;
101:       });
102:   }
103:   return _chartPromise;
104: }
```

- **Tại sao không nhúng `<script src="/lib/vendor/chart.umd.min.js">` ngay trong `index.html`?**
  - File thư viện đồ thị `chart.umd.min.js` nặng ~200 KB (lớn gấp 10 lần toàn bộ code JS của dự án cộng lại!). Nếu người dùng mở trang chỉ để xem bảng Cảnh báo (`#/alerts`), Sơ đồ SVG (`#/topology`) hay gửi lệnh Quản trị (`#/admin`), trình duyệt **không hề cần tốn 200 KB tải và biên dịch Chart.js**!
- **Tại sao phải dùng biến `let _chartPromise = null` (Singleton Promise Pattern)?**
  - Giả sử ở màn hình Tổng quan có **5 thẻ Node** cùng xuất hiện trên màn hình một lúc. Cả 5 thẻ đều đồng thời gọi `loadChartJs()` ở cùng mili-giây thứ 0!
  - Nếu không có `_chartPromise`, trình duyệt sẽ bắn 5 request tải hay chèn 5 thẻ `<script>` trùng lặp!
  - Nhờ `if (!_chartPromise)`: Thẻ Node #1 gọi đầu tiên sẽ khởi tạo Promise tải file và gán vào `_chartPromise`. Các thẻ Node #2, #3, #4, #5 gọi ngay sau đó thấy `_chartPromise` đã khác `null` nên **dùng chung luôn chính Promise đang tải đó** (`return _chartPromise`). Kết quả: File `chart.umd.min.js` **chỉ tải qua mạng ĐÚNG 1 LẦN DUY NHẤT**, và khi tải xong cả 5 thẻ cùng nhận được class `Chart` để vẽ!
- **Cơ chế nạp kép an toàn (Dòng 89–97)**:
  - Thử nạp bằng `import('/lib/vendor/chart.umd.min.js')` trước. Vì bản build UMD của Chart.js gắn đối tượng `Chart` lên biến toàn cục `globalThis.Chart` (hoặc `mod.Chart` / `mod.default`), dòng 90 trích xuất ra.
  - Nếu một trình duyệt nào đó kén định dạng UMD qua `import()` động (vào nhánh `.catch()`), dòng 91–97 tự động dự phòng bằng cách tạo thẻ `<script src="/lib/vendor/chart.umd.min.js">` gắn vào `document.head` và chờ sự kiện `s.onload` hoàn tất!
  - **Dòng 99**: Khi nạp thành công, phát sự kiện tùy chỉnh `CustomEvent('wsn:lazy-loaded', { detail: { name: 'chart.js' } })` lên `window` để thanh Header (`app.js`) cập nhật ngay huy hiệu `Lazy: N module`!

### 3.4. Động cơ Lazy Loading Tầng 2 (`observeInViewport`) & Tầng 3 (`createCursorScroller`) (Dòng 106–178)

#### A. Tầng 2 — Quan sát phần tử lọt vào Khung nhìn Màn hình (`observeInViewport`, Dòng 106–125)

```js
106: // ---------------- Tier-2: Quan sát thẻ cuộn vào Viewport ----------------
107: export function observeInViewport(element, onVisible, rootMargin = '80px') {
108:   if (!('IntersectionObserver' in window)) {
109:     onVisible();
110:     return () => {};
111:   }
112:   let done = false;
113:   const io = new IntersectionObserver((entries) => {
114:     for (const entry of entries) {
115:       if (entry.isIntersecting && !done) {
116:         done = true;
117:         io.disconnect();
118:         onVisible();
119:         break;
120:       }
121:     }
122:   }, { rootMargin });
123:   io.observe(element);
124:   return () => io.disconnect();
125: }
```

- **Cách hoạt động của `IntersectionObserver` (API phần cứng của trình duyệt)**:
  - Ngày xưa, muốn biết người dùng cuộn tới đâu phải bắt sự kiện `window.onscroll` chạy hàng trăm lần mỗi giây và đo `getBoundingClientRect()` rất tốn CPU gây giật lag.
  - `IntersectionObserver` giao thẳng việc theo dõi khung hình cho bộ dựng hình (Compositor) của trình duyệt: **0% tốn CPU khi cuộn**, chỉ gọi callback đúng khoảnh khắc thẻ `element` chạm vào vùng nhìn thấy (Viewport)!
  - `rootMargin = '80px'`: Mở rộng ranh giới phát hiện ra trước **80 pixel** quanh mép màn hình — tức là khi người dùng cuộn còn cách thẻ Node 80px nữa mới nhìn thấy, trình duyệt đã âm thầm nạp trước biểu đồ để khi cuộn tới nơi biểu đồ hiện ra mượt tức thì!
  - **Dòng 115–119**: Ngay khi `entry.isIntersecting` bằng `true` (thẻ đã lọt vào khung nhìn) lần đầu tiên: bật chốt `done = true`, tự ngắt quan sát `io.disconnect()` (chỉ cần nạp biểu đồ 1 lần!) và gọi callback `onVisible()`.
  - **Dòng 124 (`return () => io.disconnect();`)**: Trả về hàm Closure hủy quan sát để nếu người dùng chưa kịp cuộn xuống thẻ đó mà đã bấm chuyển sang tab khác, `overview.js` sẽ hủy `io` sạch sẽ!

#### B. Tầng 3 — Cuộn Vô tận theo Con trỏ Cursor (`createCursorScroller`, Dòng 127–178)

```js
127: // ---------------- Tier-3: Cuộn vô tận theo Cursor (next_before_id) ----------------
128: export function createCursorScroller({ container, sentinel, fetchPage }) {
129:   let nextBeforeId = null;
130:   let hasMore = true;
131:   let loading = false;
132:   let destroyed = false;
133: 
134:   async function loadNext(reset = false) {
135:     if (destroyed || loading) return;
136:     if (reset) {
137:       nextBeforeId = null;
138:       hasMore = true;
139:     }
140:     if (!hasMore) return;
141:     loading = true;
142:     if (sentinel) sentinel.textContent = 'Đang tải thêm dữ liệu...';
143:     try {
144:       const res = await fetchPage(nextBeforeId);
145:       if (destroyed) return;
146:       nextBeforeId = res.next_before_id ?? null;
147:       hasMore = nextBeforeId !== null;
148:       if (sentinel) {
149:         sentinel.textContent = hasMore
150:           ? 'Cuộn xuống để tải tiếp (Cursor Pagination)...'
151:           : 'Đã hiển thị toàn bộ dữ liệu';
152:       }
153:     } catch (err) {
154:       if (sentinel) sentinel.textContent = `Lỗi tải dữ liệu: ${err.message}`;
155:     } finally {
156:       loading = false;
157:     }
158:   }
159: 
160:   let io = null;
161:   if ('IntersectionObserver' in window && sentinel) {
162:     io = new IntersectionObserver((entries) => {
163:       if (entries.some((e) => e.isIntersecting) && hasMore && !loading) {
164:         loadNext(false);
165:       }
166:     }, { root: container || null, rootMargin: '120px' });
167:     io.observe(sentinel);
168:   }
169: 
170:   return {
171:     reload: () => loadNext(true),
172:     loadMore: () => loadNext(false),
173:     destroy: () => {
174:       destroyed = true;
175:       if (io) io.disconnect();
176:     },
177:   };
178: }
```

- **Phân tích từng biến trạng thái đóng gói trong Closure (Dòng 129–132)**:
  - `nextBeforeId`: Lưu con trỏ ID nhỏ nhất của trang vừa tải (trang đầu tiên là `null` để lấy 50 bản ghi mới nhất; trang 2 gửi `before_id=<id_cuối_trang_1>` để Server chạy `WHERE id < before_id ORDER BY id DESC LIMIT 50`).
  - `hasMore`: Còn trang cũ hơn trong CSDL hay không (khi Server trả về `next_before_id: null` tức là đã chạm đáy lịch sử, `hasMore` chuyển sang `false` và dừng gọi mạng).
  - `loading`: **Khóa chống gọi trùng (Mutex/Re-entrancy Guard)**! Nếu mạng đang tải trang 2 chưa xong mà tay người dùng lăn chuột liên tục ở đáy bảng, `if (destroyed || loading) return;` chặn đứng không cho bắn lặp request trùng!
  - `destroyed`: Đánh dấu bảng đã bị hủy khi người dùng đổi bộ lọc hoặc chuyển sang tab khác. Chú ý **dòng 145 (`if (destroyed) return;`)**: Nếu request mạng đang bay dở mà người dùng đổi bộ lọc tạo scroller mới, khi request cũ trả kết quả về muộn nó thấy `destroyed === true` sẽ tự rút lui không ghi đè dữ liệu rác!
- **Dòng 160–168**: Khởi tạo `IntersectionObserver` với `{ root: container || null, rootMargin: '120px' }`:
  - Khác với Tầng 2 (`root` là cả cửa sổ trình duyệt), ở Tầng 3 `root` chính là khung cuộn `.table-scroll` (`container`) cao 460px!
  - Khi người dùng cuộn danh sách bên trong bảng còn cách đáy (`sentinel`) `120px`, `entries.some((e) => e.isIntersecting)` trả về `true` và tự động gọi `loadNext(false)` nạp tiếp 50 dòng nữa nối vào bảng!
- **Dòng 170–177**: Trả về đối tượng điều khiển gồm 3 phương thức Closure `{ reload, loadMore, destroy }`.

### 3.5. Giải mã Bitmask Cờ Cảm biến, Định dạng Dữ liệu & Chống XSS (Dòng 180–241)

```js
180: // ---------------- Formatters & Helpers ----------------
181: export const FLAG_DEFS = [
182:   { bit: 1 << 0, code: 'TEMP_HIGH', label: 'Quá nhiệt', cls: 'pill-danger' },
183:   { bit: 1 << 1, code: 'TEMP_LOW', label: 'Dưới ngưỡng', cls: 'pill-warn' },
184:   { bit: 1 << 2, code: 'SENSOR_ERR', label: 'Lỗi cảm biến', cls: 'pill-danger' },
185:   { bit: 1 << 3, code: 'HW_ALERT', label: 'Cờ HW MCP9808', cls: 'pill-warn' },
186:   { bit: 1 << 4, code: 'LATE', label: 'Gửi bù (Late)', cls: 'pill-accent' },
187:   { bit: 1 << 5, code: 'IS_RELAY', label: 'Relay', cls: 'pill-relay' },
188: ];
189: 
190: export function decodeFlags(flags = 0) {
191:   return FLAG_DEFS.filter((f) => (flags & f.bit) !== 0);
192: }
```

- **Giải thích toán tử dịch bit (`<<`) và phép AND bit (`&`) khớp 100% với Firmware C trên ESP32-H2**:
  - Để tiết kiệm từng byte trên sóng vô tuyến Zigbee 802.15.4, Firmware ESP32-H2 nén 6 trạng thái vào đúng 1 số nguyên 8-bit `uint8_t flags`:
    - `1 << 0` = `1` (`0b000001`): `TEMP_HIGH` (Vượt ngưỡng cao)
    - `1 << 1` = `2` (`0b000010`): `TEMP_LOW` (Dưới ngưỡng thấp)
    - `1 << 2` = `4` (`0b000100`): `SENSOR_ERR` (Lỗi giao tiếp I2C cảm biến MCP9808)
    - `1 << 3` = `8` (`0b001000`): `HW_ALERT` (Chân ngắt phần cứng Alert của MCP9808 kích hoạt)
    - `1 << 4` = `16` (`0b010000`): `LATE` (Bản tin lưu đệm RAM gửi bù sau khi tìm được Relay mới!)
    - `1 << 5` = `32` (`0b100000`): `IS_RELAY` (Đánh dấu nút đóng vai trò Relay Router)
  - Ví dụ nếu gói tin gửi lên `flags = 9` (`0b001001` = `8 + 1`), hàm `decodeFlags(9)` kiểm tra `(9 & f.bit) !== 0` trên từng mục và lọc ra đúng 2 huy hiệu: `TEMP_HIGH` và `HW_ALERT`!

```js
194: export function fmtTemp(v) {
195:   return (v === null || v === undefined || Number.isNaN(Number(v))) ? '--' : Number(v).toFixed(2);
196: }
197: 
198: export function fmtTime(ms) {
199:   if (!ms) return '--';
200:   const d = new Date(Number(ms));
201:   return d.toLocaleTimeString('vi-VN', { hour12: false }) + ' ' + d.toLocaleDateString('vi-VN');
202: }
203: 
204: export function fmtShortTime(ms) {
205:   if (!ms) return '--';
206:   return new Date(Number(ms)).toLocaleTimeString('vi-VN', { hour12: false });
207: }
208: 
209: export function fmtAgo(ms) {
210:   if (!ms) return 'chưa có';
211:   const diffS = Math.max(0, Math.round((Date.now() - Number(ms)) / 1000));
212:   if (diffS < 5) return 'vừa xong';
213:   if (diffS < 60) return `${diffS} giây trước`;
214:   if (diffS < 3600) return `${Math.floor(diffS / 60)} phút trước`;
215:   return `${Math.floor(diffS / 3600)} giờ trước`;
216: }
217: 
218: export function fmtHexShort(addr) {
219:   if (addr === null || addr === undefined) return '--';
220:   return '0x' + Number(addr).toString(16).toUpperCase().padStart(4, '0');
221: }
222: 
223: export function escapeHtml(str) {
224:   return String(str ?? '')
225:     .replace(/&/g, '&amp;')
226:     .replace(/</g, '&lt;')
227:     .replace(/>/g, '&gt;')
228:     .replace(/"/g, '&quot;');
229: }
230: 
231: export function showToast(message, kind = 'info') {
232:   const box = document.getElementById('toast-container');
233:   if (!box) return;
234:   const el = document.createElement('div');
235:   el.className = `toast toast-${kind}`;
236:   el.textContent = message;
237:   box.appendChild(el);
238:   setTimeout(() => {
239:     el.remove();
240:   }, 4500);
241: }
```

- **Dòng 194–196 (`fmtTemp`)**: Làm tròn nhiệt độ chính xác 2 chữ số thập phân (`25.4375` -> `'25.44'`, khớp độ phân giải $0.0625^\circ\text{C}$ của MCP9808). Chú ý kiểm tra `v === null || v === undefined` thay vì `!v`, nhờ vậy nhiệt độ `0` ($0.00^\circ\text{C}$) vẫn hiển thị `'0.00'` chứ không bị biến thành `'--'`!
- **Dòng 198–207 (`fmtTime`, `fmtShortTime`)**: Chuyển Epoch milliseconds (`gw_rx_ms`) sang giờ Việt Nam 24h (`hour12: false`), ví dụ `14:35:08 17/12/2026`.
- **Dòng 209–216 (`fmtAgo`)**: Tính khoảng thời gian tương đối thân thiện từ lần cuối thấy nút (`vừa xong`, `12 giây trước`, `3 phút trước`). `Math.max(0, ...)` phòng trường hợp đồng hồ máy tính lệch vài mili-giây không bị in ra số âm!
- **Dòng 218–221 (`fmtHexShort`)**: Định dạng địa chỉ mạng ngắn 16-bit của Zigbee (`4353` -> `toString(16)` là `'1101'`, `.padStart(4, '0')` bù đủ 4 chữ số hex -> `'0x1101'`; địa chỉ Coordinator `0` -> `'0x0000'`).
- **Dòng 223–229 (`escapeHtml`) — Bảo mật chống tấn công XSS (Cross-Site Scripting)**:
  - Khi chèn chuỗi văn bản từ mạng vào `innerHTML`, nếu chuỗi có chứa ký tự `<script>...</script>` mà không lọc sẽ bị trình duyệt thực thi mã độc! Hàm `escapeHtml` biến mọi ký tự `<`, `>`, `&`, `"` thành thực thể văn bản an toàn (`&lt;`, `&gt;`, `&amp;`, `&quot;`).
- **Dòng 231–241 (`showToast`)**: Tạo thẻ `<div class="toast toast-...">`, gán văn bản an toàn qua `el.textContent = message`, gắn vào `#toast-container` và hẹn giờ `setTimeout` tự động xóa khỏi DOM sau `4500ms` (4.5 giây).

---

## PHẦN 4: GIẢI THÍCH TỪNG DÒNG `server/app/static/js/ws.js` (119 DÒNG)

File `ws.js` cài đặt lớp `LiveSocket` theo hai mẫu thiết kế kinh điển của kỹ thuật phần mềm:
1. **Publish / Subscribe (Pub/Sub Event Bus)** bằng cấu trúc `Map<string, Set<Function>>`.
2. **Tự động kết nối lại theo cấp số nhân (Exponential Backoff Reconnection)** khi rớt Wi-Fi hoặc khởi động lại Server.

### 4.1. Khởi tạo Class `LiveSocket` & Hệ thống Đăng ký Sự kiện Pub/Sub (Dòng 1–38)

```js
1: // Kết nối WebSocket /ws/live tự động reconnect và phân phối sự kiện realtime
2: 
3: import { getToken } from './api.js';
4: 
5: class LiveSocket {
6:   constructor() {
7:     this.ws = null;
8:     this.listeners = new Map();
9:     this.shouldRun = false;
10:     this.retryMs = 1000;
11:     this.reconnectTimer = null;
12:     this.pingTimer = null;
13:     this.connected = false;
14:   }
15: 
16:   on(type, handler) {
17:     if (!this.listeners.has(type)) {
18:       this.listeners.set(type, new Set());
19:     }
20:     this.listeners.get(type).add(handler);
21:     return () => {
22:       const set = this.listeners.get(type);
23:       if (set) set.delete(handler);
24:     };
25:   }
26: 
27:   emit(type, data) {
28:     const set = this.listeners.get(type);
29:     if (set) {
30:       for (const fn of set) {
31:         try {
32:           fn(data);
33:         } catch (err) {
34:           console.error('WS handler error:', err);
35:         }
36:       }
37:     }
38:   }
```

- **Dòng 6–14 (`constructor`)**:
  - `this.ws`: Giữ đối tượng `WebSocket` gốc của trình duyệt.
  - `this.listeners = new Map()`: Bản đồ ánh xạ từ **tên loại sự kiện** (`'reading'`, `'node'`, `'alert'`, `'event'`, `'ping'`, `'command'`, `'status'`) sang một **`Set` các hàm callback** đang lắng nghe loại sự kiện đó! Tại sao một loại sự kiện lại cần cả một `Set` nhiều hàm? Vì cùng lúc **thanh Header** (`app.js`) muốn nghe sự kiện `'alert'` để cập nhật con số cảnh báo và bật Toast, đồng thời **màn hình Cảnh báo** (`alerts.js`) cũng đang mở và muốn nghe `'alert'` để chèn dòng mới vào bảng!
  - `this.shouldRun`: Cờ phân biệt giữa *"đang đăng nhập, nếu đứt mạng thì phải tự nối lại"* (`true`) với *"người dùng chủ động bấm Đăng xuất"* (`false` — không nối lại nữa).
  - `this.retryMs = 1000`: Thời gian chờ thử kết nối lại ban đầu là `1000ms` (1 giây).
- **Dòng 16–25 (`on(type, handler)`) — Tuyệt chiêu trả về hàm Unsubscribe Closure**:
  - Thêm `handler` vào `Set` tương ứng với `type`.
  - **Dòng 21–24**: Trả về một hàm mũi tên `() => { const set = this.listeners.get(type); if (set) set.delete(handler); }`.
  - Khi một màn hình View (ví dụ `overview.js`) gọi:
    `const unsub = ctx.liveSocket.on('reading', (r) => ...); cleanups.push(unsub);`
    thì lúc rời khỏi tab Tổng quan, chỉ cần gọi `unsub()` là hàm callback của tab đó được rút sạch khỏi `Set`, không còn chạy ngầm tốn CPU nữa!
- **Dòng 27–38 (`emit(type, data)`)**: Duyệt qua mọi hàm `fn` trong `Set` của `type` và gọi `fn(data)`. Việc bọc `try ... catch` quanh từng `fn(data)` cực kỳ quan trọng: nếu 1 hàm lắng nghe bị lỗi ngoại lệ, các hàm lắng nghe khác trên trang vẫn nhận được dữ liệu bình thường!

### 4.2. Quản lý Vòng đời Kết nối, Keep-alive Ping & Exponential Backoff (Dòng 40–119)

```js
40:   start() {
41:     this.shouldRun = true;
42:     this._connect();
43:   }
44: 
45:   stop() {
46:     this.shouldRun = false;
47:     clearTimeout(this.reconnectTimer);
48:     clearInterval(this.pingTimer);
49:     if (this.ws) {
50:       try {
51:         this.ws.close();
52:       } catch {}
53:       this.ws = null;
54:     }
55:     this._setStatus(false);
56:   }
57: 
58:   _setStatus(ok) {
59:     this.connected = ok;
60:     this.emit('status', { connected: ok });
61:   }
62: 
63:   _connect() {
64:     if (!this.shouldRun) return;
65:     const token = getToken();
66:     if (!token) return;
67: 
68:     const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
69:     const url = `${proto}//${location.host}/ws/live?token=${encodeURIComponent(token)}`;
70:     try {
71:       this.ws = new WebSocket(url);
72:     } catch {
73:       this._scheduleReconnect();
74:       return;
75:     }
76: 
77:     this.ws.onopen = () => {
78:       this.retryMs = 1000;
79:       this._setStatus(true);
80:       clearInterval(this.pingTimer);
81:       this.pingTimer = setInterval(() => {
82:         if (this.ws && this.ws.readyState === WebSocket.OPEN) {
83:           this.ws.send('ping');
84:         }
85:       }, 25000);
86:     };
87: 
88:     this.ws.onmessage = (ev) => {
89:       try {
90:         const msg = JSON.parse(ev.data);
91:         if (msg && msg.type) {
92:           this.emit(msg.type, msg.data);
93:           this.emit('*', msg);
94:         }
95:       } catch {}
96:     };
97: 
98:     this.ws.onclose = () => {
99:       clearInterval(this.pingTimer);
100:       this._setStatus(false);
101:       if (this.shouldRun) this._scheduleReconnect();
102:     };
103: 
104:     this.ws.onerror = () => {
105:       try {
106:         this.ws.close();
107:       } catch {}
108:     };
109:   }
110: 
111:   _scheduleReconnect() {
112:     clearTimeout(this.reconnectTimer);
113:     const wait = this.retryMs;
114:     this.retryMs = Math.min(15000, Math.round(this.retryMs * 1.6));
115:     this.reconnectTimer = setTimeout(() => this._connect(), wait);
116:   }
117: }
118: 
119: export const liveSocket = new LiveSocket();
```

- **Dòng 68–69 (Xây dựng URL WebSocket & Truyền JWT qua Query String)**:
  - Tự động chọn giao thức bảo mật `wss:` nếu web chạy trên `https:`, hoặc `ws:` nếu chạy `http:` nội bộ.
  - API `new WebSocket(url)` chuẩn của trình duyệt **không cho phép gắn HTTP Header `Authorization: Bearer` tùy ý** như `fetch()`. Vì vậy chuẩn công nghiệp là truyền JWT qua tham số truy vấn `?token=${encodeURIComponent(token)}` để FastAPI ở Backend xác thực ngay khi bắt tay nâng cấp kết nối!
- **Dòng 77–86 (`this.ws.onopen`)**:
  - Ngay khi kết nối thành công: Reset thời gian chờ `this.retryMs = 1000` về mức 1 giây ban đầu, phát sự kiện `status` `{ connected: true }` để đèn trên Header chuyển sang xanh lá `WS LIVE`.
  - Lập bộ định thời `setInterval(..., 25000)` cứ mỗi **25 giây** gửi gói `'ping'` nhẹ lên Server để giữ kết nối TCP không bị Router Wi-Fi hoặc Reverse Proxy (Nginx) cắt do nhàn rỗi (Idle Timeout).
- **Dòng 88–96 (`this.ws.onmessage`)**:
  - Mỗi khi Gateway ESP32-C6 gửi dữ liệu mới lên Server, Server đẩy xuống một chuỗi JSON dạng `{"type": "reading", "data": {...}}`.
  - Hàm giải mã `JSON.parse(ev.data)` và phân phối tới kênh chuyên biệt `this.emit(msg.type, msg.data)` đồng thời phát lên kênh vạn năng `this.emit('*', msg)`.
- **Dòng 98–116 (Thuật toán Tự động Kết nối lại Exponential Backoff)**:
  - Khi rớt mạng hoặc Server khởi động lại (`onclose`), nếu `this.shouldRun` vẫn là `true`, gọi `_scheduleReconnect()`.
  - Công thức dòng 114: `this.retryMs = Math.min(15000, Math.round(this.retryMs * 1.6));`
    - Lần đứt 1: chờ **1000 ms** (1.0s)
    - Lần đứt 2: chờ **1600 ms** (1.6s)
    - Lần đứt 3: chờ **2560 ms** (2.56s)
    - Lần đứt 4: chờ **4096 ms** (4.1s) ... tăng dần theo hệ số $\times 1.6$ và chạm trần tối đa **15000 ms (15 giây)**.
  - **Ý nghĩa kỹ thuật**: Nếu mạng vừa chập chờn thoáng qua thì chỉ 1 giây sau đã nối lại ngay; nhưng nếu Server đang bảo trì 5 phút, trình duyệt tự giãn thưa chu kỳ thử lại ra 15 giây/lần để không tự "tấn công DDoS" làm nghẽn Server và không hao pin laptop/điện thoại!
- **Dòng 119 (`export const liveSocket = new LiveSocket();`)**: Xuất ra một thực thể duy nhất (**Singleton Instance**) dùng chung cho toàn bộ ứng dụng.

---

## PHẦN 5: GIẢI THÍCH TỪNG DÒNG `server/app/static/js/app.js` (260 DÒNG)

File `app.js` là "Nhạc trưởng" khởi động ứng dụng, điều phối giao diện Sáng/Tối, xác thực người dùng RBAC (`admin` / `viewer`) và vận hành **Bộ định tuyến Lazy Loading Tầng 1 (Route/Tab Code-Splitting)**.

### 5.1. Bảng Ánh xạ Dynamic `import()` Tầng 1 & Bộ đếm Module Lazy (Dòng 1–41)

```js
1: // Khởi tạo SPA, xác thực JWT và Tier-1 Route/Tab Code-Splitting bằng dynamic import()
2: 
3: import {
4:   apiFetch,
5:   clearAuth,
6:   getStoredUser,
7:   getToken,
8:   isChartLoaded,
9:   setAuth,
10:   setUnauthorizedHandler,
11:   showToast,
12: } from './api.js';
13: import { liveSocket } from './ws.js';
14: 
15: const VIEW_LOADERS = {
16:   overview: () => import('./views/overview.js'),
17:   node_detail: () => import('./views/node_detail.js'),
18:   topology: () => import('./views/topology.js'),
19:   alerts: () => import('./views/alerts.js'),
20:   network: () => import('./views/network.js'),
21:   admin: () => import('./views/admin.js'),
22: };
23: 
24: const loadedModules = new Set(['core']);
25: let currentUser = null;
26: let activeCleanup = null;
27: let routeSeq = 0;
```

- **Phân tích cực sâu Tầng 1 Lazy Loading ở dòng 15–22 (`VIEW_LOADERS`)**:
  - Hãy so sánh **Static Import** ở dòng 3–13 (`import { ... } from './api.js'`) với **Dynamic Import** ở dòng 16–21 (`() => import('./views/topology.js')`):
    - Các lệnh `import ... from ...` ở đầu file là **tĩnh**: trình duyệt tải ngay lập tức lúc mở trang. Ở đây chỉ tải `api.js` và `ws.js` (cực nhẹ, tổng cộng chưa tới 12 KB!).
    - Trong `VIEW_LOADERS`, mỗi thuộc tính **KHÔNG** gọi `import(...)` ngay, mà lưu một **hàm mũi tên chưa chạy** `() => import('./views/topology.js')`!
    - Khi mới vào trang `#/overview`, trình duyệt **chỉ tải duy nhất `overview.js`**. Toàn bộ 5 file còn lại (`node_detail.js`, `topology.js`, `alerts.js`, `network.js`, `admin.js`) **chưa hề tồn tại trên tab Network của trình duyệt (0 byte băng thông)**!
    - Đúng khoảnh khắc người dùng bấm vào tab *"Sơ đồ Topology Đa chặng"*, hàm `VIEW_LOADERS['topology']()` mới được kích hoạt -> trình duyệt gửi 1 HTTP GET tải `/js/views/topology.js`, biên dịch ES Module, lưu vào bộ nhớ đệm Module Map của trình duyệt (các lần bấm quay lại tab Topology sau đó lấy ngay từ RAM trong 0ms không cần tải lại!).
- **Dòng 24–27 (Các biến trạng thái cấp ứng dụng)**:
  - `loadedModules = new Set(['core'])`: Tập hợp ghi nhận các module đã nạp để hiển thị lên huy hiệu `#lazy-status`.
  - `let currentUser = null`: Thông tin `{ username, role }` của phiên hiện tại.
  - `let activeCleanup = null`: Giữ con trỏ tới **hàm dọn dẹp Closure** do màn hình View hiện tại trả về!
  - `let routeSeq = 0`: Số thứ tự phiên chuyển hướng dùng để **chống lỗi Race Condition** khi người dùng bấm chuyển nhiều tab liên tiếp cực nhanh.

```js
29: function updateLazyBadge() {
30:   const el = document.getElementById('lazy-status');
31:   if (!el) return;
32:   const mods = Array.from(loadedModules);
33:   if (isChartLoaded() && !mods.includes('chart.js')) mods.push('chart.js');
34:   el.textContent = `Lazy: ${mods.length} module`;
35:   el.title = `Các module đã nạp theo yêu cầu: ${mods.join(', ')}`;
36: }
37: 
38: window.addEventListener('wsn:lazy-loaded', (e) => {
39:   if (e.detail && e.detail.name) loadedModules.add(e.detail.name);
40:   updateLazyBadge();
41: });
```

- **Dòng 29–41**: Mỗi khi nạp thêm một View hoặc khi `api.js` nạp xong `chart.js` (bắn sự kiện `'wsn:lazy-loaded'`), huy hiệu trên thanh Topbar tự động tăng số đếm (ví dụ `Lazy: 3 module` với tooltip `"Các module đã nạp theo yêu cầu: core, overview, chart.js"`). Bạn có thể mở F12 -> tab Network và quan sát con số này nhảy trực tiếp khi thao tác!

### 5.2. Chuyển đổi Dark/Light Theme & Cập nhật Bộ đếm Cảnh báo Header (Dòng 43–73)

```js
43: // ---------------- Giao diện Sáng / Tối ----------------
44: function initTheme() {
45:   const saved = localStorage.getItem('wsn_theme') || 'dark';
46:   applyTheme(saved);
47:   document.getElementById('theme-toggle')?.addEventListener('click', () => {
48:     const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
49:     applyTheme(next);
50:   });
51: }
52: 
53: function applyTheme(theme) {
54:   document.documentElement.setAttribute('data-theme', theme);
55:   localStorage.setItem('wsn_theme', theme);
56:   const btn = document.getElementById('theme-toggle');
57:   if (btn) btn.textContent = theme === 'dark' ? 'Giao diện Sáng' : 'Giao diện Tối';
58:   window.dispatchEvent(new CustomEvent('wsn:theme', { detail: { theme } }));
59: }
60: 
61: // ---------------- Cảnh báo trên thanh Header ----------------
62: async function refreshAlertCounter() {
63:   if (!currentUser) return;
64:   try {
65:     const res = await apiFetch('/api/v1/alerts?state=open&limit=100');
66:     const cnt = (res.items || []).length;
67:     const badge = document.getElementById('header-alert-badge');
68:     if (badge) {
69:       badge.textContent = `${cnt} Cảnh báo`;
70:       badge.className = cnt > 0 ? 'pill pill-danger' : 'pill pill-ok';
71:     }
72:   } catch {}
73: }
```

- **Dòng 44–59 (`initTheme`, `applyTheme`)**:
  - `document.documentElement` chính là thẻ gốc `<html>`. Khi gọi `setAttribute('data-theme', theme)`, bộ biến màu CSS ở `app.css` chuyển đổi ngay lập tức, đồng thời lưu lựa chọn vào `localStorage` khóa `'wsn_theme'`.
  - Nhãn nút bấm hiển thị hành động tiếp theo: đang ở nền Tối thì nút ghi `"Giao diện Sáng"`, đang ở nền Sáng thì nút ghi `"Giao diện Tối"`.
- **Dòng 62–73 (`refreshAlertCounter`)**: Gọi `GET /api/v1/alerts?state=open&limit=100` để đếm số cảnh báo đang mở (`state=open`) trên toàn mạng và đổi màu huy hiệu `#header-alert-badge` trên Header.

### 5.3. Bộ Định tuyến Hash Router & Vòng đời `mount` / `activeCleanup` (Dòng 75–128)

```js
75: // ---------------- Điều hướng Tab (Tier-1 Lazy Loading) ----------------
76: function parseRoute() {
77:   const hash = (location.hash || '#/overview').replace(/^#\/?/, '');
78:   const parts = hash.split('/').filter(Boolean);
79:   const head = parts[0] || 'overview';
80:   if (head === 'node') {
81:     return { view: 'node_detail', params: { nodeId: Number(parts[1] || 1) || 1 } };
82:   }
83:   if (VIEW_LOADERS[head]) {
84:     return { view: head, params: {} };
85:   }
86:   return { view: 'overview', params: {} };
87: }
```

- **Giải thích cách phân tích URL Hash `parseRoute()` (Dòng 76–87)**:
  - Giả sử URL là `http://127.0.0.1:8000/#/node/3`:
    - `location.hash` là `'#/node/3'`.
    - `.replace(/^#\/?/, '')` cắt bỏ dấu `#` và dấu `/` ở đầu -> còn `'node/3'`.
    - `.split('/').filter(Boolean)` tách thành mảng `['node', '3']`.
    - `head = parts[0]` là `'node'` -> khớp nhánh `if (head === 'node')` ở dòng 80 -> trả về `{ view: 'node_detail', params: { nodeId: 3 } }`!
  - Nếu URL là `#/topology` -> `head` là `'topology'` -> có trong `VIEW_LOADERS` -> trả về `{ view: 'topology', params: {} }`.
  - Nếu người dùng gõ một đường dẫn lạ không tồn tại (ví dụ `#/abcxyz`) -> dòng 86 an toàn đưa về trang mặc định `{ view: 'overview', params: {} }`.

```js
89: async function navigate() {
90:   if (!currentUser) return;
91:   const seq = ++routeSeq;
92:   const { view, params } = parseRoute();
93: 
94:   document.querySelectorAll('.tab-link').forEach((a) => {
95:     a.classList.toggle('active', a.dataset.tab === view);
96:   });
97: 
98:   if (typeof activeCleanup === 'function') {
99:     try {
100:       activeCleanup();
101:     } catch (e) {
102:       console.error(e);
103:     }
104:     activeCleanup = null;
105:   }
106: 
107:   const root = document.getElementById('view-root');
108:   if (!loadedModules.has(view)) {
109:     root.innerHTML = `<div class="loading-box">Đang nạp động module <code>${view}.js</code>...</div>`;
110:   }
111: 
112:   try {
113:     const mod = await VIEW_LOADERS[view]();
114:     if (seq !== routeSeq) return;
115:     loadedModules.add(view);
116:     updateLazyBadge();
117:     root.innerHTML = '';
118:     activeCleanup = await mod.mount(root, {
119:       user: currentUser,
120:       isAdmin: currentUser.role === 'admin',
121:       params,
122:       liveSocket,
123:       refreshAlertCounter,
124:     });
125:   } catch (err) {
126:     root.innerHTML = `<div class="panel"><div class="form-error">Không thể tải trang ${view}: ${err.message}</div></div>`;
127:   }
128: }
```

- **Giải thích từng bước cực kỳ chuẩn mực của hàm `navigate()` (Dòng 89–128)**:
  1. **Dòng 91 (`const seq = ++routeSeq;`) & Dòng 114 (`if (seq !== routeSeq) return;`)**:
     - Giả sử mạng chậm, sinh viên bấm tab *Topology* (`routeSeq` tăng lên `1`, đang chờ tải `topology.js`), chưa đầy 0.1 giây sau đổi ý bấm sang tab *Alerts* (`routeSeq` tăng lên `2`). Nếu `topology.js` tải xong sau, câu lệnh `if (seq !== routeSeq) return;` phát hiện `1 !== 2` sẽ **hủy bỏ ngay lần vẽ cũ**, đảm bảo màn hình không bao giờ bị vẽ đè sai tab!
  2. **Dòng 94–96**: Duyệt 6 thẻ `.tab-link`, dùng `classList.toggle('active', điều_kiện)` để bật gạch chân xanh cho đúng tab hiện tại và tắt ở 5 tab kia.
  3. **Dòng 98–105 (Dọn dẹp View cũ)**: Trước khi chuyển sang màn hình mới, nếu màn hình cũ có để lại hàm dọn dẹp `activeCleanup`, gọi ngay `activeCleanup()` để gỡ WebSocket listeners, hủy Chart.js, ngắt IntersectionObserver và xóa timer của màn hình cũ!
  4. **Dòng 108–110**: Nếu module này chưa từng nạp lần nào (`!loadedModules.has(view)`), hiện thông báo `"Đang nạp động module xxx.js..."`. (Nếu đã nạp từ lần trước rồi thì bỏ qua bước này để chuyển tab tức thì không nháy chữ!).
  5. **Dòng 113 (`const mod = await VIEW_LOADERS[view]();`)**: Thực thi **Dynamic `import()` Tầng 1**! Biến `mod` nhận được đối tượng Namespace của file View đó (chứa hàm `export async function mount(root, ctx)`).
  6. **Dòng 118–124 (`activeCleanup = await mod.mount(root, ctx)`)**: Gọi hàm `mount` của View, truyền vào thẻ `<main id="view-root">` cùng gói ngữ cảnh `ctx` (`user`, cờ phân quyền nhanh `isAdmin`, tham số URL `params`, kênh `liveSocket`, và hàm `refreshAlertCounter`), đồng thời hứng lấy hàm dọn dẹp trả về cất vào `activeCleanup` cho lần chuyển tab sau!

### 5.4. Đăng nhập, Phân quyền Hiển thị RBAC, Sự kiện Toàn cục & Khởi chạy `boot()` (Dòng 130–260)

```js
131: function showLogin() {
132:   currentUser = null;
133:   liveSocket.stop();
134:   if (typeof activeCleanup === 'function') {
135:     try { activeCleanup(); } catch {}
136:     activeCleanup = null;
137:   }
138:   document.getElementById('app-shell')?.classList.add('hidden');
139:   document.getElementById('login-overlay')?.classList.remove('hidden');
140: }
141: 
142: function showApp(user) {
143:   currentUser = user;
144:   document.getElementById('login-overlay')?.classList.add('hidden');
145:   document.getElementById('app-shell')?.classList.remove('hidden');
146: 
147:   const userLbl = document.getElementById('user-label');
148:   const roleBadge = document.getElementById('role-badge');
149:   const adminTab = document.getElementById('nav-admin-tab');
150:   if (userLbl) userLbl.textContent = user.username;
151:   if (roleBadge) {
152:     roleBadge.textContent = user.role.toUpperCase();
153:     roleBadge.className = `role-badge ${user.role === 'admin' ? 'role-admin' : 'role-viewer'}`;
154:   }
155:   if (adminTab) {
156:     adminTab.textContent = user.role === 'admin' ? 'Quản trị Từ xa' : 'Cấu hình (Chỉ xem)';
157:   }
158: 
159:   liveSocket.start();
160:   refreshAlertCounter();
161:   updateLazyBadge();
162:   navigate();
163: }
```

- **Dòng 131–140 (`showLogin`)**: Khi chưa đăng nhập hoặc vừa bấm Đăng xuất: dừng ngay kênh WebSocket (`liveSocket.stop()`), dọn dẹp View đang mở (`activeCleanup()`), giấu khung ứng dụng `#app-shell` và hiện màn hình `#login-overlay`.
- **Dòng 142–163 (`showApp(user)`)**:
  - Ẩn màn hình đăng nhập, mở khung ứng dụng chính.
  - Cập nhật tên người dùng, màu huy hiệu vai trò (`ADMIN` tím hoặc `VIEWER` xanh) và đổi tên tab thứ 6 theo quyền (`Quản trị Từ xa` cho `admin`, `Cấu hình (Chỉ xem)` cho `viewer`).
  - Khởi động kênh WebSocket (`liveSocket.start()`), tải số cảnh báo Header, cập nhật huy hiệu Lazy và gọi `navigate()` để nạp màn hình đầu tiên!

```js
165: function bindGlobalEvents() {
166:   setUnauthorizedHandler(() => {
167:     clearAuth();
168:     showLogin();
169:   });
170: 
171:   window.addEventListener('hashchange', () => navigate());
172: 
173:   document.getElementById('logout-btn')?.addEventListener('click', () => {
174:     clearAuth();
175:     showLogin();
176:   });
177: 
178:   document.getElementById('login-form')?.addEventListener('submit', async (ev) => {
179:     ev.preventDefault();
180:     const errBox = document.getElementById('login-error');
181:     const btn = document.getElementById('login-submit');
182:     const username = document.getElementById('login-username').value.trim();
183:     const password = document.getElementById('login-password').value;
184:     errBox.classList.add('hidden');
185:     btn.disabled = true;
186:     try {
187:       const res = await apiFetch('/api/v1/auth/login', {
188:         method: 'POST',
189:         body: JSON.stringify({ username, password }),
190:       });
191:       const user = { username: res.username || username, role: res.role };
192:       setAuth(res.access_token, user);
193:       showApp(user);
194:     } catch (err) {
195:       errBox.textContent = err.message;
196:       errBox.classList.remove('hidden');
197:     } finally {
198:       btn.disabled = false;
199:     }
200:   });
```

- **Dòng 166–176**: Gắn hook tự đăng xuất khi gặp HTTP 401, gắn sự kiện `window` `'hashchange'` mỗi khi URL sau dấu `#` đổi, và gắn sự kiện nút Đăng xuất.
- **Dòng 178–200 (Xử lý Form Đăng nhập)**:
  - **Dòng 179 (`ev.preventDefault()`)**: Bắt buộc! Ngăn hành vi mặc định của HTML là tải lại cả trang web khi submit form.
  - Khóa tạm nút `btn.disabled = true` trong lúc chờ mạng, gửi `POST /api/v1/auth/login` kèm JSON `{ username, password }`.
  - Nếu thành công: Lưu `access_token` (JWT) + `user` vào `localStorage` qua `setAuth(...)` rồi chuyển vào `showApp(user)`. Nếu sai mật khẩu: hiện thông báo lỗi màu đỏ vào `#login-error`. Khối `finally` đảm bảo mở khóa lại nút bấm `btn.disabled = false` dù thành công hay thất bại!

```js
202:   liveSocket.on('status', ({ connected }) => {
203:     const badge = document.getElementById('ws-badge');
204:     const txt = document.getElementById('ws-text');
205:     if (!badge || !txt) return;
206:     badge.className = connected ? 'pill pill-ok' : 'pill pill-warn';
207:     txt.textContent = connected ? 'WS LIVE' : 'WS Đang kết nối lại...';
208:   });
209: 
210:   liveSocket.on('alert', (a) => {
211:     refreshAlertCounter();
212:     if (a && a.state === 'open' && !a.acked) {
213:       showToast(`Cảnh báo [${a.type}] Node ${a.node_id}: ${a.message}`, 'danger');
214:     }
215:   });
216: 
217:   liveSocket.on('event', (e) => {
218:     if (!e) return;
219:     if (e.type === 'relay_lost') {
220:       showToast(`MẤT RELAY Node ${e.node_id}: ${e.detail}`, 'danger');
221:     } else if (e.type === 'route_changed') {
222:       showToast(`Định tuyến lại Node ${e.node_id}: ${e.detail}`, 'warn');
223:     } else if (e.type === 'relay_recovered') {
224:       showToast(`Relay Node ${e.node_id} đã hoạt động trở lại`, 'ok');
225:     }
226:   });
227: 
228:   liveSocket.on('command', (c) => {
229:     if (!c) return;
230:     if (c.status === 'ok') {
231:       showToast(`Lệnh #${c.cmd_id} (${c.type}) hoàn tất thành công`, 'ok');
232:     } else if (c.status === 'fail' || c.status === 'timeout') {
233:       showToast(`Lệnh #${c.cmd_id} (${c.type}) ${c.status}: ${c.detail || ''}`, 'warn');
234:     }
235:   });
236: }
```

- **Dòng 202–235 (4 Trình lắng nghe WebSocket toàn cục sống suốt phiên làm việc)**:
  - Dù người dùng đang đứng ở bất kỳ tab nào, hệ thống vẫn cập nhật đèn `WS LIVE` (dòng 202), cập nhật số đếm cảnh báo Header + bật Toast đỏ khi có cảnh báo mới mở (dòng 210), bật Toast báo động trực tiếp khi **MẤT RELAY / Định tuyến lại tự chữa lành / Relay hồi phục** (dòng 217 — cực kỳ ấn tượng khi demo kịch bản T6 rút nguồn Relay trước hội đồng!), và báo Toast kết quả khi lệnh điều khiển từ xa được Gateway ESP32-C6 thực thi xong (`status === 'ok'` / `'fail'` / `'timeout'`, dòng 228).

```js
238: async function boot() {
239:   initTheme();
240:   bindGlobalEvents();
241:   const token = getToken();
242:   if (!token) {
243:     showLogin();
244:     return;
245:   }
246:   try {
247:     const me = await apiFetch('/api/v1/auth/me');
248:     showApp(me);
249:   } catch {
250:     const cached = getStoredUser();
251:     if (cached && getToken()) {
252:       showApp(cached);
253:     } else {
254:       clearAuth();
255:       showLogin();
256:     }
257:   }
258: }
259: 
260: boot();
```

- **Dòng 238–260 (`boot()` — Quy trình khởi động 4 bước của ứng dụng)**:
  1. Áp dụng giao diện Sáng/Tối đã lưu (`initTheme()`).
  2. Đăng ký toàn bộ sự kiện toàn cục (`bindGlobalEvents()`).
  3. Kiểm tra `getToken()` trong `localStorage`: nếu chưa có token thì mở ngay màn hình đăng nhập `showLogin()`.
  4. Nếu đã có token từ lần truy cập trước: gọi `GET /api/v1/auth/me` để xác thực lại với Backend xem token còn hạn không và quyền hiện tại là gì.
     - Nếu token đã hết hạn (Server trả `401`), `apiFetch` đã tự gọi `_onUnauthorized` xóa token -> `getToken()` ở dòng 251 bằng rỗng -> vào nhánh `else` về màn hình đăng nhập sạch sẽ.
     - Nếu Server chỉ tạm thời nghẽn mạng (lỗi mạng không phải 401, `getToken()` vẫn còn), ứng dụng khéo léo dùng tạm thông tin `cached` trong `localStorage` để mở khung Dashboard trước!

---

> **Tổng kết Bài 01**: Bạn đã nắm trọn vẹn kiến trúc bộ khung SPA gồm `index.html`, hệ thống biến CSS Theme `app.css`, lớp giao tiếp API & động cơ Lazy Loading `api.js`, kênh sự kiện thời gian thực `ws.js` và bộ định tuyến Code-Splitting `app.js`. Tiếp theo, hãy mở **Bài 02 (`02_views_6_man_hinh_giao_dien_lazy_load.md`)** để đi sâu vào từng dòng code của cả **6 màn hình chức năng**!
