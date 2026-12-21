# BÀI 02: GIẢI THÍCH TỪNG DÒNG 6 MÀN HÌNH GIAO DIỆN (VIEWS) — LAZY LOADING TẦNG 2, TẦNG 3 & ĐỒ HỌA SVG ĐA CHẶNG

> **Phạm vi tài liệu này**: Đi sâu giải thích **từng dòng code từ đầu đến cuối (không bỏ sót bất kỳ hàm hay thành phần nào)** của toàn bộ 6 module màn hình bên trong thư mục `server/app/static/js/views/`:
> 1. `overview.js` (296 dòng) — Tổng quan 5 Node & **Lazy Loading Tầng 2 (Viewport Mini-Charts)**
> 2. `node_detail.js` (563 dòng) — Biểu đồ Downsample 5 đường, Mô hình Pin T7, Xuất CSV/XLSX & **Lazy Loading Tầng 3 (Cursor Infinite Scroll)**
> 3. `topology.js` (289 dòng) — **Đồ họa Vector SVG Cây/Mesh Đa chặng**, Tọa độ hình học, Nhãn RSSI/LQI & Cảnh báo Mất Relay T6
> 4. `alerts.js` (322 dòng) — Bảng Cảnh báo Hysteresis (Ack) & Timeline Sự kiện dùng **Lazy Loading Tầng 3 Kép**
> 5. `network.js` (300 dòng) — Đánh giá PDR theo khoảng trống `seq`, Biểu đồ cột trục kép PDR/LQI & Phân vị độ trễ RTT Ping (`P50`/`P95`)
> 6. `admin.js` (367 dòng) — Quản trị Từ xa RBAC: Ngưỡng nhiệt độ, `set_config`, `Permit Join` & Theo dõi Vòng đời Lệnh Downlink

---

## QUY ƯỚC KIẾN TRÚC CHUNG CỦA MỌI MODULE VIEW (`mount` & `cleanup`)

Trước khi đọc từng file, bạn hãy nhận diện **"Hợp đồng Giao diện" (Module Interface Contract)** thống nhất của cả 6 file trong `views/`:

```js
export async function mount(root, ctx) {
  // 1. Khởi tạo biến trạng thái cục bộ của màn hình + mảng cleanups = []
  // 2. Dựng khung HTML ban đầu vào root.innerHTML = `...`
  // 3. Khai báo các hàm render, nạp dữ liệu API, gắn addEventListener
  // 4. Đăng ký nhận tin thời gian thực: cleanups.push(ctx.liveSocket.on(...))
  // 5. Tải dữ liệu lần đầu: await load...()
  // 6. Trả về hàm Closure dọn dẹp khi người dùng chuyển sang tab khác:
  return () => {
    for (const fn of cleanups) fn();
    // Hủy thêm Chart.js, IntersectionObserver scroller, clearTimeout nếu có
  };
}
```

- **`root`**: Chính là thẻ DOM `<main id="view-root">` mà `app.js` truyền vào. View chỉ thao tác bên trong phạm vi màn hình của mình.
- **`ctx` (Context Object)**: Chứa `{ user, isAdmin, params, liveSocket, refreshAlertCounter }` do `app.js` cung cấp.
- **Giá trị trả về (`return () => { ... }`)**: Một hàm **Closure** giữ tham chiếu tới mảng `cleanups`, các biểu đồ `Chart`, các bộ cuộn `scroller` và bộ hẹn giờ `timer`. Ngay khi người dùng rời tab, `app.js` gọi hàm này để thu hồi 100% tài nguyên RAM và CPU!

---

## PHẦN 1: MÀN HÌNH TỔNG QUAN — `views/overview.js` (296 DÒNG)

Đây là màn hình trang chủ (`#/overview`) hiển thị 4 chỉ số KPI toàn mạng và lưới 5 thẻ cảm biến Zigbee, đồng thời trình diễn **Lazy Loading Tầng 2 (Viewport Lazy Loading)**.

### 1.1. Import & Cấu hình Mặc định 5 Nút Chuẩn Đề tài (Dòng 1–22)

```js
1: // View Tổng quan 5 Node — Áp dụng Tier-2 Viewport Lazy Loading cho biểu đồ mini của từng thẻ Node
2: 
3: import {
4:   apiFetch,
5:   decodeFlags,
6:   escapeHtml,
7:   fmtAgo,
8:   fmtHexShort,
9:   fmtShortTime,
10:   fmtTemp,
11:   loadChartJs,
12:   observeInViewport,
13: } from '../api.js';
14: 
15: const EXPECTED_DEFAULTS = [
16:   { node_id: 1, role: 'relay', hops: 1, parent_node_id: 0 },
17:   { node_id: 2, role: 'relay', hops: 1, parent_node_id: 0 },
18:   { node_id: 3, role: 'leaf', hops: 2, parent_node_id: 1 },
19:   { node_id: 4, role: 'leaf', hops: 2, parent_node_id: 2 },
20:   { node_id: 5, role: 'leaf', hops: 2, parent_node_id: 2 },
21: ];
```

- **Dòng 15–21 (`EXPECTED_DEFAULTS`)**: Định nghĩa cấu hình mặc định của mạng 5 nút cảm biến chuẩn:
  - Node 1, 2: `relay` (ESP32-H2 Zigbee Router), `hops: 1`, nối trực tiếp về Gateway Coordinator (`parent_node_id: 0`).
  - Node 3: `leaf` (Sleepy End Device), `hops: 2`, đi qua Relay #1.
  - Node 4, 5: `leaf` (Sleepy End Device), `hops: 2`, đi qua Relay #2.
  - **Tại sao cần `EXPECTED_DEFAULTS`?** Khi hệ thống mới cài đặt lần đầu và CSDL đang trống rỗng (chưa bật nguồn mạch ESP32), thay vì hiện một trang trắng trơn khó hiểu, giao diện vẫn dựng sẵn đủ 5 khung thẻ Node ở trạng thái *"Chưa kết nối"* để kỹ sư biết ngay nút nào đã lên sóng, nút nào chưa!

### 1.2. Hàm `mount()`, Trạng thái Cục bộ & Khung HTML KPI (Dòng 23–67)

```js
23: export async function mount(root, ctx) {
24:   const cleanups = [];
25:   const charts = new Map(); // node_id -> Chart instance
26:   const nodesMap = new Map();
27:   let gwInfo = null;
28: 
29:   root.innerHTML = `
30:     <div class="kpi-grid" id="ov-kpis">
...
51:     </div>
52: 
53:     <div class="panel">
...
65:       <div class="nodes-grid" id="ov-nodes-grid"></div>
66:     </div>
67:   `;
```

- **Dòng 24–27**:
  - `cleanups = []`: Mảng chứa toàn bộ các hàm hủy lắng nghe WebSocket và hàm hủy `IntersectionObserver`.
  - `charts = new Map()`: Ánh xạ `node_id` (số nguyên `1..5`) -> đối tượng biểu đồ `Chart` của thẻ đó. Dùng `const` vì ta chỉ gọi `charts.set(...)`, `charts.get(...)`, `charts.clear()`, không bao giờ gán lại biến `charts`.
  - `nodesMap = new Map()`: Lưu dữ liệu trạng thái mới nhất của từng `node_id`.
  - `let gwInfo = null`: Dùng `let` vì sẽ được gán lại bằng object thông tin Gateway ESP32-C6 sau khi gọi API `/api/v1/topology`.
- **Dòng 29–67**: Dựng lưới 4 ô KPI (`#kpi-online`, `#kpi-avg-temp`, `#kpi-multihop`, `#kpi-alerts`) và khung lưới trống `#ov-nodes-grid` chờ lắp các thẻ cảm biến.

### 1.3. Tính toán KPI Toàn mạng & Vẽ Huy hiệu Cờ Trạng thái (Dòng 69–119)

```js
69:   function parentLabel(n) {
70:     if (n.parent_node_id === 0) return 'Gateway #0 (C6)';
71:     if (n.parent_node_id) return `Relay #${n.parent_node_id}`;
72:     if (n.parent_short !== null && n.parent_short !== undefined) return fmtHexShort(n.parent_short);
73:     return n.role === 'relay' ? 'Gateway #0' : '--';
74:   }
75: 
76:   function renderKpis() {
77:     const all = Array.from(nodesMap.values());
78:     const online = all.filter((n) => n.online);
79:     const temps = online.map((n) => n.last_temp_c).filter((t) => t !== null && t !== undefined);
80:     const multiHop = all.filter((n) => (n.hops || 0) >= 2);
81:     const alertCount = all.reduce((acc, n) => acc + (n.open_alerts ? n.open_alerts.length : 0), 0);
82: 
83:     document.getElementById('kpi-online').textContent = `${online.length} / ${Math.max(5, all.length)}`;
84:     if (gwInfo) {
85:       const ch = gwInfo.channel ? `CH ${gwInfo.channel}` : 'CH --';
86:       const pan = gwInfo.pan_id ? `0x${Number(gwInfo.pan_id).toString(16).toUpperCase()}` : '--';
87:       document.getElementById('kpi-gw-sub').textContent = `${gwInfo.gw_id} (${gwInfo.online ? 'Online' : 'Chờ sync'}) · PAN ${pan} · ${ch}`;
88:     }
89: 
90:     if (temps.length > 0) {
91:       const avg = temps.reduce((a, b) => a + b, 0) / temps.length;
92:       const mn = Math.min(...temps);
93:       const mx = Math.max(...temps);
94:       document.getElementById('kpi-avg-temp').textContent = `${avg.toFixed(2)} °C`;
95:       document.getElementById('kpi-minmax-temp').textContent = `Thấp nhất ${mn.toFixed(2)}°C · Cao nhất ${mx.toFixed(2)}°C`;
96:     } else {
97:       document.getElementById('kpi-avg-temp').textContent = '-- °C';
98:       document.getElementById('kpi-minmax-temp').textContent = 'Chưa có số đo trực tuyến';
99:     }
100: 
101:     document.getElementById('kpi-multihop').textContent = `${multiHop.length} node`;
102:     const alertEl = document.getElementById('kpi-alerts');
103:     alertEl.textContent = String(alertCount);
104:     alertEl.style.color = alertCount > 0 ? 'var(--danger)' : 'var(--ok)';
105:   }
```

- **Phân tích chuỗi xử lý mảng mẫu mực trong `renderKpis()` (Dòng 76–105)**:
  - Dòng 77: `Array.from(nodesMap.values())` chuyển bộ lặp của `Map` thành mảng JS chuẩn `all`.
  - Dòng 78: `.filter((n) => n.online)` lọc ra các nút đang trực tuyến.
  - Dòng 79: Chỉ lấy nhiệt độ từ các nút **đang trực tuyến** (`online.map(...)`) và khác `null`/`undefined` (tránh lấy số đo cũ từ hôm qua của một nút đã tắt nguồn đem tính trung bình hiện tại!).
  - Dòng 81: `.reduce((acc, n) => acc + ..., 0)` cộng dồn số cảnh báo đang mở (`open_alerts.length`) của cả 5 nút, khởi đầu biến tích lũy `acc = 0`.
  - Dòng 91–93: Tính trung bình cộng `avg`, giá trị nhỏ nhất `Math.min(...temps)` và lớn nhất `Math.max(...temps)`. Toán tử trải mảng `...temps` (Spread) biến mảng `[25.4, 27.2, 26.1]` thành danh sách đối số rời `Math.min(25.4, 27.2, 26.1)`.
- **Dòng 107–119 (`cardBadgesHtml(n)`)**:
  - Giải mã bitmask `n.last_reading.flags` qua `decodeFlags(...)`, bỏ qua cờ `IS_RELAY` (vì vai trò Relay đã có huy hiệu riêng trên tiêu đề thẻ), kết hợp với mảng `n.open_alerts` bằng cú pháp gộp mảng `[...alerts, ...flagPills].join('')`. Nếu không có cảnh báo hay cờ bất thường nào thì hiện nhãn êm dịu `<span class="pill pill-muted">Bình thường</span>`.

### 1.4. Kỹ thuật Cập nhật DOM Từng Vùng (`data-slot`) Không Phá Hủy `<canvas>` (Dòng 121–161)

```js
121:   function updateCardDom(card, n) {
122:     const hasAlert = (n.open_alerts && n.open_alerts.length > 0);
123:     card.className = `node-card ${hasAlert ? 'has-alert' : ''} ${!n.online ? 'is-offline' : ''}`;
...
134:     card.querySelector('[data-slot="header"]').innerHTML = `...`;
148:     card.querySelector('[data-slot="temp"]').innerHTML = `...`;
155:     card.querySelector('[data-slot="meta"]').innerHTML = `...`;
161:   }
```

- **Tại sao không gán lại `card.innerHTML = ...` cho cả cái thẻ khi có gói tin WebSocket mới gửi về?**
  - Hãy suy nghĩ kỹ: Bên trong thẻ `card` còn có vùng thứ 4 là `<div class="mini-chart-wrap" data-slot="chart">` đang chứa thẻ **`<canvas>` của biểu đồ Chart.js**!
  - Nếu ta ghi đè `card.innerHTML`, trình duyệt sẽ **xóa sổ luôn thẻ `<canvas>`**, làm biểu đồ biến mất hoặc phải vẽ lại từ đầu gây nháy hình!
  - Bằng cách chia thẻ thành 4 ngăn riêng biệt bằng thuộc tính `data-slot="header"`, `data-slot="temp"`, `data-slot="meta"` và `data-slot="chart"`, hàm `updateCardDom` chỉ cập nhật đúng 3 ngăn chữ/số bên trên, giữ nguyên ngăn `data-slot="chart"` sống khỏe mạnh!
  - Chú ý dòng 157–158 dùng toán tử **Nullish Coalescing `??`**: `${n.rssi ?? '--'} dBm / ${n.lqi ?? '--'}` để nếu `rssi === 0` dBm vẫn in số `0` chứ không bị biến thành `'--'`.

### 1.5. Trái tim Lazy Loading Tầng 2: `lazyLoadMiniChart` & `ensureCard` (Dòng 163–233)

```js
163:   async function lazyLoadMiniChart(nodeId, wrapEl) {
164:     try {
165:       const [Chart, series] = await Promise.all([
166:         loadChartJs(),
167:         apiFetch(`/api/v1/nodes/${nodeId}/series?max_points=50`),
168:       ]);
169:       if (!wrapEl.isConnected) return;
170:       const pts = series.points || [];
171:       wrapEl.innerHTML = `<canvas></canvas>`;
172:       const canvas = wrapEl.querySelector('canvas');
173:       const color = (nodesMap.get(nodeId)?.role === 'relay') ? '#a78bfa' : '#38bdf8';
174: 
175:       const chart = new Chart(canvas.getContext('2d'), {
176:         type: 'line',
177:         data: {
178:           labels: pts.map((p) => fmtShortTime(p.ts_ms)),
179:           datasets: [{
180:             data: pts.map((p) => p.avg_c),
181:             borderColor: color,
182:             backgroundColor: color + '22',
183:             borderWidth: 1.8,
184:             pointRadius: 0,
185:             fill: true,
186:             tension: 0.3,
187:           }],
188:         },
189:         options: {
190:           responsive: true,
191:           maintainAspectRatio: false,
192:           animation: false,
193:           plugins: { legend: { display: false }, tooltip: { enabled: true } },
194:           scales: {
195:             x: { display: false },
196:             y: {
197:               ticks: { color: '#94a3b8', maxTicksLimit: 3, font: { size: 10 } },
198:               grid: { color: 'rgba(148,163,184,0.12)' },
199:             },
200:           },
201:         },
202:       });
203:       charts.set(nodeId, chart);
204:     } catch {
205:       wrapEl.innerHTML = `<div class="mini-chart-placeholder">Chưa có chuỗi nhiệt độ</div>`;
206:     }
207:   }
```

```js
209:   function ensureCard(n) {
210:     const grid = document.getElementById('ov-nodes-grid');
211:     let card = grid.querySelector(`[data-node-id="${n.node_id}"]`);
212:     if (!card) {
213:       card = document.createElement('div');
214:       card.dataset.nodeId = String(n.node_id);
215:       card.innerHTML = `
216:         <div class="node-card-top" data-slot="header"></div>
217:         <div class="node-temp-row" data-slot="temp"></div>
218:         <div class="node-meta-grid" data-slot="meta"></div>
219:         <div class="mini-chart-wrap" data-slot="chart">
220:           <div class="mini-chart-placeholder">Cuộn tới thẻ để nạp biểu đồ (Lazy Viewport)...</div>
221:         </div>
222:       `;
223:       card.addEventListener('click', () => {
224:         location.hash = `#/node/${n.node_id}`;
225:       });
226:       grid.appendChild(card);
227: 
228:       const chartWrap = card.querySelector('[data-slot="chart"]');
229:       const stopObs = observeInViewport(card, () => lazyLoadMiniChart(n.node_id, chartWrap));
230:       cleanups.push(stopObs);
231:     }
232:     updateCardDom(card, n);
233:   }
```

- **Luồng hoạt động từng bước của Lazy Loading Tầng 2 (Dòng 163–233)**:
  1. Khi `ensureCard(n)` tạo thẻ `<div class="node-card">` lần đầu tiên (dòng 213), bên trong ngăn `data-slot="chart"` **chưa hề có `<canvas>` hay dữ liệu chuỗi nhiệt độ**, mà chỉ có dòng chữ giữ chỗ nhẹ tênh: `"Cuộn tới thẻ để nạp biểu đồ (Lazy Viewport)..."` (dòng 220).
  2. Dòng 223–225 gắn sự kiện click vào thẻ để nhảy thẳng sang màn hình chi tiết `#/node/${n.node_id}`.
  3. **Dòng 229**: Gọi `observeInViewport(card, () => lazyLoadMiniChart(n.node_id, chartWrap))` để đăng ký thẻ `card` với `IntersectionObserver`.
     - Trên màn hình nhỏ (hoặc nếu mở rộng mạng lên 20–50 nút cảm biến), những thẻ nằm bên dưới mép dưới màn hình **không tốn 1 request API `/series` nào và không tốn RAM vẽ Canvas**!
  4. Ngay khi người dùng cuộn màn hình chạm tới thẻ (trong phạm vi `rootMargin = 80px`), callback kích hoạt `lazyLoadMiniChart(nodeId, chartWrap)`:
     - **Dòng 165–168 (`Promise.all([...])`)**: Chạy **song song cùng lúc** 2 tác vụ bất đồng bộ: vừa nạp thư viện `chart.umd.min.js` (qua Singleton `loadChartJs()`), vừa tải tối đa 50 điểm dữ liệu lịch sử đã gộp bucket từ `/api/v1/nodes/${nodeId}/series?max_points=50`! Chạy song song bằng `Promise.all` giúp tiết kiệm một nửa thời gian chờ mạng so với viết 2 lệnh `await` nối đuôi nhau!
     - **Dòng 169 (`if (!wrapEl.isConnected) return;`)**: Thuộc tính DOM `isConnected` kiểm tra xem thẻ `wrapEl` còn nằm trên trang web hay không. Nếu trong lúc đang tải API mà người dùng đã bấm chuyển sang tab khác (thẻ bị xóa khỏi DOM), hàm thoát ra ngay lập tức không vẽ biểu đồ mồ côi!
     - **Dòng 173–203**: Tô màu tím `#a78bfa` cho đường đồ thị của Relay Router và xanh `#38bdf8` cho Leaf SED (`color + '22'` thêm độ trong suốt hex `0x22` $\approx 13\%$ cho vùng tô bóng `fill: true` dưới đường cong `tension: 0.3`), tắt hiệu ứng `animation: false` để vẽ tức thì nhẹ CPU, rồi lưu thực thể vào `charts.set(nodeId, chart)`.

### 1.6. Nạp Dữ liệu Ban đầu, Đẩy Điểm Đồ thị Realtime & Hàm Dọn dẹp (Dòng 235–296)

```js
235:   async function loadAll() {
236:     const [nodesRes, topoRes] = await Promise.all([
237:       apiFetch('/api/v1/nodes'),
238:       apiFetch('/api/v1/topology').catch(() => null),
239:     ]);
...
265:   document.getElementById('ov-refresh-btn')?.addEventListener('click', () => loadAll());
266: 
267:   cleanups.push(
268:     ctx.liveSocket.on('node', (n) => {
269:       if (!n || !n.node_id) return;
270:       nodesMap.set(n.node_id, n);
271:       ensureCard(n);
272:       renderKpis();
273:     }),
274:     ctx.liveSocket.on('reading', (r) => {
275:       if (!r || !r.node_id) return;
276:       const chart = charts.get(r.node_id);
277:       if (chart && r.temp_c !== null && r.temp_c !== undefined) {
278:         chart.data.labels.push(fmtShortTime(r.gw_rx_ms));
279:         chart.data.datasets[0].data.push(r.temp_c);
280:         if (chart.data.labels.length > 50) {
281:           chart.data.labels.shift();
282:           chart.data.datasets[0].data.shift();
283:         }
284:         chart.update('none');
285:       }
286:     })
287:   );
288: 
289:   await loadAll();
290: 
291:   return () => {
292:     for (const fn of cleanups) fn();
293:     for (const ch of charts.values()) ch.destroy();
294:     charts.clear();
295:   };
296: }
```

- **Dòng 235–263 (`loadAll`)**: Gọi song song `/api/v1/nodes` và `/api/v1/topology`, trộn dữ liệu thật từ Server đè lên `EXPECTED_DEFAULTS`, sắp xếp theo thứ tự `node_id` tăng dần (`a.node_id - b.node_id`), dựng/cập nhật từng thẻ và tính lại 4 ô KPI.
- **Dòng 274–286 (Cửa sổ trượt 50 điểm thời gian thực trên biểu đồ mini)**:
  - Khi WebSocket đẩy gói `'reading'` mới về: nếu thẻ của node đó **đã cuộn vào màn hình và có biểu đồ** (`charts.get(r.node_id)` khác `undefined`), ta nối điểm mới vào cuối mảng bằng `.push(...)`.
  - Nếu tổng số điểm vượt quá `50`, gọi `.shift()` để cắt bỏ điểm cũ nhất ở đầu trái -> tạo hiệu ứng **băng chuyền trượt (Sliding Window)** giữ bộ nhớ mảng luôn cố định ở 50 phần tử dù treo máy chạy liên tục cả tháng!
  - `chart.update('none')`: Tham số `'none'` bảo Chart.js vẽ lại khung hình mới ngay lập tức mà không chạy hiệu ứng tweening, tiết kiệm CPU tối đa.
- **Dòng 291–295 (Closure Dọn dẹp)**: Khi chuyển sang tab khác, gọi toàn bộ hàm hủy trong `cleanups` (ngắt WebSocket + ngắt `IntersectionObserver`), đồng thời gọi **`ch.destroy()`** cho từng biểu đồ Chart.js để trả lại bộ nhớ GPU/Canvas Context cho trình duyệt!

---

## PHẦN 2: MÀN HÌNH CHI TIẾT NODE & PIN — `views/node_detail.js` (563 DÒNG)

Đây là màn hình chuyên sâu nhất (`#/node/1` .. `#/node/5`), tích hợp 4 tính năng kỹ thuật lớn:
1. Mô hình toán học ước lượng dòng tiêu thụ & tuổi thọ pin ESP32-H2 + MCP9808 (phục vụ **Bài đo T7**).
2. Biểu đồ lớn 5 đường (Nhiệt độ TB, Max bucket, Min bucket, Ngưỡng cao, Ngưỡng thấp) dùng dữ liệu gộp bucket Downsampling từ Server.
3. Bảng điều khiển nhanh từ xa cho `admin` (khóa tự động với `viewer`).
4. Bảng lịch sử bản tin nhiệt độ dùng **Lazy Loading Tầng 3 (Cursor-based Infinite Scroll)**.

### 2.1. Hàm Toán học Mô hình Năng lượng & Tuổi thọ Pin `estimateBattery` (Dòng 1–50)

```js
17: function estimateBattery(role, reportS, sampleS, capMah = 2500, avgRetry = 0.05) {
18:   // Mô hình dòng tiêu thụ ESP32-H2 + MCP9808 @ 3.3V
19:   const rep = Math.max(5, Number(reportS) || 30);
20:   const smp = Math.max(2, Math.min(rep, Number(sampleS) || 10));
21:   const cap = Math.max(100, Number(capMah) || 2500);
22: 
23:   if (role === 'relay') {
24:     // Relay Router luôn bật thu (RX idle ~ 18.5 mA) + phát định kỳ
25:     const iBaseMa = 18.5;
26:     const iTxAvgMa = (32.0 * 0.03 * (1 + avgRetry)) / rep;
27:     const iAvgMa = iBaseMa + iTxAvgMa;
28:     const mahPerDay = iAvgMa * 24;
29:     const days = cap / mahPerDay;
30:     return { iAvgUa: iAvgMa * 1000, mahPerDay, mwhPerDay: mahPerDay * 3.3, days };
31:   }
32: 
33:   // Sleepy End Device (Leaf): Deep/Light sleep ~ 12 uA, đọc MCP9808 4.5 mA trong 35 ms, phát Zigbee + Poll ACK 32 mA trong 28 ms
34:   const iSleepMa = 0.012;
35:   const qSampleMas = 4.5 * 0.035; // mA*s mỗi lần đo
36:   const qTxMas = 32.0 * 0.028 * (1 + avgRetry); // mA*s mỗi lần gửi
37:   const iAvgMa = iSleepMa + (qSampleMas / smp) + (qTxMas / rep);
38:   const mahPerDay = iAvgMa * 24;
39:   const days = cap / mahPerDay;
40:   return { iAvgUa: iAvgMa * 1000, mahPerDay, mwhPerDay: mahPerDay * 3.3, days };
41: }
```

- **Giải thích vật lý điện tử của công thức tích phân điện tích $Q = I \cdot \Delta t$ (Dòng 17–41)**:
  - Đơn vị điện tích là mili-Ampe-giây ($\text{mA}\cdot\text{s} = \text{mC}$, mili-Coulomb). Khi một xung tiêu thụ điện tích $Q$ lặp lại đều đặn sau mỗi chu kỳ $T$ (giây), dòng điện trung bình tương đương mà nó rút từ pin là $I = \frac{Q}{T}$ (mA).
  - **Trường hợp 1 — Nút `relay` (Zigbee Router, dòng 23–31)**:
    - Phải mở bộ thu vô tuyến 802.15.4 liên tục 24/7 để nghe và chuyển tiếp gói cho nút Leaf -> dòng nền `iBaseMa = 18.5 mA`.
    - Cộng thêm xung phát định kỳ `32.0 mA` trong `0.03s` (30 ms) nhân hệ số phát lại `(1 + avgRetry)` chia cho chu kỳ gửi `rep`.
    - Với pin `2500 mAh`, một ngày tiêu thụ $\approx 18.53 \times 24 \approx 444.8\text{ mAh/ngày}$ -> chạy bằng pin chỉ được **~5.6 ngày** (giải thích vì sao ngoài thực tế Relay Router thường cấp nguồn USB/Adapter cố định, còn pin là nguồn dự phòng UPS!).
  - **Trường hợp 2 — Nút `leaf` (Sleepy End Device, dòng 34–40)**:
    - Ngủ sâu/nhẹ giữa các chu kỳ: `iSleepMa = 0.012 mA` ($12\,\mu\text{A}$).
    - Mỗi lần thức dậy đọc I2C cảm biến MCP9808: $Q_{\text{sample}} = 4.5\text{ mA} \times 0.035\text{ s} = 0.1575\text{ mA}\cdot\text{s}$.
    - Mỗi lần bật RF phát gói Zigbee + chờ Poll ACK: $Q_{\text{tx}} = 32.0\text{ mA} \times 0.028\text{ s} \times 1.05 = 0.9408\text{ mA}\cdot\text{s}$.
    - Dòng trung bình tổng:
      $$I_{\text{avg}} = 0.012 + \frac{0.1575}{T_{\text{sample}}} + \frac{0.9408}{T_{\text{report}}}\quad(\text{mA})$$
    - Ví dụ ở cấu hình mặc định ($T_{\text{sample}} = 10\text{ s}$, $T_{\text{report}} = 30\text{ s}$): $I_{\text{avg}} \approx 0.012 + 0.01575 + 0.03136 \approx 0.0591\text{ mA} = 59.1\,\mu\text{A}$ -> tiêu thụ chỉ `1.42 mAh/ngày`, chạy viên pin `2500 mAh` suốt **~1762 ngày (~4.8 năm)**!
- **Dòng 43–49 (`fmtDurationDays`)**: Tự động quy đổi số ngày ra đơn vị dễ đọc nhất (`giờ` nếu `< 3 ngày`, `ngày` nếu `< 90 ngày`, `tháng` nếu `< 730 ngày`, và `năm` nếu từ 2 năm trở lên).

### 2.2. Khung Giao diện HTML & Tùy biến Phân quyền `ctx.isAdmin` (Dòng 51–197)

```js
51: export async function mount(root, ctx) {
52:   let nodeId = Number(ctx.params.nodeId || 1);
53:   let rangeMs = 3600 * 1000; // Mặc định 1 giờ
54:   let nodeData = null;
55:   let mainChart = null;
56:   let scroller = null;
57:   const cleanups = [];
58:   const seenIds = new Set();
```

- **Dòng 52–58**:
  - `nodeId`: Lấy từ tham số đường dẫn `#/node/3` (`ctx.params.nodeId`).
  - `rangeMs = 3600 * 1000`: Mặc định lọc khung thời gian 1 giờ gần nhất (`3,600,000 ms`).
  - `seenIds = new Set()`: Tập hợp ghi nhớ toàn bộ các khóa chính `r.id` của bản tin đã chèn vào bảng `<tbody>`. Nhờ `seenIds.has(r.id)` ($O(1)$), dù dữ liệu vừa đẩy từ WebSocket ở đầu bảng vừa cuộn tải trang cũ ở cuối bảng cũng **không bao giờ xuất hiện 2 dòng trùng ID**!
- **Dòng 60–192 (`root.innerHTML`)**:
  - Chia màn hình thành 3 tầng rõ rệt:
    1. **Panel trên cùng (Dòng 61–92)**: Thanh chọn Node (`#nd-select`), chọn khoảng thời gian (`#nd-range`: 15 phút, 1 giờ, 6 giờ, 24 giờ, Toàn bộ), 2 nút **Xuất CSV (Excel BOM)** và **Xuất Excel (.xlsx)**, 4 thẻ tóm tắt `#nd-summary`, và khung biểu đồ lớn `<canvas id="nd-chart">`.
    2. **Khối chia đôi `.split-2` ở giữa (Dòng 94–160)**:
       - Cột trái: Máy tính tương tác **Ước lượng Năng lượng & Tuổi thọ Pin (T7)** cho phép sinh viên gõ thử dung lượng pin (`#bat-cap`), `report_period_s` (`#bat-rep`), `sample_period_s` (`#bat-smp`) và xem bảng đối chiếu 4 kịch bản `10s / 30s / 60s / 300s` nhảy số ngay lập tức!
       - Cột phải: **Tác vụ Điều khiển Nhanh** dùng biểu thức điều kiện nhúng trực tiếp trong Template Literal `${ctx.isAdmin ? ... : ...}` (dòng 135–158): nếu là `admin` thì vẽ các ô đổi chu kỳ + 3 nút `set_config`, `Ping RTT`, `Nháy LED Identify`; nếu là `viewer` thì ẩn hoàn toàn các nút đó và hiện hộp `.banner-readonly` giải thích rõ quyền hạn!
    3. **Panel dưới cùng (Dòng 162–191)**: Bảng lịch sử 11 cột với khung cuộn `#nd-table-container`, thân bảng `#nd-tbody` và thẻ lính gác **`<div id="nd-sentinel" class="scroll-sentinel">`** ở đáy bảng.

### 2.3. Biểu đồ Downsample 5 Đường `loadSeriesChart()` (Dòng 198–353)

- **Dòng 198–267 (`getRangeBounds`, `renderSummary`, `renderBatteryCalc`)**:
  - `getRangeBounds()` tính `{ from_ms: Date.now() - rangeMs, to_ms: Date.now() }` (hoặc `{}` nếu chọn `"Toàn bộ lịch sử"` `rangeMs = 0`).
  - `renderSummary()` cập nhật 4 thẻ KPI của riêng Node đang xem (Nhiệt độ + ngưỡng hiệu lực, Vai trò + Firmware, Số hop + Parent, RSSI/LQI + Chu kỳ).
  - `renderBatteryCalc()` gọi `estimateBattery` cho thông số đang nhập và lặp qua mảng `const presets = [10, 30, 60, 300]` để dựng bảng so sánh 4 kịch bản chu kỳ gửi (tô đậm màu xanh `--accent` cho dòng trùng với chu kỳ hiện tại!).

```js
269:   async function loadSeriesChart() {
270:     const Chart = await loadChartJs();
271:     const bounds = getRangeBounds();
272:     const qs = new URLSearchParams({ max_points: '300' });
273:     if (bounds.from_ms) qs.set('from_ms', String(bounds.from_ms));
274:     if (bounds.to_ms) qs.set('to_ms', String(bounds.to_ms));
275: 
276:     const res = await apiFetch(`/api/v1/nodes/${nodeId}/series?${qs}`);
...
285:     if (mainChart) mainChart.destroy();
286:     const canvas = document.getElementById('nd-chart');
287:     mainChart = new Chart(canvas.getContext('2d'), {
```

- **Giải thích `URLSearchParams` & Đồ thị 5 lớp dữ liệu (Dòng 269–353)**:
  - `new URLSearchParams({ max_points: '300' })`: Lớp chuẩn của trình duyệt để tạo chuỗi query an toàn `max_points=300&from_ms=...&to_ms=...` mà không sợ lỗi nối dấu `?` hay `&` thủ công.
  - Tại sao truyền `max_points=300`? Nếu trong 24 giờ có `8,640` bản tin, vẽ cả 8,640 điểm lên màn hình rộng 1000px là vô ích và làm đơ trình duyệt. Backend tự chia trục thời gian thành tối đa 300 khoang (bucket), mỗi khoang trả về bộ 3 giá trị **`avg_c` (trung bình)**, **`max_c` (đỉnh cao nhất trong khoang)** và **`min_c` (đáy thấp nhất trong khoang)** để không bao giờ bị mất gai nhiệt đột biến!
  - **Dòng 285 (`if (mainChart) mainChart.destroy();`)**: Bắt buộc hủy biểu đồ cũ trên thẻ `<canvas id="nd-chart">` trước khi vẽ biểu đồ mới (khi đổi Node hoặc đổi khung giờ), nếu không Chart.js sẽ chồng 2 biểu đồ lên cùng 1 canvas gây lỗi nhấp nháy khi rê chuột xem Tooltip!
  - **5 đường `datasets` trên đồ thị (Dòng 291–338)**:
    1. `Nhiệt độ TB (°C)`: Nét liền xanh dương `#38bdf8`, tự động bật chấm tròn (`pointRadius: 2.5`) khi ít điểm (`< 60`) và ẩn chấm (`0`) khi dày điểm.
    2. `Max bucket (°C)`: Nét đứt cam `#f59e0b` (`borderDash: [4, 4]` — 4px nét vẽ, 4px khoảng trống).
    3. `Min bucket (°C)`: Nét đứt xanh lá `#22c55e`.
    4. `Ngưỡng cao`: Đường ngang chuẩn màu đỏ `pts.map(() => hi)` giúp nhìn bằng mắt thấy ngay thời điểm nào đường nhiệt độ vượt vạch đỏ!
    5. `Ngưỡng thấp`: Đường ngang chuẩn màu tím `pts.map(() => lo)`.

### 2.4. Trái tim Lazy Loading Tầng 3: Bảng Cuộn Vô tận `setupInfiniteTable()` (Dòng 355–417)

```js
383:   function setupInfiniteTable() {
384:     if (scroller) scroller.destroy();
385:     const tbody = document.getElementById('nd-tbody');
386:     const sentinel = document.getElementById('nd-sentinel');
387:     const container = document.getElementById('nd-table-container');
388:     tbody.innerHTML = '';
389:     seenIds.clear();
390:     updateRowCount();
391: 
392:     scroller = createCursorScroller({
393:       container,
394:       sentinel,
395:       fetchPage: async (beforeId) => {
396:         const qs = new URLSearchParams({ limit: '50' });
397:         if (beforeId) qs.set('before_id', String(beforeId));
398:         const bounds = getRangeBounds();
399:         if (bounds.from_ms) qs.set('from_ms', String(bounds.from_ms));
400:         if (bounds.to_ms) qs.set('to_ms', String(bounds.to_ms));
401:         const res = await apiFetch(`/api/v1/nodes/${nodeId}/readings?${qs}`);
402:         const rowsHtml = [];
403:         for (const r of (res.items || [])) {
404:           if (!seenIds.has(r.id)) {
405:             seenIds.add(r.id);
406:             rowsHtml.push(readingRowHtml(r));
407:           }
408:         }
409:         if (rowsHtml.length) {
410:           tbody.insertAdjacentHTML('beforeend', rowsHtml.join(''));
411:           updateRowCount();
412:         }
413:         return res;
414:       },
415:     });
416:     scroller.reload();
417:   }
```

- **Hiểu thấu đáo Tầng 3 Lazy Loading (Cursor Pagination + DOM Incremental Append)**:
  1. **Tại sao dùng `before_id` (Cursor) mà KHÔNG dùng `?page=2&offset=50`?**
     - Giả sử bảng đang có bản ghi từ `#1000` xuống `#1`. Bạn vừa tải Trang 1 (`#1000..#951`).
     - Trong lúc bạn đang đọc Trang 1, cảm biến gửi thêm **3 bản tin mới** (`#1003, #1002, #1001`).
     - Nếu dùng `OFFSET 50`, toàn bộ danh sách bị đẩy tụt xuống 3 bậc -> Trang 2 sẽ trả lại `#953, #952, #951` (**bị trùng 3 dòng cuối của Trang 1**!), ngoài ra CSDL MySQL phải quét và vứt bỏ `OFFSET` dòng rất chậm khi bảng có hàng triệu bản ghi ($O(N)$).
     - Với **Cursor Pagination**: Cuối Trang 1 lưu con trỏ `nextBeforeId = 951`. Khi bạn cuộn chạm tới `<div id="nd-sentinel">`, Trang 2 gửi `?limit=50&before_id=951`. Server truy vấn thẳng vào cây chỉ mục B-Tree khóa chính `WHERE node_id = 3 AND id < 951 ORDER BY id DESC LIMIT 50` -> lấy chính xác `#950..#901` trong $< 1\text{ ms}$ ($O(\log N)$), **không bao giờ lệch hay trùng lặp dù có bao nhiêu tin mới chèn vào đầu bảng!**
  2. **Tại sao dùng `tbody.insertAdjacentHTML('beforeend', ...)` (Dòng 410) thay vì `tbody.innerHTML += ...`?**
     - Nếu bạn viết `tbody.innerHTML += newHtml`, trình duyệt phải **xóa sạch toàn bộ 500 dòng `<tr>` cũ đang có, phân tích cú pháp lại chuỗi HTML từ dòng 1 đến dòng 550 và dựng lại từ đầu** — càng cuộn xuống sâu càng đơ máy!
     - `tbody.insertAdjacentHTML('beforeend', rowsHtml.join(''))` **chỉ biên dịch đúng 50 dòng `<tr>` mới và móc nối thẳng vào đuôi `<tbody>`**, giữ nguyên 500 dòng cũ không đụng chạm -> cuộn qua 10,000 dòng vẫn mượt 60fps!

### 2.5. Các Sự kiện Tương tác, Xuất File, Lệnh Admin & Ghép Tin Realtime Đầu Bảng (Dòng 419–563)

```js
534:     ctx.liveSocket.on('reading', (r) => {
535:       if (!r || r.node_id !== nodeId) return;
536:       if (!seenIds.has(r.id)) {
537:         seenIds.add(r.id);
538:         const tbody = document.getElementById('nd-tbody');
539:         tbody?.insertAdjacentHTML('afterbegin', readingRowHtml(r));
540:         updateRowCount();
541:       }
542:       if (mainChart && r.temp_c !== null && r.temp_c !== undefined) {
...
551:         mainChart.update('none');
552:       }
553:     })
```

- **Dòng 419–525**:
  - `reloadNode()` (dòng 419): Tải chi tiết `/api/v1/nodes/${nodeId}`, tự điền chu kỳ `report_period_s` và `sample_period_s` thực tế của nút đó vào các ô tính pin và ô cấu hình nhanh, rồi vẽ biểu đồ + khởi động bảng cuộn vô tận.
  - Khi đổi hộp chọn `#nd-select` (dòng 442): Đổi `location.hash = '#/node/' + nodeId` để URL trên trình duyệt đồng bộ luôn (người dùng copy link gửi cho đồng nghiệp mở ra đúng Node đó!).
  - Nút `#nd-csv-btn` và `#nd-xlsx-btn` (dòng 457–481): Gọi `downloadExport` tải báo cáo `.csv` (có UTF-8 BOM mở trực tiếp bằng Microsoft Excel không lỗi dấu tiếng Việt) hoặc `.xlsx` theo đúng Node và khung thời gian đang lọc.
  - Khối `if (ctx.isAdmin)` (dòng 483–525): Gắn 3 nút gửi lệnh điều khiển `POST /api/v1/nodes/${nodeId}/config`, `/ping`, `/identify` xuống hàng đợi lệnh của Server.
- **Sự phối hợp tuyệt đẹp giữa Realtime `'afterbegin'` và Infinite Scroll `'beforeend'` (Dòng 534–541)**:
  - Khi bạn cuộn xuống đáy bảng đọc lịch sử cũ -> chèn nối vào **cuối bảng** (`'beforeend'`).
  - Khi có bản tin nhiệt độ mới tinh vừa bay từ cảm biến về qua WebSocket -> chèn ngay lên **đỉnh đầu bảng** (`'afterbegin'`, dòng 539) và ghi danh vào `seenIds`! Hai đầu bảng hoạt động độc lập hoàn hảo!
- **Dòng 558–562**: Hàm Closure dọn dẹp hủy sạch WebSocket listeners, `scroller.destroy()` và `mainChart.destroy()`.

---

## PHẦN 3: MÀN HÌNH SƠ ĐỒ TOPOLOGY ĐA CHẶNG SVG — `views/topology.js` (289 DÒNG)

Đây là màn hình trực quan bậc nhất của đồ án (`#/topology`), tự động vẽ đồ họa Vector **SVG (Scalable Vector Graphics)** sắc nét ở mọi độ phóng đại để biểu diễn cây mạng Zigbee 3 tầng (Gateway ESP32-C6 $\rightarrow$ Relay 1/2 $\rightarrow$ Leaf 3/4/5), chỉ số vô tuyến `RSSI / LQI` trên từng cạnh và hiệu ứng **đứt tuyến đỏ + tự chữa lành chuyển tuyến** (Bài đo T3 & T6).

### 3.1. Khởi tạo Khung Giao diện & Khung Tọa độ SVG `viewBox="0 0 920 430"` (Dòng 1–73)

```js
5: export async function mount(root, ctx) {
6:   let topo = { gateway: {}, nodes: [], links: [] };
7:   let recentEvents = [];
8:   const cleanups = [];
...
27:       <div class="topo-wrap">
28:         <svg id="tp-svg" class="topo-svg" viewBox="0 0 920 430" xmlns="http://www.w3.org/2000/svg"></svg>
29:       </div>
```

- **Giải thích hệ trục tọa độ SVG `viewBox="0 0 920 430"` (Dòng 28)**:
  - Hãy hình dung thẻ `<svg>` như một tờ giấy vẽ kỹ thuật có chiều rộng ảo **`920` đơn vị** (trục $X$ từ trái `0` sang phải `920`, tâm giữa là **`X = 460`**) và chiều cao ảo **`430` đơn vị** (trục $Y$ trong đồ họa máy tính hướng từ **đỉnh trên `0` xuống đáy dưới `430`**!).
  - Dù màn hình laptop rộng `1366px` hay màn hình lớn rộng `1920px`, trình duyệt tự động co giãn (scale) tờ giấy `920 x 430` này vừa khít khung mà không bao giờ bị vỡ hạt pixel!
- **Dòng 32–72**: Bên dưới sơ đồ SVG là khối chia đôi `.split-2`: cột trái là **Bảng Định tuyến Hiện thời** (`#tp-route-tbody`), cột phải là **Nhật ký Tự chữa lành & Chuyển tuyến (T6)** (`#tp-events-tbody`).

### 3.2. Thuật toán Tính Tọa độ Hình học 3 Tầng Cây Đa chặng `buildPositions(nodes)` (Dòng 75–98)

```js
75:   function buildPositions(nodes) {
76:     const pos = new Map();
77:     // Gateway ở đỉnh giữa
78:     pos.set(0, { x: 460, y: 62 });
79: 
80:     const relays = nodes.filter((n) => n.role === 'relay');
81:     const leaves = nodes.filter((n) => n.role !== 'relay');
82: 
83:     const rCount = Math.max(1, relays.length);
84:     relays.forEach((n, idx) => {
85:       const span = 420;
86:       const x = rCount === 1 ? 460 : 460 - span / 2 + (span * idx) / (rCount - 1);
87:       pos.set(n.node_id, { x, y: 205 });
88:     });
89: 
90:     const lCount = Math.max(1, leaves.length);
91:     leaves.forEach((n, idx) => {
92:       const span = 620;
93:       const x = lCount === 1 ? 460 : 460 - span / 2 + (span * idx) / (lCount - 1);
94:       pos.set(n.node_id, { x, y: 355 });
95:     });
96: 
97:     return pos;
98:   }
```

- **Kiểm chứng toán học tọa độ `(x, y)` cho mạng chuẩn 5 Node + 1 Gateway**:
  - **Tầng 0 — Gateway Coordinator (`node_id = 0`, dòng 78)**: Đặt ở đỉnh chính giữa tờ giấy:
    $$(x_0, y_0) = (460,\; 62)$$
  - **Tầng 1 — Các nút Relay Router (`y = 205`, trải đều trên khẩu độ ngang `span = 420`, dòng 83–88)**:
    - Công thức nội suy tuyến tính chia đều `rCount` điểm từ `460 - 210 = 250` đến `460 + 210 = 670`:
      $$x_i = 460 - \frac{\text{span}}{2} + \frac{\text{span} \cdot i}{\text{rCount} - 1}$$
    - Với 2 Relay (`rCount = 2`):
      - Relay #1 (`idx = 0`): $x = 460 - 210 + \frac{420 \times 0}{1} = 250 \implies (250,\; 205)$.
      - Relay #2 (`idx = 1`): $x = 460 - 210 + \frac{420 \times 1}{1} = 670 \implies (670,\; 205)$.
    - (Trường hợp đặc biệt chỉ có 1 Relay duy nhất `rCount === 1`, phép chia `rCount - 1` sẽ chia cho `0`, nên toán tử 3 ngôi `rCount === 1 ? 460 : ...` đặt nó vào chính giữa `x = 460` cực kỳ chặt chẽ!).
  - **Tầng 2+ — Các nút Leaf SED (`y = 355`, trải rộng như tán cây trên khẩu độ `span = 620`, dòng 90–95)**:
    - Với 3 Leaf (`lCount = 3`, trải từ `460 - 310 = 150` đến `460 + 310 = 770`):
      - Leaf #3 (`idx = 0`): $x = 150 + \frac{620 \times 0}{2} = 150 \implies (150,\; 355)$.
      - Leaf #4 (`idx = 1`): $x = 150 + \frac{620 \times 1}{2} = 460 \implies (460,\; 355)$.
      - Leaf #5 (`idx = 2`): $x = 150 + \frac{620 \times 2}{2} = 770 \implies (770,\; 355)$.
  - Hãy nhìn sơ đồ tọa độ thu được: Đỉnh `(460, 62)` tỏa xuống 2 nhánh `(250, 205)` & `(670, 205)`, rồi tỏa tiếp xuống 3 lá `(150, 355)`, `(460, 355)`, `(770, 355)` — đối xứng hình tháp cân đối tuyệt đẹp và các nhãn chữ không bao giờ đè lên nhau!

### 3.3. Dựng Đồ họa Vector SVG: Đường nối Chặng, Nhãn RSSI/LQI & Hộp Nút `renderSvg()` (Dòng 100–212)

```js
120:     const linkEls = [];
121:     for (const lk of links) {
122:       const pChild = pos.get(lk.child);
123:       const pParent = pos.get(lk.parent) || pos.get(0);
124:       if (!pChild || !pParent) continue;
125:       const childNode = nodeById.get(lk.child);
126:       const parentNode = lk.parent === 0 ? { online: gw.online !== false } : nodeById.get(lk.parent);
127:       const broken = !childNode?.online || (parentNode && !parentNode.online);
128:       const isMulti = (childNode?.hops || 0) >= 2;
129: 
130:       const stroke = broken ? '#ef4444' : (isMulti ? '#38bdf8' : '#22c55e');
131:       const dash = broken ? 'stroke-dasharray="7,5"' : '';
132:       const width = isMulti ? 2.8 : 2.4;
133: 
134:       const mx = (pChild.x + pParent.x) / 2;
135:       const my = (pChild.y + pParent.y) / 2;
136:       const metric = (lk.rssi !== null && lk.rssi !== undefined)
137:         ? `${lk.rssi} dBm · LQI ${lk.lqi ?? '--'}`
138:         : (broken ? 'MẤT ĐƯỜNG' : 'Chờ gói');
139: 
140:       linkEls.push(`
141:         <line x1="${pChild.x}" y1="${pChild.y - 26}" x2="${pParent.x}" y2="${pParent.y + 26}"
142:               stroke="${stroke}" stroke-width="${width}" ${dash} opacity="0.9" />
143:         <g transform="translate(${mx}, ${my})">
144:           <rect x="-58" y="-11" width="116" height="22" rx="6" fill="#0f172a" stroke="${stroke}" stroke-width="1" opacity="0.94" />
145:           <text x="0" y="4" text-anchor="middle" fill="#e2e8f0" font-size="10.5" font-family="Consolas, monospace">${escapeHtml(metric)}</text>
146:         </g>
147:       `);
148:     }
```

- **Giải thích từng chi tiết kỹ thuật đồ họa SVG của đường nối chặng (Dòng 120–148)**:
  1. **Phát hiện đứt tuyến (`broken`, dòng 127)**: Một tuyến vô tuyến bị coi là đứt khi **bản thân nút con mất kết nối** (`!childNode?.online`) **HOẶC nút cha Relay mà nó đang bám vào bị sập** (`parentNode && !parentNode.online`)!
  2. **Mã màu trạng thái đường truyền (dòng 130–132)**:
     - Nếu đứt tuyến (`broken === true`): Đổi sang **màu đỏ `#ef4444`** kèm nét đứt **`stroke-dasharray="7,5"`** (vẽ 7 đơn vị nét đỏ, nghỉ 5 đơn vị khoảng trống lặp lại)!
     - Nếu tuyến sống và là chặng đa chặng $\ge 2\text{-hop}$ (`isMulti`): Tô màu **xanh lam sáng `#38bdf8`** dày `2.8px`.
     - Nếu tuyến sống 1-hop trực tiếp về Gateway: Tô màu **xanh lá `#22c55e`** dày `2.4px`.
  3. **Điểm đầu – điểm cuối `<line>` và so sánh với `<path>` Bezier trong SVG (dòng 141)**:
     - Mỗi hộp chữ nhật Node cao `60px` (từ `y - 30` đến `y + 30`). Do đó dòng 141 nối đoạn thẳng `<line>` từ mép trên hộp con (`y1 = pChild.y - 26`) tới mép dưới hộp cha (`y2 = pParent.y + 26`)! (Mẹo nhỏ cho sinh viên muốn mở rộng: trong SVG, ngoài thẻ `<line>` nối thẳng trực diện rất rõ hướng chặng như ở đây, SVG còn hỗ trợ thẻ đường cong Bezier bậc ba `<path d="M x1 y1 C x1 ym, x2 ym, x2 y2" />` như ta đã gặp thẻ `<path>` ở biểu tượng logo trong `index.html`; với sơ đồ 3 tầng có gắn hộp nhãn thông số ở chính giữa cạnh, đoạn thẳng `<line>` giúp trung điểm `(mx, my)` luôn nằm chính xác 100% trên đường dây!).
  4. **Hộp nhãn thông số RSSI / LQI đặt tại trung điểm cạnh (dòng 134–146)**:
     - Trung điểm đoạn thẳng: $m_x = \frac{x_{\text{child}} + x_{\text{parent}}}{2}$, $m_y = \frac{y_{\text{child}} + y_{\text{parent}}}{2}$.
     - Thẻ nhóm `<g transform="translate(${mx}, ${my})">` dời gốc tọa độ cục bộ `(0, 0)` về đúng trung điểm cạnh! Nhờ đó ta vẽ hộp bo góc `<rect x="-58" y="-11" width="116" height="22" rx="6">` và căn giữa chữ `<text x="0" y="4" text-anchor="middle">-63 dBm · LQI 206</text>` cực kỳ dễ dàng mà không phải cộng trừ tọa độ phức tạp!

```js
169:     for (const n of nodes) {
170:       const p = pos.get(n.node_id);
171:       if (!p) continue;
172:       const isRelay = n.role === 'relay';
173:       const hasAlert = (n.open_alerts || []).length > 0;
174:       const relayLost = isRelay && !n.online && n.last_seen_ms;
175: 
176:       let stroke = isRelay ? '#a78bfa' : '#38bdf8';
177:       let fill = '#151e30';
178:       if (!n.online) {
179:         stroke = isRelay ? '#ef4444' : '#f59e0b';
180:         if (relayLost) fill = '#3b1219';
181:       } else if (hasAlert) {
182:         stroke = '#ef4444';
183:       }
...
189:       nodeEls.push(`
190:         <g transform="translate(${p.x}, ${p.y})" style="cursor:pointer" data-jump-node="${n.node_id}">
191:           ${relayLost ? `<rect x="-88" y="-36" width="176" height="72" rx="15" fill="none" stroke="#ef4444" stroke-width="1.5" stroke-dasharray="4,4" />` : ''}
192:           <rect x="-82" y="-30" width="164" height="60" rx="11" fill="${fill}" stroke="${stroke}" stroke-width="2.3" />
...
206:     svg.innerHTML = linkEls.join('') + nodeEls.join('');
207:     svg.querySelectorAll('[data-jump-node]').forEach((g) => {
208:       g.addEventListener('click', () => {
209:         location.hash = `#/node/${g.getAttribute('data-jump-node')}`;
210:       });
211:     });
```

- **Hiệu ứng Cảnh báo Đỏ Đặc biệt khi Mất Relay & Thứ tự Lớp Vẽ SVG (Dòng 150–212)**:
  - **Dòng 174 (`relayLost`)**: Khi một nút Relay đã từng hoạt động (`n.last_seen_ms` có giá trị) nhưng bị rút nguồn/mất sóng (`!n.online`): hộp nút đổi nền sang đỏ sẫm `#3b1219`, viền đỏ tươi `#ef4444`, và **vẽ thêm một vòng hào quang chữ nhật nét đứt màu đỏ bao bên ngoài** (dòng 191: `width="176" height="72" stroke-dasharray="4,4"`) để gây chú ý ngay lập tức!
  - **Dòng 206 (`svg.innerHTML = linkEls.join('') + nodeEls.join('');`)**: Trong SVG không có `z-index` như HTML — **thẻ nào viết sau sẽ được vẽ chồng lên trên thẻ viết trước (Painter's Algorithm)**! Vì vậy code ghép `linkEls` trước rồi mới ghép `nodeEls` sau để đầu mút các đường dây nằm gọn bên dưới hộp Node, không bị thò nét gạch đè lên chữ bên trong hộp!
  - **Dòng 207–211**: Gắn sự kiện click trực tiếp vào từng khối `<g data-jump-node="...">` trên hình vẽ SVG: bấm vào hình vẽ Node #3 trên sơ đồ cây là nhảy thẳng sang trang chi tiết `#/node/3`!

### 3.4. Bảng Định tuyến, Nhật ký Tự chữa lành & Kỹ thuật Debounce WebSocket (Dòng 214–289)

```js
234:     const etbody = document.getElementById('tp-events-tbody');
235:     const routingTypes = new Set(['relay_lost', 'relay_recovered', 'route_changed', 'node_offline', 'node_online', 'node_joined']);
236:     const filtered = recentEvents.filter((e) => routingTypes.has(e.type)).slice(0, 25);
...
265:   let reloadTimer = null;
266:   function scheduleReload() {
267:     clearTimeout(reloadTimer);
268:     reloadTimer = setTimeout(() => loadTopology().catch(() => {}), 350);
269:   }
```

- **Dòng 214–250 (`renderTables`)**:
  - Bảng trái hiển thị toàn bộ danh sách nút kèm Parent, số hop, RSSI/LQI, trạng thái Online/Offline.
  - Bảng phải dùng `const routingTypes = new Set([...])` để lọc chỉ giữ lại tối đa 25 sự kiện liên quan trực tiếp đến cấu trúc cây mạng (`relay_lost`, `route_changed` khi Leaf tự tìm sang Relay còn sống, `relay_recovered`...).
- **Kỹ thuật Debounce `scheduleReload()` 350ms (Dòng 265–281)**:
  - Khi Gateway đồng bộ 1 lô dữ liệu gồm 5 bản tin của 5 nút lên Server, WebSocket sẽ bắn liên thanh 5 sự kiện `'node'` trong vòng 5 mili-giây!
  - Nếu gọi `loadTopology()` trực tiếp trong listener, trình duyệt sẽ bắn 5 cặp HTTP request trùng nhau chỉ trong 5ms!
  - Hàm `scheduleReload()` dùng **`clearTimeout(reloadTimer)` + `setTimeout(..., 350)` (Debouncing)**: mỗi khi có tin mới đến trong vòng 350ms, nó hủy hẹn giờ cũ và đặt lại 350ms. Khi đợt tin dồn dập kết thúc yên ắng đủ 350ms, nó mới gọi `loadTopology()` **đúng 1 lần duy nhất**! Và ở dòng 286 (`clearTimeout(reloadTimer)`), hàm dọn dẹp đảm bảo hủy timer này nếu người dùng rời trang trước khi 350ms trôi qua.

---

## PHẦN 4: MÀN HÌNH CẢNH BÁO & SỰ KIỆN — `views/alerts.js` (322 DÒNG)

Màn hình `#/alerts` vận hành cùng lúc **2 bảng Cuộn Vô tận Tầng 3 độc lập** (`alertScroller` cho bảng Cảnh báo Hysteresis và `eventScroller` cho bảng Timeline Sự kiện Zigbee), hỗ trợ lọc trực tiếp và nút xác nhận **Ack** cho `admin`.

### 4.1. Trạng thái Bộ lọc, Khung HTML 2 Bảng & Dựng Dòng HTML (Dòng 1–162)

```js
12: export async function mount(root, ctx) {
13:   let alertState = 'open';
14:   let filterNode = '';
15:   let filterEventType = '';
16:   let alertScroller = null;
17:   let eventScroller = null;
18:   const seenAlerts = new Set();
19:   const seenEvents = new Set();
20:   const cleanups = [];
```

- **Dòng 13–20**: Mỗi bảng có bộ đôi quản lý cuộn vô tận riêng: `(alertScroller, seenAlerts)` và `(eventScroller, seenEvents)`.
- **Dòng 22–109 (`root.innerHTML`)**:
  - Bảng 1 (Cảnh báo): Có bộ lọc trạng thái `#al-state` (`open` đang mở / `all` tất cả / `closed` đã đóng) và bộ lọc `#al-node` (`Tất cả Node` hoặc `Node #1..#5`), đáy bảng đặt thẻ gác `<div id="al-sentinel">`.
  - Bảng 2 (Sự kiện): Có bộ lọc loại sự kiện `#ev-type` (`relay_lost`, `route_changed`, `permit_join`...) và nút xuất `events.csv`, đáy bảng đặt thẻ gác `<div id="ev-sentinel">`.
- **Dòng 111–162 (`severityPill`, `alertRowHtml`, `eventRowHtml`)**:
  - Trong `alertRowHtml(a)` (dòng 122–129): Cột cuối cùng **Xác nhận (Ack)** xử lý 3 nhánh rõ ràng:
    1. Nếu cảnh báo đã được xác nhận (`a.acked === true`): Hiện huy hiệu xanh `Đã Ack (admin)`.
    2. Nếu chưa xác nhận và người xem là `admin` (`ctx.isAdmin`): Hiện nút bấm `<button data-ack-id="${a.id}">Ack</button>`.
    3. Nếu người xem chỉ là `viewer`: Chỉ hiện chữ xám `Chưa Ack` (không có nút bấm!).

### 4.2. Gắn Sự kiện Nút Ack Không Trùng lặp & Hai Bộ Cuộn Cursor Tầng 3 (Dòng 164–250)

```js
164:   function bindAckButtons(scope) {
165:     if (!ctx.isAdmin) return;
166:     scope.querySelectorAll('[data-ack-id]').forEach((btn) => {
167:       if (btn.dataset.bound) return;
168:       btn.dataset.bound = '1';
169:       btn.addEventListener('click', async () => {
170:         const id = btn.getAttribute('data-ack-id');
171:         btn.disabled = true;
172:         try {
173:           const updated = await apiFetch(`/api/v1/alerts/${id}/ack`, { method: 'POST' });
174:           const tr = document.querySelector(`tr[data-alert-id="${id}"]`);
175:           if (tr) tr.outerHTML = alertRowHtml(updated);
176:           ctx.refreshAlertCounter();
177:           showToast(`Đã xác nhận cảnh báo #${id}`, 'ok');
178:         } catch (err) {
179:           btn.disabled = false;
180:           showToast(err.message, 'danger');
181:         }
182:       });
183:     });
184:   }
```

- **Tại sao cần cờ `if (btn.dataset.bound) return; btn.dataset.bound = '1';` (Dòng 167–168)?**
  - Khi bảng cuộn vô tận tải thêm Trang 2 (nối thêm 50 dòng mới vào `tbody`), hàm `bindAckButtons(tbody)` sẽ quét tất cả các nút `[data-ack-id]` trong `tbody` (bao gồm cả các nút ở Trang 1 đã gắn sự kiện rồi!).
  - Nếu không đánh dấu `btn.dataset.bound = '1'`, nút ở Trang 1 sẽ bị gắn `addEventListener` 2 lần, 3 lần -> bấm 1 cái bắn 3 request POST! Nhờ dấu `dataset.bound`, mỗi nút chỉ gắn sự kiện đúng 1 lần duy nhất!
  - **Dòng 175 (`if (tr) tr.outerHTML = alertRowHtml(updated);`)**: Thay thế tại chỗ đúng thẻ `<tr>` của cảnh báo vừa Ack bằng dòng HTML mới có nhãn `Đã Ack (admin)` mà không phải tải lại cả bảng!
- **Dòng 186–250 (`setupAlertsScroller`, `setupEventsScroller`)**: Mỗi khi khởi tạo (hoặc khi người dùng đổi bộ lọc), hủy scroller cũ `destroy()`, xóa sạch `tbody` và `seenAlerts`/`seenEvents`, rồi tạo `createCursorScroller` nạp từng trang `limit=50` với con trỏ `before_id`.

### 4.3. Bộ lọc, Xuất CSV & Cập nhật Trạng thái Cảnh báo Realtime (Dòng 252–322)

```js
285:     ctx.liveSocket.on('alert', (a) => {
286:       if (!a) return;
287:       if (filterNode && String(a.node_id) !== filterNode) return;
288:       const existing = document.querySelector(`tr[data-alert-id="${a.id}"]`);
289:       if (existing) {
290:         if (alertState === 'open' && a.state !== 'open') {
291:           existing.remove();
292:         } else {
293:           existing.outerHTML = alertRowHtml(a);
294:           bindAckButtons(document.getElementById('al-tbody'));
295:         }
296:       } else if (alertState === 'all' || a.state === alertState) {
297:         seenAlerts.add(a.id);
298:         const tbody = document.getElementById('al-tbody');
299:         tbody?.insertAdjacentHTML('afterbegin', alertRowHtml(a));
300:         bindAckButtons(tbody);
301:       }
302:     }),
```

- **Xử lý tinh tế vòng đời Hysteresis của Cảnh báo qua WebSocket (Dòng 285–302)**:
  - Khi nhiệt độ cảm biến hạ xuống dưới ngưỡng an toàn `high_c - 0.5°C`, Server tự động đóng cảnh báo (`state: 'closed'`) và đẩy tin `'alert'` qua WebSocket.
  - Nếu người dùng đang lọc chỉ xem cảnh báo `"Đang mở (open)"` (`alertState === 'open'`) và dòng cảnh báo đó đang nằm trên bảng (`existing`): dòng 291 gọi **`existing.remove()`** làm dòng cảnh báo biến mất khỏi danh sách đang mở ngay trước mắt!
  - Còn nếu cảnh báo vẫn đang mở (chỉ cập nhật đỉnh nhiệt độ `peak value` mới hoặc vừa được đồng nghiệp ở máy khác bấm `Ack`), dòng 293 cập nhật `existing.outerHTML = alertRowHtml(a)`.
  - Nếu là cảnh báo mới tinh chưa có trên bảng và khớp bộ lọc hiện tại: chèn ngay lên đầu bảng `'afterbegin'`!

---

## PHẦN 5: MÀN HÌNH CHẤT LƯỢNG MẠNG (PDR & RTT PING) — `views/network.js` (300 DÒNG)

Màn hình `#/network` phục vụ trực tiếp việc thu thập số liệu thực nghiệm viết báo cáo cho các **Bài đo T2 (1-hop), T3 (2-hop), T4 (Khoảng cách/vật cản) và T5 (Độ trễ RTT Ping)**.

### 5.1. Khung Giao diện Đánh giá PDR & Độ trễ RTT (Dòng 1–115)

```js
12: export async function mount(root, ctx) {
13:   let rangeMs = 0; // Mặc định toàn bộ phiên đo
14:   let pingNode = '';
15:   let pdrChart = null;
16:   const cleanups = [];
```

- **Dòng 13**: Mặc định `rangeMs = 0` (`"Toàn bộ dữ liệu"`) để thống kê đầy đủ trọn vẹn một ca đo kiểm, kèm hộp chọn `#nw-range` lọc 15 phút / 1 giờ / 6 giờ / 24 giờ và 3 nút xuất báo cáo nhanh: `readings.csv`, `pings.csv`, `events.csv`.
- **Dòng 44–108**:
  - Panel 1: 4 thẻ KPI tổng hợp PDR toàn mạng, biểu đồ cột `<canvas id="nw-pdr-chart">` và bảng chi tiết 11 cột cho từng Node (`Gói kỳ vọng`, `Gói nhận được`, `Gói mất`, `Đoạn đứt seq (gap_count)`, `PDR (%)`, `Retry TB`, `RSSI TB`, `LQI TB`).
  - Panel 2: Chọn lọc Node đo Ping (`#nw-ping-node`), nút `Bắn 5 gói Ping` (chỉ hiện khi `ctx.isAdmin === true`), 4 thẻ KPI phân phối độ trễ (`n`, `Loss %`, `avg`, `min`, `P50 / P95`, `max`) và bảng kết quả từng gói Ping (`RTT (ms)` End-to-End vs `APS ACK (ms)` tầng vận chuyển Zigbee).

### 5.2. Hiển thị Thống kê PDR theo Khoảng trống `seq` & Biểu đồ Cột Trục Kép `loadPdr()` (Dòng 117–207)

```js
117:   async function loadPdr() {
118:     const qs = new URLSearchParams();
119:     const b = getBounds();
120:     if (b.from_ms) qs.set('from_ms', String(b.from_ms));
121:     if (b.to_ms) qs.set('to_ms', String(b.to_ms));
122:     const res = await apiFetch(`/api/v1/stats/network?${qs}`);
123:     const sum = res.summary || {};
124:     const nodes = res.nodes || [];
```

- **Bản chất thuật toán tính PDR (Packet Delivery Ratio) không bị sai lệch khi Node Reset (`boot_id`)**:
  - Mỗi nút ESP32-H2 đánh số thứ tự gói tăng dần `seq = 1, 2, 3...` trong mỗi lần khởi động `boot_id`.
  - Nếu trong phiên `boot_id = 1`, Server nhận được các số `seq = [10, 11, 14, 15, 18]`:
    - Tổng số gói nút thực sự đã phát là: $\text{expected} = \text{max\_seq} - \text{min\_seq} + 1 = 18 - 10 + 1 = 9$ gói.
    - Số gói tới đích thành công (đã khử trùng): $\text{received} = 5$ gói.
    - Số gói rớt trên sóng vô tuyến: $\text{lost} = 9 - 5 = 4$ gói (nằm trong `gap_count = 2` đoạn đứt là `11 -> 14` mất 2 gói `12, 13` và `15 -> 18` mất 2 gói `16, 17`).
    - Tỷ lệ giao gói thành công: $\text{PDR} = \frac{5}{9} \times 100\% = 55.56\%$.
  - Trên bảng dòng 154, huy hiệu PDR tự động phân 3 ngưỡng màu kỹ thuật: $\ge 95\%$ màu xanh đạt chuẩn thiết kế (`pill-ok`), $80\%..94.99\%$ màu cam cảnh báo (`pill-warn`), $< 80\%$ màu đỏ suy hao nặng (`pill-danger`).

```js
172:     const Chart = await loadChartJs();
173:     if (pdrChart) pdrChart.destroy();
174:     const canvas = document.getElementById('nw-pdr-chart');
175:     pdrChart = new Chart(canvas.getContext('2d'), {
176:       type: 'bar',
177:       data: {
178:         labels: nodes.map((n) => `Node #${n.node_id} (${n.hops ?? '?'}h)`),
179:         datasets: [
180:           {
181:             label: 'PDR (%)',
182:             data: nodes.map((n) => n.pdr_pct ?? 0),
183:             backgroundColor: nodes.map((n) => n.role === 'relay' ? 'rgba(167,139,250,0.75)' : 'rgba(56,189,248,0.75)'),
184:             borderRadius: 6,
185:             yAxisID: 'y',
186:           },
187:           {
188:             label: 'LQI Trung bình (0..255)',
189:             data: nodes.map((n) => n.avg_lqi ?? 0),
190:             backgroundColor: 'rgba(34,197,94,0.55)',
191:             borderRadius: 6,
192:             yAxisID: 'y1',
193:           },
194:         ],
195:       },
...
200:         scales: {
201:           x: { ticks: { color: '#94a3b8' }, grid: { display: false } },
202:           y: { min: 0, max: 105, ticks: { color: '#94a3b8' }, title: { display: true, text: 'PDR (%)', color: '#94a3b8' } },
203:           y1: { position: 'right', min: 0, max: 255, grid: { drawOnChartArea: false }, ticks: { color: '#94a3b8' }, title: { display: true, text: 'LQI', color: '#94a3b8' } },
204:         },
```

- **Giải thích Biểu đồ Cột Trục Tung Kép (Dual Y-Axis Bar Chart, Dòng 172–206)**:
  - Đại lượng `PDR` có thang đo `0..100%`, trong khi chỉ số chất lượng liên kết `LQI` của IEEE 802.15.4 có thang đo `0..255`. Nếu vẽ chung trên 1 trục tung thì cột PDR sẽ bị lùn đi một nửa khó quan sát!
  - Giải pháp: Khai báo 2 trục tung độc lập:
    - Trục trái `y` (`min: 0, max: 105`) gắn cho cột `PDR (%)` (tô màu tím cho cột Relay và xanh lam cho cột Leaf).
    - Trục phải `y1` (`position: 'right', min: 0, max: 255`, tắt đường kẻ ngang `grid: { drawOnChartArea: false }` để không bị rối lưới với trục trái!) gắn cho cột `LQI Trung bình` màu xanh lá.

### 5.3. Phân tích Độ trễ RTT Ping (`avg`, `P50`, `P95`) & Lắng nghe Realtime (Dòng 209–300)

- **Dòng 209–250 (`loadPings`)**:
  - Gọi `/api/v1/stats/pings?limit=100` để hiển thị các tham số thống kê chuẩn viễn thông:
    - **`avg` & `min` / `max`**: Trung bình cộng và biên độ nhỏ nhất / lớn nhất.
    - **`P50` (Trung vị - Median) & `P95` (Phân vị thứ 95)**: Tại sao đo mạng không dây phải cần `P50` và `P95`? Vì sóng Zigbee thỉnh thoảng gặp nhiễu Wi-Fi phải CSMA/CA backoff hoặc MAC retry làm 1 gói vọt lên `180 ms`, kéo lệch số trung bình `avg`. Chỉ số `P50 = 38 ms` cho biết 50% số gói nhanh hơn 38 ms, và `P95 = 47 ms` khẳng định 95% số gói đảm bảo độ trễ dưới 47 ms!
    - So sánh cột **`RTT (ms)`** (khứ hồi ứng dụng Gateway $\rightarrow$ Relay $\rightarrow$ Leaf $\rightarrow$ Relay $\rightarrow$ Gateway, ~18 ms cho 1-hop và ~40 ms cho 2-hop) với cột **`APS ACK (ms)`** (xác nhận tầng Zigbee APS).
- **Dòng 252–299**:
  - Gắn các bộ lọc, 3 nút xuất CSV, nút `#nw-send-ping` (mặc định bắn 5 gói tới `pingNode` đang chọn, hoặc tới Node #3 2-hop nếu đang để `"Tất cả Node"`).
  - Lắng nghe `ctx.liveSocket.on('ping', () => loadPings())` để ngay khi Gateway trả kết quả lô 5 gói Ping lên Server, bảng và các chỉ số `P50`/`P95` tự động nhảy số mới ngay lập tức!

---

## PHẦN 6: MÀN HÌNH QUẢN TRỊ TỪ XA — `views/admin.js` (367 DÒNG)

Màn hình `#/admin` là trung tâm điều hành Downlink hai chiều (`Web Admin -> FastAPI Server -> ESP32-C6 Gateway -> ESP32-H2 Node`) đồng thời kiểm chứng chặt chẽ cơ chế phân quyền **RBAC (`admin` vs `viewer`)**.

### 6.1. Cơ chế Khóa Giao diện Chế độ Chỉ xem cho `viewer` (Dòng 1–182)

```js
5: export async function mount(root, ctx) {
6:   const cleanups = [];
7:   const disabledAttr = ctx.isAdmin ? '' : 'disabled';
8: 
9:   root.innerHTML = `
10:     ${!ctx.isAdmin ? `
11:       <div class="banner-readonly">
12:         Bạn đang đăng nhập với quyền <strong>VIEWER</strong> (chỉ đọc). Các biểu mẫu điều khiển từ xa đã được khóa. Hãy đăng nhập tài khoản <strong>admin</strong> để gửi lệnh xuống Gateway &amp; Node.
13:       </div>
14:     ` : ''}
```

- **Bảo vệ Kép Frontend + Backend (Defense in Depth)**:
  - Ở Frontend: Biến `const disabledAttr = ctx.isAdmin ? '' : 'disabled'` được nhúng vào toàn bộ các thẻ `<input ... ${disabledAttr}>` và `<select ... ${disabledAttr}>`, đồng thời các nút `<button type="submit">` được ẩn hẳn khỏi HTML khi `!ctx.isAdmin`. Nhờ vậy người dùng `viewer` vẫn xem được toàn bộ bảng ngưỡng nhiệt độ hiện tại và lịch sử hàng đợi lệnh Downlink một cách minh bạch, nhưng không thể bấm sửa.
  - Ở Backend (chúng ta sẽ kiểm thử bằng Pytest ở Bài 03!): Kể cả khi một hacker mở F12 tự gọi API `POST /api/v1/nodes/1/config` bằng token của `viewer`, Backend FastAPI vẫn chặn đứng bằng mã lỗi **`403 Forbidden`**!

### 6.2. Bốn Khu vực Điều khiển Downlink & Bảng Hàng đợi Lệnh (Dòng 16–253)

1. **Panel 1 — Cấu hình Ngưỡng Cảnh báo Nhiệt độ (`#adm-th-form`, dòng 18–66 & `loadThresholds`, dòng 191–227)**:
   - Cho phép đặt ngưỡng **Mặc định toàn mạng (Global)** (`node_id: null`) hoặc **Ghi đè riêng cho từng Node** (`node_id: 1..5`, ví dụ Node #5 đặt trong tủ lạnh cần ngưỡng `-5°C .. 8°C` khác với nhiệt độ phòng `10°C .. 35°C`).
   - Ô tích chọn `#th-push` (`push_to_nodes: true`): Không chỉ lưu ngưỡng cảnh báo trên Server mà còn tự động sinh lệnh Downlink `set_config` gửi qua sóng Zigbee xuống tận vi điều khiển ESP32-H2 để cập nhật thanh ghi so sánh nhiệt phần cứng (Hardware Comparator) bên trong chip cảm biến **MCP9808**!
   - Bảng bên dưới liệt kê mọi ngưỡng đang áp dụng kèm nút đỏ `Xoá riêng` (`[data-del-th]`, gọi `DELETE /api/v1/thresholds/${nid}`) để đưa nút đó quay về dùng ngưỡng mặc định chung.
2. **Panel 2 — Điều chỉnh Chu kỳ Đo / Gửi từ xa (`#adm-cfg-form`, dòng 69–104 & dòng 273–295)**:
   - Gửi `POST /api/v1/nodes/${nid}/config` với payload linh hoạt (chỉ gửi những trường người dùng thực sự nhập khác rỗng `!== ''`: `report_period_s`, `sample_period_s`, `alert_high_c`, `alert_low_c`).
3. **Panel 3 — Mở Mạng Gia nhập `Permit Join` & Công cụ Đo kiểm (Dòng 108–147 & dòng 297–343)**:
   - Trong chuẩn bảo mật Zigbee 3.0, bình thường mạng khóa không cho thiết bị lạ tự ý gia nhập (`permit_join = 0`). Khi cần thêm nút cảm biến mới vào mạng, kỹ sư chọn `#pj-target`:
     - `"gateway"` (`target: 'gateway', node_id: null`): Mở gia nhập trên toàn Coordinator ESP32-C6.
     - `"node:1"` hoặc `"node:2"` (`target: 'node', node_id: 1` hoặc `2`): Ra lệnh mở `Permit Join` **đích danh trên một nút Relay Router cụ thể** trong `60s / 120s / 180s` (hoặc `0s` để đóng mạng ngay lập tức) — cực kỳ hữu ích khi thực hành bài đo T3 muốn ép nút Leaf ở xa bắt cặp trực tiếp qua Relay #1 hoặc Relay #2!
   - Kèm 2 nút công cụ đo hiện trường: `Bắn 5 gói Ping RTT` và `Nháy LED Identify (10s)` (giúp kỹ sư xác định đúng bo mạch nào đang cầm trên tay tương ứng với `Node #3` trên màn hình!).
4. **Panel 4 — Bảng Theo dõi Vòng đời Lệnh Downlink Thời gian thực (Dòng 150–190, 229–252 & 347–366)**:

```js
347:   cleanups.push(
348:     ctx.liveSocket.on('command', (c) => {
349:       if (!c) return;
350:       const tbody = document.getElementById('adm-cmd-tbody');
351:       if (!tbody) return;
352:       const existing = tbody.querySelector(`tr[data-cmd-id="${c.cmd_id}"]`);
353:       if (existing) {
354:         existing.outerHTML = cmdRowHtml(c);
355:       } else {
356:         if (tbody.querySelector('td[colspan]')) tbody.innerHTML = '';
357:         tbody.insertAdjacentHTML('afterbegin', cmdRowHtml(c));
358:       }
359:     })
360:   );
```

- **Hiểu rõ vòng đời Bất đồng bộ 3 bước của Lệnh Downlink tới Nút Ngủ (Sleepy End Device)**:
  - Vì các nút Leaf (ESP32-H2 SED) tắt bộ thu vô tuyến để ngủ tiết kiệm pin, Server **không thể** kết nối thẳng tới nút Leaf bất kỳ lúc nào được! Hệ thống sử dụng kiến trúc **Hàng đợi Lệnh Đồng bộ (Command Queue)**:
    1. **`pending` (Vàng cam)**: Admin vừa bấm nút trên Web -> lệnh được lưu vào bảng `commands` trên MySQL kèm thời điểm `created_ms`.
    2. **`sent` (Xanh dương)**: Ở nhịp đồng bộ kế tiếp (mỗi 5s), Gateway ESP32-C6 gọi `/api/v1/gateway/sync` nhận lệnh về RAM của Gateway và phát qua Zigbee khi nút đích thức dậy Poll -> Server ghi nhận `sent_ms`.
    3. **`ok` (Xanh lá) / `fail` hoặc `timeout` (Đỏ)**: Khi ESP32-H2 thực thi xong và gửi xác nhận ZCL ACK ngược về Gateway, Gateway báo `cmd_acks` lên Server -> Server cập nhật `acked_ms` và bắn sự kiện WebSocket `'command'`.
  - Nhờ đoạn code dòng 348–359, sinh viên ngồi nhìn bảng Hàng đợi lệnh trên Web sẽ thấy huy hiệu trạng thái của dòng `#cmd_id` tự động nhảy màu trực tiếp từ **`pending` $\rightarrow$ `sent` $\rightarrow$ `ok`** trong vài giây mà không cần bấm F5!

---

> **Tổng kết Bài 02**: Tới đây bạn đã làm chủ 100% mã nguồn của toàn bộ 6 màn hình giao diện Frontend, hiểu tận gốc cách vận hành của cả 3 tầng Lazy Loading (Dynamic `import()`, Viewport `IntersectionObserver`, Cursor Infinite Scroll) và kỹ thuật dựng đồ họa SVG cây mạng đa chặng. Hãy bước sang **Bài 03 (`03_cong_cu_mo_phong_do_nang_luong_va_pytest.md`)** để khám phá bộ công cụ Python giả lập phần cứng, tính toán năng lượng theo Datasheet mạch nguyên lý và hệ thống kiểm thử tự động `pytest`!
