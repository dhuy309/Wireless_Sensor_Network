# Bài 02: Giải Thích Từng Dòng Code `gw_registry` — Bảng 16 Node Đa Chặng, Bộ Lọc Chống Trùng LRU, Giám Sát Sống/Chết & Hàng Đợi Vòng Sinh Tự Động Bằng Macro `##`

Chào bạn! Sau khi đã khởi tạo phần cứng, đồng hồ UTC và sóng Wi-Fi ở Bài 01, hôm nay chúng ta bước vào **"trái tim dữ liệu trên RAM"** của Gateway `ESP32-C6`: module **`gw_registry`**.

Hãy hình dung trong Gateway có **2 thế giới chạy ở 2 tốc độ hoàn toàn khác nhau**:
1. **Thế giới Zigbee 802.15.4 (`zb_coord` task)**: Bất cứ lúc nào trong ngày, một trong các Node cảm biến `ESP32-H2` (Relay hoặc Leaf) đều có thể bắn gói tin nhiệt độ nhị phân 39 byte về Gateway trong vài mili-giây.
2. **Thế giới Wi-Fi HTTP (`gw_uplink` task)**: Cứ mỗi `5 giây` (hoặc sớm hơn khi có dữ liệu gấp) mới gom một mẻ (batch) dữ liệu đóng gói thành chuỗi JSON gửi qua mạng TCP/IP lên máy chủ FastAPI. Nếu mạng Wi-Fi phòng lab chập chờn mất mạng vài phút, HTTP sẽ tạm dừng, nhưng Zigbee **vẫn phải tiếp tục nhận và lưu dữ liệu không được rơi rớt!**.

Module **`gw_registry`** chính là **cơ sở dữ liệu trong bộ nhớ RAM (In-Memory Registry & Circular Queues)** đứng ở giữa làm cầu nối an toàn đa luồng (thread-safe) cho toàn bộ Gateway!

Trong Bài 02 này, chúng ta sẽ giải thích cặn kẽ **100% từng dòng code từ dòng 1 đến dòng cuối cùng** của:
1. `gateway/components/gw_registry/CMakeLists.txt` (5 dòng).
2. `gateway/components/gw_registry/include/gw_registry.h` (144 dòng).
3. `gateway/components/gw_registry/gw_registry.c` (413 dòng).

---

## Sơ Đồ Kiến Trúc Bộ Nhớ, Con Trỏ & Luồng Dữ Liệu Của `gw_registry`

```mermaid
flowchart TB
    subgraph TASKS_IN ["Các Task Ghi Dữ Liệu Vào Registry"]
        ZB["zb_coord Task\n(Gói Telemetry, Leave, Config ACK)"]
        PING["zb_ping Worker Task\n(Kết quả đo RTT Ping)"]
        BTN["gw_btn Task\n(Sự kiện nhấn nút BOOT)"]
        CMD["gw_cmd Dispatcher\n(Kết quả thực thi lệnh từ Server)"]
    end

    MTX{{"Khóa Bảo Vệ Đa Luồng\nSemaphoreHandle_t s_mtx (Mutex)"}}

    subgraph RAM_DB ["Vùng Nhớ Tĩnh .bss Của gw_registry.c"]
        NODES["Bảng Trạng Thái Mạng\ngw_node_entry_t s_nodes[16]\n+ Cửa sổ chống trùng recent_seqs[8]\n+ Suy luận đa chặng parent_node_id & hops"]
        RQ["Hàng Đợi Vòng Nhiệt Độ\ns_rq[128] (head, cnt)"]
        EQ["Hàng Đợi Vòng Sự Kiện\ns_eq[64] (head, cnt)"]
        PQ["Hàng Đợi Vòng Đo RTT\ns_pq[64] (head, cnt)"]
        AQ["Hàng Đợi Vòng Phản Hồi Lệnh\ns_aq[32] (head, cnt)"]
    end

    subgraph TASKS_OUT ["Đầu Ra Dữ Liệu"]
        CSV["Cổng USB Serial\nprintf('[CSV_RAW],...')"]
        UP["gw_uplink Task\n1. snapshot_nodes() + peek_*()\n2. Gửi HTTP POST JSON\n3. Chỉ khi HTTP 200 OK -> gọi pop_*()!"]
    end

    ZB & PING & BTN & CMD --> MTX
    MTX --> NODES & RQ & EQ & PQ & AQ
    NODES --> CSV
    NODES & RQ & EQ & PQ & AQ --> UP
```

---

## Phần 1: `gateway/components/gw_registry/CMakeLists.txt` (Dòng 1–5)

```cmake
1: idf_component_register(
2:     SRCS "gw_registry.c"
3:     INCLUDE_DIRS "include"
4:     REQUIRES wsn_proto gw_time freertos esp_timer
5: )
```

**Giải thích từng dòng:**
- **Dòng 1–3**: Đăng ký component `gw_registry` gồm file nguồn `"gw_registry.c"` và thư mục chứa file header công khai `"include"`.
- **Dòng 4 (`REQUIRES wsn_proto gw_time freertos esp_timer`)**:
  - `wsn_proto`: Cần định nghĩa cấu trúc gói tin nhị phân `wsn_telemetry_pkt_t`, cờ `WSN_FLAG_IS_RELAY` và hàm chuyển địa chỉ MAC 64-bit sang chuỗi `wsn_ieee_to_str()`.
  - `gw_time`: Cần `gw_time_now_ms()` để đóng dấu thời gian UTC cho từng mẫu đo và từng sự kiện mạng.
  - `freertos`: Cần thư viện `freertos/semphr.h` để tạo khóa bảo vệ `Mutex` (`xSemaphoreCreateMutex`).
  - `esp_timer`: Cần đồng hồ đơn điệu `esp_timer_get_time()` để theo dõi thời gian im lặng (liveness timeout) của từng Node mà không sợ bị ảnh hưởng khi đồng hồ UTC nhảy giờ!

---

## Phần 2: Giải Thích Từng Dòng `gw_registry.h` (Dòng 1–144)

### 2.1. Cụm dòng 1–18: Header, Cổng `extern "C"` và các hằng số sức chứa (`#define`)

```c
1: #pragma once
2: 
3: #include <stdbool.h>
4: #include <stddef.h>
5: #include <stdint.h>
6: #include "wsn_proto.h"
7: 
8: #ifdef __cplusplus
9: extern "C" {
10: #endif
11: 
12: #define GW_MAX_NODES            16
13: #define GW_READING_QUEUE_CAP    128
14: #define GW_EVENT_QUEUE_CAP      64
15: #define GW_PING_QUEUE_CAP       64
16: #define GW_CMD_ACK_QUEUE_CAP    32
17: #define GW_DUP_SEQ_HISTORY      8
18: 
```

**Giải thích từng dòng cho người mới học C:**
- **Dòng 4 (`#include <stddef.h>`)**: Thư viện chuẩn C định nghĩa kiểu dữ liệu **`size_t`** (số nguyên không dấu chuyên dùng để biểu diễn kích thước bộ nhớ và số lượng phần tử mảng — trên `ESP32-C6` 32-bit, `size_t` rộng 32 bit) và hằng con trỏ rỗng **`NULL`**.
- **Dòng 12–17 (Các hằng số định cỡ vùng nhớ tĩnh)**: Trong lập trình nhúng vi điều khiển (RAM của ESP32-C6 là `512 KB` SRAM), người kỹ sư giỏi luôn thiết kế **giới hạn bộ nhớ cố định biết trước lúc biên dịch** thay vì cấp phát danh sách liên kết vô hạn gây hết RAM:
  - `GW_MAX_NODES` (`16`): Bảng quản lý tối đa 16 Node cảm biến trong mạng PAN (dư sức cho mô hình 5–10 Node thực tế và mở rộng).
  - `GW_READING_QUEUE_CAP` (`128`): Hàng đợi lưu đệm tối đa **128 bản ghi nhiệt độ** khi mất kết nối Wi-Fi/Server.
  - `GW_EVENT_QUEUE_CAP` (`64`): Hàng đợi lưu tối đa **64 sự kiện mạng** (`node_joined`, `route_changed`, `relay_lost`...).
  - `GW_PING_QUEUE_CAP` (`64`): Hàng đợi lưu tối đa **64 kết quả đo độ trễ RTT Ping**.
  - `GW_CMD_ACK_QUEUE_CAP` (`32`): Hàng đợi lưu tối đa **32 biên nhận thực thi lệnh điều khiển** (`cmd_ack`).
  - `GW_DUP_SEQ_HISTORY` (`8`): Cửa sổ nhớ **8 số thứ tự gói tin (`seq`) gần nhất** của mỗi Node để lọc bỏ các gói tin gửi trùng.

---

### 2.2. Cụm dòng 19–61: Cấu trúc Hồ sơ Node (`gw_node_entry_t`) & Bản ghi Nhiệt độ (`gw_reading_record_t`)

```c
19: typedef struct {
20:     bool     used;
21:     uint8_t  node_id;
22:     char     ieee_str[24];
23:     uint16_t short_addr;
24:     bool     is_relay;
25:     uint16_t parent_short;
26:     int16_t  parent_node_id;    /* 0 = Gateway, 1..5 = Relay node_id, -1 = unknown */
27:     uint8_t  hops;
28:     uint8_t  lqi;
29:     int8_t   rssi;
30:     bool     online;
31:     int64_t  last_seen_ms;
32:     int64_t  last_seen_up_ms;
33:     uint16_t report_period_s;
34:     uint16_t sample_period_s;
35:     float    alert_high_c;
36:     float    alert_low_c;
37: 
38:     /* Duplicate suppression state (LRU window over (boot_id, seq)) */
39:     uint16_t last_boot_id;
40:     uint32_t recent_seqs[GW_DUP_SEQ_HISTORY];
41:     uint8_t  recent_seq_idx;
42: } gw_node_entry_t;
43: 
44: typedef struct {
45:     uint8_t  node_id;
46:     char     ieee_str[24];
47:     uint16_t short_addr;
48:     bool     is_relay;
49:     uint16_t boot_id;
50:     uint32_t seq;
51:     uint32_t node_uptime_ms;
52:     float    temp_c;
53:     uint8_t  flags;
54:     uint8_t  retry;
55:     uint16_t period_s;
56:     uint8_t  hops;
57:     uint16_t parent_short;
58:     int8_t   rssi;
59:     uint8_t  lqi;
60:     int64_t  gw_rx_ms;
61: } gw_reading_record_t;
```

**Phân tích sâu cách chọn kiểu dữ liệu cho từng trường (cực kỳ đáng học cho người mới):**
- **`typedef struct { ... } gw_node_entry_t;`** (Dòng 19–42 — Hồ sơ trạng thái tức thời của 1 Node):
  - `bool used;` (dòng 20): Đánh dấu ô nhớ trong mảng `s_nodes[16]` đã có Node chiếm chỗ (`true`) hay còn đang trống (`false`).
  - `uint8_t node_id;` (dòng 21): Mã định danh logic cố định của Node (ví dụ `1, 2` là Relay; `3, 4, 5` là Leaf). Dùng `uint8_t` (`0..255`) tiết kiệm RAM tối đa.
  - `char ieee_str[24];` (dòng 22): Địa chỉ phần cứng MAC IEEE EUI-64 dạng chuỗi thập lục phân `"aa:bb:cc:dd:ee:ff:00:11"` (gồm 16 chữ số hex + 7 dấu hai chấm `:` + 1 byte kết thúc chuỗi `'\0'` = **đúng 24 byte**!).
  - `uint16_t short_addr;` & `uint16_t parent_short;` (dòng 23, 25): Trong chuẩn Zigbee IEEE 802.15.4, mỗi thiết bị khi gia nhập mạng được cấp một **địa chỉ mạng ngắn 16-bit** (`0x0000` luôn thuộc về Gateway Coordinator, các Router/End Device nhận địa chỉ như `0x3A1F`, `0x7B02`...). Kiểu `uint16_t` khớp đúng 16 bit này.
  - `int16_t parent_node_id;` (dòng 26): **Hãy để ý tại sao `node_id` là `uint8_t` không dấu, mà `parent_node_id` lại là `int16_t` CÓ DẤU?**
    - Vì `parent_node_id` cần biểu diễn **3 miền giá trị**:
      - `0`: Cha trực tiếp của Node này chính là **Gateway Coordinator** (`parent_short == 0x0000`).
      - `1..255`: Cha của Node này là một **Node Relay** đã biết (ví dụ Leaf `#3` nối qua Relay `#1` -> `parent_node_id = 1`).
      - **`-1`**: Chưa xác định được cha là Node nào (ví dụ Leaf gửi gói tin về trước khi Relay kịp gửi gói đầu tiên để khai báo `short_addr` của Relay). Muốn chứa được số âm `-1` lẫn toàn bộ dải `0..255`, kiểu `int16_t` là lựa chọn hoàn hảo!
  - `uint8_t hops;` (dòng 27): Số chặng truyền không dây về tới Gateway (`1` = nối thẳng Gateway, `2` = đi qua 1 Relay, `3` = đi qua 2 tầng Relay...).
  - `uint8_t lqi;` & `int8_t rssi;` (dòng 28–29): `LQI` (*Link Quality Indicator* từ `0` đến `255` không dấu -> `uint8_t`), còn `RSSI` (*Received Signal Strength Indicator* từ `-100 dBm` đến `0 dBm` là số âm -> bắt buộc có dấu `int8_t`).
  - **`int64_t last_seen_ms;` vs `int64_t last_seen_up_ms;`** (dòng 31–32): **Một kinh nghiệm thiết kế hệ thống nhúng vàng ngọc!**
    - `last_seen_ms` lưu giờ thực UTC (`gw_time_now_ms()`) để hiển thị lên Web Dashboard ("Lần cuối thấy Node 3 lúc 14:30:05").
    - `last_seen_up_ms` lưu thời gian chạy đơn điệu từ lúc bật chip (`esp_timer_get_time() / 1000LL`). Tại sao không lấy `now_ms - last_seen_ms` để kiểm tra Node mất kết nối? Hãy tưởng tượng lúc mới bật nguồn chưa có Internet, `last_seen_ms = 5000 ms` (5 giây). Đúng 1 giây sau, FastAPI đồng bộ giờ làm `now_ms` nhảy vọt lên `1,765,950,000,000 ms` (năm 2026)! Nếu lấy `now_ms - last_seen_ms`, hiệu số vọt lên 56 năm -> toàn bộ Node bị báo động giả `OFFLINE`! Dùng riêng `last_seen_up_ms` giúp bộ đếm timeout chạy bằng đồng hồ đơn điệu không bao giờ bị nhảy số!
  - `float alert_high_c; float alert_low_c;` (dòng 35–36): Ngưỡng cảnh báo nhiệt độ cao/thấp đã quy đổi từ đơn vị `0.01 °C` (số nguyên `int16_t` trên sóng Zigbee) ra số thực dấu phẩy động `float` (độ `°C`, ví dụ `35.00f`) sẵn sàng đóng gói JSON.
  - `uint16_t last_boot_id; uint32_t recent_seqs[8]; uint8_t recent_seq_idx;` (dòng 39–41): Bộ nhớ vòng 8 phần tử lưu các mã `seq` vừa nhận trong phiên khởi động `last_boot_id` hiện tại của Node để chống trùng lặp gói tin.
- **`typedef struct { ... } gw_reading_record_t;`** (Dòng 44–61 — Một mẫu đo nhiệt độ lịch sử chờ đẩy lên Server): Lưu ảnh chụp đầy đủ tại thời điểm nhận gói tin: định danh Node, `boot_id`, `seq`, `node_uptime_ms`, nhiệt độ `temp_c`, cờ `flags`, số lần phát lại `retry`, chu kỳ báo cáo `period_s`, định tuyến tại thời điểm đó (`hops`, `parent_short`, `rssi`, `lqi`) và thời điểm Gateway nhận được gói `gw_rx_ms` (`int64_t`).

---

### 2.3. Cụm dòng 63–92: Các cấu trúc Sự kiện, Ping RTT, Phản hồi Lệnh & Siêu dữ liệu Zigbee

```c
63: typedef struct {
64:     int64_t ts_ms;
65:     char    type[24];
66:     int16_t node_id;            /* -1 if network-wide event */
67:     char    detail[96];
68: } gw_event_record_t;
69: 
70: typedef struct {
71:     int64_t  ts_ms;
72:     uint8_t  node_id;
73:     uint16_t token;
74:     float    rtt_ms;
75:     float    aps_ack_ms;
76:     uint8_t  hops;
77:     bool     ok;
78: } gw_ping_record_t;
79: 
80: typedef struct {
81:     uint32_t cmd_id;
82:     char     status[12];        /* "ok" or "fail" */
83:     char     detail[64];
84: } gw_cmd_ack_record_t;
85: 
86: typedef struct {
87:     uint16_t pan_id;
88:     uint8_t  channel;
89:     uint16_t permit_join_s;
90:     uint8_t  nodes_known;
91: } gw_zb_meta_t;
```

**Giải thích từng cấu trúc:**
- **`gw_event_record_t` (Dòng 63–68)**: Bản ghi nhật ký sự kiện mạng gửi lên bảng `events` của Server. `type[24]` chứa tên sự kiện (như `"node_joined"`, `"route_changed"`, `"relay_lost"`, `"duplicate_dropped"`). `node_id` dùng `int16_t` để khi sự kiện thuộc về toàn mạng (như `"gw_boot"`, `"permit_join"` toàn cục) thì gán `-1` (khi lên JSON sẽ chuyển thành `null`). `detail[96]` chứa câu mô tả chi tiết cho con người đọc trên Dashboard.
- **`gw_ping_record_t` (Dòng 70–78)**: Kết quả 1 mũi thăm dò độ trễ 2 chiều (`rtt_ms` tính đến phần trăm mili-giây nên dùng `float`, độ trễ tầng MAC/APS `aps_ack_ms`, số chặng `hops`, mã đối chiếu `token` và cờ thành công `ok`).
- **`gw_cmd_ack_record_t` (Dòng 80–84)**: Báo cáo kết quả thực thi lệnh điều khiển có khóa chính `cmd_id` (khớp với bảng `commands` trên MySQL), trạng thái `"ok"` hoặc `"fail"`, và mô tả `detail`.
- **`gw_zb_meta_t` (Dòng 86–91)**: Thông tin tổng quan mạng Zigbee của Coordinator: mã mạng `pan_id` (16-bit, ví dụ `0x1A62`), kênh tần số `channel` (`11..26`), thời gian mở cửa còn lại/vừa đặt `permit_join_s`, và tổng số Node đã biết `nodes_known`.

---

### 2.4. Cụm dòng 93–144: Nguyên mẫu các hàm giao diện công khai (Public API)

```c
93: void gw_registry_init(void);
94: 
95: void gw_registry_set_zb_meta(uint16_t pan_id, uint8_t channel, uint16_t permit_join_s);
96: void gw_registry_get_zb_meta(gw_zb_meta_t *out);
97: 
98: /**
99:  * @brief Ingest a telemetry frame from Zigbee: updates node table, resolves multi-hop
100:  *        parent_node_id, checks duplicate cache, logs raw CSV line, and enqueues for HTTP sync.
101:  * @return true if accepted (new), false if duplicate dropped.
102:  */
103: bool gw_registry_ingest_telemetry(const wsn_telemetry_pkt_t *pkt, uint16_t src_short,
104:                                   int8_t gw_hop_rssi, uint8_t gw_hop_lqi);
105: 
106: /**
107:  * @brief Lookup current 16-bit Zigbee short address of a logical node_id (1..5).
108:  */
109: bool gw_registry_find_short_by_node_id(uint8_t node_id, uint16_t *out_short, bool *out_is_relay);
110: 
111: /**
112:  * @brief Lookup logical node_id from 16-bit short address (0 for 0x0000, -1 if unknown).
113:  */
114: int16_t gw_registry_find_node_id_by_short(uint16_t short_addr);
115: 
116: void gw_registry_push_event(const char *type, int16_t node_id, const char *detail);
117: void gw_registry_push_ping(const gw_ping_record_t *ping);
118: void gw_registry_push_cmd_ack(uint32_t cmd_id, const char *status, const char *detail);
119: 
120: /**
121:  * @brief Periodic liveness check (detects node_offline / relay_lost when silence > 3*period + 15 s).
122:  */
123: void gw_registry_tick_liveness(void);
124: 
125: /* Snapshot & Batch Peek/Pop for HTTP Sync */
126: size_t gw_registry_snapshot_nodes(gw_node_entry_t *out, size_t max_items);
127: 
128: size_t gw_registry_peek_readings(gw_reading_record_t *out, size_t max_items);
129: void   gw_registry_pop_readings(size_t count);
130: 
131: size_t gw_registry_peek_events(gw_event_record_t *out, size_t max_items);
132: void   gw_registry_pop_events(size_t count);
133: 
134: size_t gw_registry_peek_pings(gw_ping_record_t *out, size_t max_items);
135: void   gw_registry_pop_pings(size_t count);
136: 
137: size_t gw_registry_peek_cmd_acks(gw_cmd_ack_record_t *out, size_t max_items);
138: void   gw_registry_pop_cmd_acks(size_t count);
139: 
140: bool   gw_registry_has_urgent_data(void);
141: 
142: #ifdef __cplusplus
143: }
144: #endif
```

**Giải thích tư duy thiết kế con trỏ trên các API này:**
- **Con trỏ chỉ đọc `const T *`** (ví dụ `const wsn_telemetry_pkt_t *pkt` ở dòng 103, `const gw_ping_record_t *ping` ở dòng 117): Truyền địa chỉ struct thay vì truyền giá trị để không phải copy vài chục byte lên Stack, đồng thời khóa `const` cam kết hàm chỉ đọc chứ không sửa dữ liệu gốc của người gọi.
- **Con trỏ tham số đầu ra (Out-parameters)** (ví dụ `gw_zb_meta_t *out` ở dòng 96, `uint16_t *out_short, bool *out_is_relay` ở dòng 109, và mảng đầu ra `gw_reading_record_t *out` ở dòng 128): Trong C, một hàm chỉ `return` được tối đa 1 giá trị đơn. Khi hàm `gw_registry_find_short_by_node_id` vừa muốn trả về `bool` (có tìm thấy không?), vừa muốn xuất ra cả địa chỉ `short_addr` lẫn cờ `is_relay`, người gọi sẽ truyền **địa chỉ của 2 biến hứng kết quả** vào `out_short` và `out_is_relay` để hàm ghi trực tiếp kết quả vào ô nhớ của người gọi! Đặc biệt hơn, vì tất cả dữ liệu được **sao chép ra mảng `out` riêng** bên dưới sự bảo vệ của Mutex, người gọi (`gw_uplink`) nhận được bản chụp (snapshot) nhất quán 100% mà không bao giờ sợ task Zigbee đang ghi đè giữa chừng!

---

## Phần 3: Giải Thích Từng Dòng `gw_registry.c` (Dòng 1–413)

### 3.1. Cụm dòng 1–28: Các biến tĩnh nội bộ (`s_`) và 4 Hàng đợi vòng trong vùng nhớ `.bss`

```c
1: #include "gw_registry.h"
2: #include <stdio.h>
3: #include <string.h>
4: #include "esp_log.h"
5: #include "esp_timer.h"
6: #include "freertos/FreeRTOS.h"
7: #include "freertos/semphr.h"
8: #include "gw_time.h"
9: 
10: static const char *TAG = "gw_reg";
11: 
12: static SemaphoreHandle_t s_mtx = NULL;
13: static gw_node_entry_t s_nodes[GW_MAX_NODES];
14: static gw_zb_meta_t s_zb_meta = {0};
15: 
16: /* Circular queues */
17: static gw_reading_record_t s_rq[GW_READING_QUEUE_CAP];
18: static size_t s_rq_head = 0, s_rq_cnt = 0;
19: 
20: static gw_event_record_t s_eq[GW_EVENT_QUEUE_CAP];
21: static size_t s_eq_head = 0, s_eq_cnt = 0;
22: 
23: static gw_ping_record_t s_pq[GW_PING_QUEUE_CAP];
24: static size_t s_pq_head = 0, s_pq_cnt = 0;
25: 
26: static gw_cmd_ack_record_t s_aq[GW_CMD_ACK_QUEUE_CAP];
27: static size_t s_aq_head = 0, s_aq_cnt = 0;
28: 
```

**Giải thích từng dòng:**
- **Dòng 12 (`static SemaphoreHandle_t s_mtx = NULL;`)**: Biến con trỏ quản lý **Mutex** (*Mutual Exclusion* — ổ khóa loại trừ tương hỗ). Giống như chìa khóa phòng đơn: tại một thời điểm chỉ **duy nhất 1 Task** cầm được chìa khóa `s_mtx` để đọc/sửa các bảng bên dưới; nếu Task thứ 2 muốn vào cùng lúc, FreeRTOS sẽ cho Task thứ 2 đứng đợi lịch sự ngoài cửa cho đến khi Task thứ 1 trả chìa khóa!
- **Dòng 13–27**: Toàn bộ mảng `s_nodes[16]` và 4 mảng hàng đợi vòng `s_rq[128]` (*reading queue*), `s_eq[64]` (*event queue*), `s_pq[64]` (*ping queue*), `s_aq[32]` (*ack queue*) đều khai báo `static` ở cấp file -> chúng nằm cố định trong phân vùng RAM tĩnh **`.bss`** (được hệ thống tự động xóa toàn bộ về `0` ngay khi chip vừa bật điện, và không chiếm 1 byte nào trên Stack của bất kỳ Task nào!).
- Mỗi hàng đợi vòng chỉ cần đúng **2 biến chỉ số `size_t`**:
  - `head` (`s_rq_head`...): Vị trí của **phần tử cũ nhất** đang đứng đầu hàng chờ lấy đi.
  - `cnt` (`s_rq_cnt`...): **Số lượng phần tử** hiện đang xếp hàng (từ `0` đến `CAP`). Từ `head` và `cnt`, vị trí đuôi hàng để chèn phần tử mới luôn tính được ngay lập tức bằng công thức đồng dư: `tail = (head + cnt) % CAP`!

---

### 3.2. Cụm dòng 29–68: Thuật toán suy luận cây định tuyến đa chặng (`parent_node_id` & `hops`)

```c
29: static int16_t resolve_parent_node_id_unlocked(uint16_t parent_short)
30: {
31:     if (parent_short == 0x0000U) {
32:         return 0; /* Gateway Coordinator */
33:     }
34:     if (parent_short >= 0xFFF8U) {
35:         return -1;
36:     }
37:     for (size_t i = 0; i < GW_MAX_NODES; i++) {
38:         if (s_nodes[i].used && s_nodes[i].short_addr == parent_short) {
39:             return (int16_t)s_nodes[i].node_id;
40:         }
41:     }
42:     return -1;
43: }
44: 
45: static void refresh_all_parent_ids_unlocked(void)
46: {
47:     uint8_t known = 0;
48:     for (size_t i = 0; i < GW_MAX_NODES; i++) {
49:         if (s_nodes[i].used) {
50:             known++;
51:             s_nodes[i].parent_node_id = resolve_parent_node_id_unlocked(s_nodes[i].parent_short);
52:             /* Refine hop count when parent is a known 1-hop Relay */
53:             if (s_nodes[i].parent_short == 0x0000U) {
54:                 s_nodes[i].hops = 1;
55:             } else if (s_nodes[i].parent_node_id > 0) {
56:                 for (size_t j = 0; j < GW_MAX_NODES; j++) {
57:                     if (s_nodes[j].used && s_nodes[j].node_id == (uint8_t)s_nodes[i].parent_node_id) {
58:                         uint8_t ph = (s_nodes[j].hops >= 1) ? s_nodes[j].hops : 1;
59:                         s_nodes[i].hops = (uint8_t)(ph + 1U);
60:                         break;
61:                     }
62:                 }
63:             }
64:         }
65:     }
66:     s_zb_meta.nodes_known = known;
67: }
```

**Giải thích từng dòng & bài toán thực tế của Zigbee:**
- **Tại sao tên hàm có hậu tố `_unlocked`?** Quy ước cực kỳ quan trọng trong lập trình hệ thống C: hậu tố `_unlocked` nhắc nhở người viết code rằng *"Hàm nội bộ này KHÔNG tự gọi `xSemaphoreTake(s_mtx)`, vì nó chỉ được gọi từ bên trong một hàm cha ĐÃ khóa `s_mtx` rồi!"*. Nếu hàm con lại gọi `xSemaphoreTake(s_mtx)` thêm lần nữa trên cùng một Mutex thường, task sẽ tự chờ chính mình vĩnh viễn (**Self-Deadlock**)!
- **Bài toán mạng Zigbee mà 2 hàm này giải quyết**:
  - Khi một Node Leaf (ví dụ `node_id = 3`) gia nhập mạng thông qua một Node Relay (ví dụ `node_id = 1`, đang có địa chỉ mạng Zigbee là `0x4A21`), stack Zigbee trên Leaf `#3` chỉ biết địa chỉ 16-bit của cha nó là `parent_short = 0x4A21` — Leaf `#3` hoàn toàn không biết `0x4A21` mang `node_id` số mấy!
  - **Hàm `resolve_parent_node_id_unlocked` (dòng 29–43)** dịch `parent_short` sang `parent_node_id`:
    - Dòng 31–33: Nếu `parent_short == 0x0000U` -> trong chuẩn Zigbee Pro, `0x0000` luôn luôn là Coordinator -> trả về `0` (cha là Gateway!).
    - Dòng 34–36: Nếu `parent_short >= 0xFFF8U` -> trong chuẩn Zigbee, dải `0xFFF8..0xFFFF` là các địa chỉ quảng bá đặc biệt / chưa gán (`0xFFFF` = Broadcast tất cả, `0xFFFD` = RxOnWhenIdle, `0xFFFC` = All Routers...) chứ không phải một thiết bị thật -> trả về `-1` (chưa rõ).
    - Dòng 37–41: Quét qua bảng `s_nodes[16]`, tìm xem có Node nào đang dùng địa chỉ `short_addr == parent_short` (`0x4A21`) không. Tìm thấy Relay `#1` -> trả về ngay `1`! Không thấy -> trả về `-1`.
- **Tại sao phải có `refresh_all_parent_ids_unlocked` (dòng 45–67) quét lại toàn bảng mỗi khi có bất kỳ gói tin nào đến?**
  - Hãy xét kịch bản thực tế: Giả sử lúc Gateway vừa khởi động lại, gói tin của **Leaf `#3`** (`parent_short = 0x4A21`) bay về Gateway **sớm hơn** gói tin của **Relay `#1`** (`short_addr = 0x4A21`) 2 giây!
  - Tại giây thứ 1 (khi Leaf `#3` tới): Relay `#1` chưa có trong bảng `s_nodes`, nên `Leaf #3` tạm có `parent_node_id = -1`.
  - Tại giây thứ 3 (khi Relay `#1` gửi gói tin đầu tiên khai báo `node_id = 1, short_addr = 0x4A21`): nhờ gọi `refresh_all_parent_ids_unlocked()`, vòng lặp `i` quét lại toàn bộ các Node đã biết, lập tức cập nhật cho **Leaf `#3`** biết cha của nó chính là **`parent_node_id = 1`**!
  - **Dòng 53–63 (Tinh chỉnh số chặng `hops` đa tầng chính xác)**:
    - Nếu nối thẳng Coordinator (`parent_short == 0x0000U`) -> chắc chắn `hops = 1`.
    - Nếu nối qua một Relay cha đã biết (`parent_node_id > 0`), vòng lặp `j` tìm hồ sơ của Relay cha `s_nodes[j]`, lấy số chặng của cha `ph = s_nodes[j].hops` rồi cộng thêm 1 chặng: **`s_nodes[i].hops = ph + 1`**! Nhờ vậy, dù mạng là **2-hop** (`Leaf -> Relay 1 -> Gateway`, `hops = 2`) hay **3-hop nối tiếp** (`Leaf -> Relay 2 -> Relay 1 -> Gateway`, `hops = 3`), sơ đồ cây Topology trên Web Dashboard luôn vẽ đúng tuyệt đối số tầng!
  - **Dòng 66**: Cập nhật luôn tổng số Node đang có mặt trong bảng vào `s_zb_meta.nodes_known = known;`.

---

### 3.3. Cụm dòng 69–110: Đẩy sự kiện vào hàng đợi vòng, Khởi tạo Registry & Truy xuất Metadata

```c
69: static void push_event_unlocked(const char *type, int16_t node_id, const char *detail)
70: {
71:     if (s_eq_cnt == GW_EVENT_QUEUE_CAP) {
72:         s_eq_head = (s_eq_head + 1U) % GW_EVENT_QUEUE_CAP;
73:         s_eq_cnt--;
74:     }
75:     size_t tail = (s_eq_head + s_eq_cnt) % GW_EVENT_QUEUE_CAP;
76:     s_eq[tail].ts_ms = gw_time_now_ms();
77:     strncpy(s_eq[tail].type, type ? type : "info", sizeof(s_eq[tail].type) - 1);
78:     s_eq[tail].type[sizeof(s_eq[tail].type) - 1] = '\0';
79:     s_eq[tail].node_id = node_id;
80:     strncpy(s_eq[tail].detail, detail ? detail : "", sizeof(s_eq[tail].detail) - 1);
81:     s_eq[tail].detail[sizeof(s_eq[tail].detail) - 1] = '\0';
82:     s_eq_cnt++;
83: }
84: 
85: void gw_registry_init(void)
86: {
87:     s_mtx = xSemaphoreCreateMutex();
88:     memset(s_nodes, 0, sizeof(s_nodes));
89:     printf("[CSV_HEADER],gw_rx_ms,node_id,role,short_addr,boot_id,seq,temp_c,hops,parent_short,parent_node_id,rssi,lqi,retry,flags\n");
90: }
91: 
92: void gw_registry_set_zb_meta(uint16_t pan_id, uint8_t channel, uint16_t permit_join_s)
93: {
94:     xSemaphoreTake(s_mtx, portMAX_DELAY);
95:     s_zb_meta.pan_id = pan_id;
96:     s_zb_meta.channel = channel;
97:     s_zb_meta.permit_join_s = permit_join_s;
98:     xSemaphoreGive(s_mtx);
99: }
100: 
101: void gw_registry_get_zb_meta(gw_zb_meta_t *out)
102: {
103:     if (!out) {
104:         return;
105:     }
106:     xSemaphoreTake(s_mtx, portMAX_DELAY);
107:     *out = s_zb_meta;
108:     xSemaphoreGive(s_mtx);
109: }
```

**Giải thích từng dòng cực chi tiết:**
- **Cơ chế Hàng đợi vòng ghi đè phần tử cũ nhất khi đầy (`push_event_unlocked`, dòng 69–83)**:
  - **Dòng 71–74**: Nếu hàng đợi đã đầy kịch trần (`s_eq_cnt == 64`, ví dụ đứt mạng Wi-Fi suốt nhiều giờ), ta không làm treo máy và cũng không bỏ rơi sự kiện mới nhất! Thay vào đó, ta dịch đầu hàng `s_eq_head = (s_eq_head + 1U) % 64;` và giảm `s_eq_cnt--` để **nhường ô của sự kiện cũ nhất** cho sự kiện mới nhất (chính sách *Drop-Oldest / Overwrite Ring Buffer*).
  - **Dòng 75**: Tính chỉ số ô trống cuối hàng: `size_t tail = (s_eq_head + s_eq_cnt) % GW_EVENT_QUEUE_CAP;`. Phép chia lấy dư `%` giúp khi `s_eq_head + s_eq_cnt` vượt quá `63` (ví dụ `64`), nó tự động **cuộn tròn về `0`** như mặt đồng hồ!
  - **Dòng 77–81**: Sao chép chuỗi an toàn tuyệt đối: kiểm tra `type ? type : "info"` (tránh truyền nhầm `NULL` vào `strncpy`), chỉ copy tối đa `sizeof(...) - 1` ký tự, rồi **ép cứng ký tự cuối cùng bằng `'\0'`** (dòng 78 & 81). Tại sao ở đây phải ép cứng `= '\0'` mà trong `gw_wifi.c` không cần? Vì ô nhớ `s_eq[tail]` trong hàng đợi vòng được **tái sử dụng nhiều lần** (lần trước có thể đang chứa chuỗi cũ chưa xóa về 0), nên nếu chuỗi mới dài hơn hoặc bằng `sizeof - 1`, `strncpy` không tự điền `'\0'` — dòng 78 & 81 đảm bảo chuỗi luôn kết thúc chuẩn 100%!
- **Hàm `gw_registry_init` (dòng 85–90)**:
  - `s_mtx = xSemaphoreCreateMutex();` tạo ổ khóa Mutex trong FreeRTOS.
  - `memset(s_nodes, 0, sizeof(s_nodes));` dọn sạch toàn bộ 16 khe Node về `0`.
  - `printf("[CSV_HEADER],...\n");` in dòng tiêu đề 15 cột CSV ra cổng USB Serial ngay khi bật nguồn, để script Python thu thập thực nghiệm trên máy tính (`tools/`) có thể tách riêng các dòng bắt đầu bằng `[CSV_HEADER]` và `[CSV_RAW]` thành file Excel/CSV phục vụ vẽ biểu đồ báo cáo!
- **Cặp hàm `gw_registry_set_zb_meta` & `gw_registry_get_zb_meta` (dòng 92–109)**:
  - `portMAX_DELAY` trong `xSemaphoreTake(s_mtx, portMAX_DELAY)` nghĩa là chờ cho tới khi lấy được khóa thì thôi (vì mọi thao tác bên trong khóa chỉ là gán RAM tốn vài micro-giây nên khóa luôn được nhả gần như tức thì).
  - Chú ý **dòng 107 (`*out = s_zb_meta;`)**: Dấu sao `*` đặt trước con trỏ `out` gọi là **toán tử giải tham chiếu (dereference)** — nó truy cập vào chính biến `struct gw_zb_meta_t` của người gọi mà `out` đang trỏ tới, rồi thực hiện phép gán copy trọn gói toàn bộ 4 trường của `s_zb_meta` sang biến của người gọi chỉ bằng 1 dòng lệnh gọn gàng! (Dòng 103 `if (!out) return;` bảo vệ chống lỗi giải tham chiếu con trỏ `NULL`).

---

### 3.4. Cụm dòng 111–267: Hàm trung tâm `gw_registry_ingest_telemetry` — Tiếp nhận gói đo, Lọc trùng LRU, Phát hiện đổi tuyến & Xuất CSV

Ta chia hàm dài 157 dòng quan trọng bậc nhất này thành 4 chặng nối tiếp nhau để dễ theo dõi:

#### Chặng A (Dòng 111–165): Kiểm tra đầu vào, cấp phát khe Node & Kiểm tra trùng lặp LRU `(boot_id, seq)`

```c
111: bool gw_registry_ingest_telemetry(const wsn_telemetry_pkt_t *pkt, uint16_t src_short,
112:                                   int8_t gw_hop_rssi, uint8_t gw_hop_lqi)
113: {
114:     if (!pkt || pkt->node_id == 0) {
115:         return false;
116:     }
117: 
118:     int64_t now_ms = gw_time_now_ms();
119:     int64_t up_ms = esp_timer_get_time() / 1000LL;
120:     bool is_relay = (pkt->flags & WSN_FLAG_IS_RELAY) != 0;
121: 
122:     xSemaphoreTake(s_mtx, portMAX_DELAY);
123: 
124:     /* Locate or allocate node slot */
125:     gw_node_entry_t *nd = NULL;
126:     for (size_t i = 0; i < GW_MAX_NODES; i++) {
127:         if (s_nodes[i].used && s_nodes[i].node_id == pkt->node_id) {
128:             nd = &s_nodes[i];
129:             break;
130:         }
131:     }
132:     bool first_time = false;
133:     if (!nd) {
134:         for (size_t i = 0; i < GW_MAX_NODES; i++) {
135:             if (!s_nodes[i].used) {
136:                 nd = &s_nodes[i];
137:                 memset(nd, 0, sizeof(*nd));
138:                 nd->used = true;
139:                 nd->node_id = pkt->node_id;
140:                 nd->parent_node_id = -1;
141:                 first_time = true;
142:                 break;
143:             }
144:         }
145:     }
146:     if (!nd) {
147:         xSemaphoreGive(s_mtx);
148:         return false;
149:     }
150: 
151:     /* Duplicate check over (boot_id, recent_seqs[]) */
152:     bool is_dup = false;
153:     if (!first_time && nd->last_boot_id == pkt->boot_id) {
154:         for (size_t k = 0; k < GW_DUP_SEQ_HISTORY; k++) {
155:             if (nd->recent_seqs[k] != 0 && nd->recent_seqs[k] == pkt->seq) {
156:                 is_dup = true;
157:                 break;
158:             }
159:         }
160:     } else if (nd->last_boot_id != pkt->boot_id) {
161:         memset(nd->recent_seqs, 0, sizeof(nd->recent_seqs));
162:         nd->recent_seq_idx = 0;
163:         nd->last_boot_id = pkt->boot_id;
164:     }
```

**Giải thích từng dòng Chặng A:**
- **Dòng 114–116**: Từ chối ngay nếu con trỏ `pkt == NULL` hoặc `pkt->node_id == 0` (vì `0` dành riêng cho Gateway, các Node hợp lệ đánh số từ `1` trở lên).
- **Dòng 120 (`bool is_relay = (pkt->flags & WSN_FLAG_IS_RELAY) != 0;`)**: Phép toán **AND bit (`&`)** kiểm tra cờ bit số 5 (`1U << 5 = 0x20`). Nếu bit số 5 trong `pkt->flags` bằng `1`, đây là gói tin từ **Zigbee Router (Relay)**; nếu bằng `0`, đây là gói tin từ **Sleepy End Device (Leaf)**.
- **Dòng 122**: Bắt đầu vùng găng (Critical Section) bằng `xSemaphoreTake(s_mtx, portMAX_DELAY)`.
- **Dòng 125–149 (Dùng con trỏ `gw_node_entry_t *nd` trỏ thẳng vào khe mảng `s_nodes[i]`)**:
  - Đầu tiên quét tìm xem `node_id` này đã từng xuất hiện chưa (dòng 126–131). Nếu có, gán con trỏ `nd = &s_nodes[i];` (trỏ trực tiếp tới phần tử thứ `i` trong mảng `s_nodes`).
  - Nếu chưa có (`!nd`), vòng lặp thứ hai (dòng 134–144) tìm khe trống đầu tiên (`!s_nodes[i].used`), trỏ `nd = &s_nodes[i]`, xóa sạch khe đó `memset(nd, 0, sizeof(*nd))` (chú ý `sizeof(*nd)` là kích thước của cả struct `gw_node_entry_t`, không phải `sizeof(nd)` chỉ là 4 byte kích thước con trỏ!), bật `nd->used = true`, gán `nd->node_id`, khởi tạo `nd->parent_node_id = -1`, và đánh dấu `first_time = true`.
  - Nếu cả 16 khe đều đã kín (`!nd` ở dòng 146), **nhớ phải `xSemaphoreGive(s_mtx)` mở khóa trước khi `return false`**! Quên mở Mutex ở nhánh `return` sớm là lỗi kinh điển nhất làm treo cứng các hệ thống nhúng!
- **Dòng 151–164 (Thuật toán lọc gói tin trùng lặp LRU trên cặp `(boot_id, seq)`)**:
  - **Tại sao lại sinh ra gói trùng?** Giả sử Node `#3` gửi gói `seq = 42` về Gateway. Gateway nhận được và bắn trả `TELEMETRY_ACK`, nhưng đúng lúc gói `TELEMETRY_ACK` bay về thì có nhiễu Wi-Fi làm Node `#3` không nghe thấy ACK! Theo cơ chế phát lại tin cậy BEB (Binary Exponential Backoff), vài giây sau Node `#3` phát lại đúng gói `seq = 42` lần nữa (`retry = 1`).
  - **Dòng 153–159**: Nếu Node vẫn ở cùng phiên khởi động (`nd->last_boot_id == pkt->boot_id`), ta duyệt qua 8 ô `nd->recent_seqs[0..7]`. Nếu thấy `pkt->seq` (`42`) đã nằm trong sổ rồi -> bật cờ `is_dup = true`!
  - **Dòng 160–164**: Còn nếu người dùng vừa bấm nút Reset hoặc thay pin cho Node `#3`, Node `#3` tăng `boot_id` trong Flash NVS của nó từ `5` lên `6` và đếm lại `seq` từ `1`. Gateway thấy `nd->last_boot_id != pkt->boot_id` (`5 != 6`) -> lập tức `memset` xóa sạch 8 số `recent_seqs` cũ và cập nhật `nd->last_boot_id = 6`, nhờ đó chấp nhận gói `(boot=6, seq=1)` hoàn toàn hợp lệ mà không bao giờ nhầm với `(boot=5, seq=1)` cũ!

```mermaid
flowchart LR
    PKT["Gói tin đến:\n(boot_id, seq)"] --> CHK_BOOT{"pkt->boot_id ==\nnd->last_boot_id?"}
    CHK_BOOT -- "Khác (Node vừa khởi động lại)" --> RST["Xóa trắng recent_seqs[0..7]\nCập nhật last_boot_id = pkt->boot_id"]
    RST --> ACCEPT["Ghi seq vào recent_seqs[idx]\nidx = (idx + 1) % 8 -> Chấp nhận gói mới!"]
    CHK_BOOT -- "Bằng (Cùng phiên chạy)" --> SCAN{"Quét recent_seqs[0..7]\ncó chứa pkt->seq?"}
    SCAN -- "Có (Gói phát lại trùng!)" --> DROP["Ghi event 'duplicate_dropped'\nTrả về false (Không đẩy trùng vào s_rq)"]
    SCAN -- "Không" --> ACCEPT
```

#### Chặng B (Dòng 166–217): Chọn RSSI/LQI tối ưu, cập nhật bảng Node & Phát hiện sự kiện mạng

```c
166:     /* Select link RSSI/LQI:
167:      *  - If 1-hop directly to Coordinator (parent_short == 0x0000) and Coordinator neighbor RSSI is valid,
168:      *    prefer Coordinator-measured RSSI/LQI; otherwise use node's measured parent link RSSI/LQI.
169:      */
170:     int8_t eff_rssi = (pkt->parent_rssi != -127 && pkt->parent_rssi != 0) ? pkt->parent_rssi : gw_hop_rssi;
171:     uint8_t eff_lqi = (pkt->parent_lqi > 0) ? pkt->parent_lqi : gw_hop_lqi;
172:     if (pkt->parent_short == 0x0000U && gw_hop_rssi != -127) {
173:         eff_rssi = gw_hop_rssi;
174:         if (gw_hop_lqi > 0) {
175:             eff_lqi = gw_hop_lqi;
176:         }
177:     }
178: 
179:     bool was_offline = (!first_time && !nd->online);
180:     uint16_t prev_parent = nd->parent_short;
181: 
182:     wsn_ieee_to_str(pkt->ieee, nd->ieee_str);
183:     nd->short_addr = src_short;
184:     nd->is_relay = is_relay;
185:     nd->parent_short = pkt->parent_short;
186:     nd->hops = (pkt->hops >= 1) ? pkt->hops : ((pkt->parent_short == 0x0000U) ? 1U : 2U);
187:     nd->rssi = eff_rssi;
188:     nd->lqi = eff_lqi;
189:     nd->online = true;
190:     nd->last_seen_ms = now_ms;
191:     nd->last_seen_up_ms = up_ms;
192:     nd->report_period_s = pkt->report_period_s;
193:     nd->sample_period_s = pkt->sample_period_s;
194:     nd->alert_high_c = pkt->alert_high_c100 / 100.0f;
195:     nd->alert_low_c = pkt->alert_low_c100 / 100.0f;
196: 
197:     refresh_all_parent_ids_unlocked();
198: 
199:     if (first_time) {
200:         char det[96];
201:         snprintf(det, sizeof(det), "role=%s short=0x%04X parent=0x%04X hops=%u",
202:                  is_relay ? "relay" : "leaf", src_short, nd->parent_short, nd->hops);
203:         push_event_unlocked("node_joined", nd->node_id, det);
204:     } else if (was_offline) {
205:         char det[96];
206:         snprintf(det, sizeof(det), "recovered via parent=0x%04X (hops=%u)", nd->parent_short, nd->hops);
207:         push_event_unlocked(is_relay ? "relay_recovered" : "node_online", nd->node_id, det);
208:     }
209: 
210:     if (!first_time && prev_parent != 0xFFFFU && prev_parent != nd->parent_short) {
211:         char det[96];
212:         snprintf(det, sizeof(det), "rerouted parent 0x%04X -> 0x%04X (parent_node=%d, hops=%u)",
213:                  prev_parent, nd->parent_short, (int)nd->parent_node_id, nd->hops);
214:         push_event_unlocked("route_changed", nd->node_id, det);
215:         ESP_LOGW(TAG, "Node %u %s", nd->node_id, det);
216:     }
```

**Giải thích từng dòng Chặng B:**
- **Dòng 170–177 (Chọn nguồn đo RSSI/LQI thông minh cho mạng đa chặng)**:
  - Trên sóng vô tuyến đa chặng: khi **Leaf `#3`** gửi gói tin qua **Relay `#1`** về **Gateway**, cường độ sóng `gw_hop_rssi` mà ăng-ten Gateway đo được thực ra là sóng của **chặng cuối (`Relay #1 -> Gateway`)**, chứ không phải sóng giữa `Leaf #3 -> Relay #1`!
  - Vì vậy:
    - Nếu Node đi nhiều chặng (`parent_short != 0x0000U`), ta ưu tiên lấy `pkt->parent_rssi` và `pkt->parent_lqi` (do chính Leaf `#3` tự đo chất lượng đường truyền tới cha `Relay #1` của nó rồi đóng gói gửi về!).
    - Ngược lại, nếu Node nối trực tiếp 1-hop về Coordinator (`pkt->parent_short == 0x0000U`) và Coordinator đo trực tiếp được `gw_hop_rssi != -127`, ta ưu tiên số đo trực tiếp tại bộ thu của Coordinator!
- **Dòng 179–180**: Lưu lại trạng thái cũ `was_offline` và người cha cũ `prev_parent` trước khi ghi đè thông tin mới, phục vụ phát hiện sự kiện hồi phục và tự chữa lành đường truyền (Self-Healing Mesh).
- **Dòng 182–195**: Cập nhật toàn bộ hồ sơ Node qua con trỏ `nd->...`. Chú ý dòng 194–195: `pkt->alert_high_c100 / 100.0f` chia số nguyên `int16_t` (ví dụ `3550`) cho hằng số thực `float` `100.0f` (hậu tố `f` tránh ép sang `double` 64-bit tốn chu kỳ tính toán) để ra `35.50f °C`.
- **Dòng 197 (`refresh_all_parent_ids_unlocked();`)**: Giải mã lại `parent_node_id` và `hops` cho toàn bộ 16 Node ngay trước khi ghi sự kiện!
- **Dòng 199–208**:
  - Nếu lần đầu tiên Node gửi dữ liệu (`first_time`) -> đẩy sự kiện `"node_joined"`.
  - Nếu trước đó Node bị đánh dấu mất kết nối (`was_offline`) nay sống lại -> đẩy sự kiện `"relay_recovered"` (nếu là Relay) hoặc `"node_online"` (nếu là Leaf).
- **Dòng 210–216 (Phát hiện Zigbee Mesh tự chữa lành / Self-Healing Reroute)**:
  - Khi bạn rút nguồn Relay `#1` trong bài kiểm thử chịu lỗi (Fault-Tolerance Test), Leaf `#3` thấy mất cha cũ (`prev_parent = 0x4A21`), tự động quét tìm cha mới (Relay `#2` hoặc nối thẳng về Gateway `0x0000`). Ngay gói tin đầu tiên đi qua đường mới, điều kiện `prev_parent != nd->parent_short` kích hoạt -> tự động ghi sự kiện **`"route_changed"`** kèm địa chỉ cha cũ -> cha mới, mã `parent_node_id` mới và số `hops` mới!

#### Chặng C (Dòng 218–267): Chặn gói trùng, ghi vào Hàng đợi vòng `s_rq` và in dòng `[CSV_RAW]`

```c
218:     if (is_dup) {
219:         char det[64];
220:         snprintf(det, sizeof(det), "dup boot=%u seq=%lu dropped", pkt->boot_id, (unsigned long)pkt->seq);
221:         push_event_unlocked("duplicate_dropped", nd->node_id, det);
222:         xSemaphoreGive(s_mtx);
223:         ESP_LOGI(TAG, "Dropped duplicate from node %u (boot=%u seq=%lu)",
224:                  pkt->node_id, pkt->boot_id, (unsigned long)pkt->seq);
225:         return false;
226:     }
227: 
228:     /* Record seq into LRU ring */
229:     nd->recent_seqs[nd->recent_seq_idx] = pkt->seq;
230:     nd->recent_seq_idx = (uint8_t)((nd->recent_seq_idx + 1U) % GW_DUP_SEQ_HISTORY);
231: 
232:     /* Enqueue reading for HTTP sync */
233:     if (s_rq_cnt == GW_READING_QUEUE_CAP) {
234:         s_rq_head = (s_rq_head + 1U) % GW_READING_QUEUE_CAP;
235:         s_rq_cnt--;
236:     }
237:     size_t rtail = (s_rq_head + s_rq_cnt) % GW_READING_QUEUE_CAP;
238:     gw_reading_record_t *rec = &s_rq[rtail];
239:     rec->node_id = nd->node_id;
240:     memcpy(rec->ieee_str, nd->ieee_str, sizeof(rec->ieee_str));
241:     rec->short_addr = src_short;
242:     rec->is_relay = is_relay;
243:     rec->boot_id = pkt->boot_id;
244:     rec->seq = pkt->seq;
245:     rec->node_uptime_ms = pkt->uptime_ms;
246:     rec->temp_c = pkt->temp_c100 / 100.0f;
247:     rec->flags = pkt->flags;
248:     rec->retry = pkt->retry;
249:     rec->period_s = pkt->report_period_s;
250:     rec->hops = nd->hops;
251:     rec->parent_short = nd->parent_short;
252:     rec->rssi = nd->rssi;
253:     rec->lqi = nd->lqi;
254:     rec->gw_rx_ms = now_ms;
255:     s_rq_cnt++;
256: 
257:     int16_t p_nid = nd->parent_node_id;
258:     xSemaphoreGive(s_mtx);
259: 
260:     /* Structured USB Serial CSV output for lab Test Plans T1..T8 */
261:     printf("[CSV_RAW],%lld,%u,%s,0x%04X,%u,%lu,%.2f,%u,0x%04X,%d,%d,%u,%u,0x%02X\n",
262:            (long long)now_ms, rec->node_id, is_relay ? "relay" : "leaf",
263:            rec->short_addr, rec->boot_id, (unsigned long)rec->seq,
264:            rec->temp_c, rec->hops, rec->parent_short, (int)p_nid,
265:            (int)rec->rssi, rec->lqi, rec->retry, rec->flags);
266:     return true;
267: }
```

**Giải thích từng dòng Chặng C:**
- **Dòng 218–226**: Tại sao kiểm tra `if (is_dup)` lại đặt **sau** khi cập nhật `last_seen_ms` (dòng 190)? Rất tinh tế: dù là gói phát lại trùng `seq`, nó vẫn chứng minh Node **đang sống khỏe mạnh** tại thời điểm này (nên `last_seen_ms` và `online = true` vẫn được làm mới!), chỉ có bản ghi nhiệt độ là không được phép chèn trùng lần thứ 2 vào `s_rq` và không in trùng ra `[CSV_RAW]`. Đồng thời ghi lại sự kiện `"duplicate_dropped"`, nhả khóa `xSemaphoreGive(s_mtx)` rồi `return false`.
- **Dòng 229–230**: Nếu là gói mới hoàn toàn, ghi `pkt->seq` vào vòng tròn 8 ô `nd->recent_seqs[nd->recent_seq_idx]` và xoay kim chỉ số `(recent_seq_idx + 1) % 8` (tự động đè lên mã `seq` cũ nhất cách đây 8 chu kỳ — nguyên lý **FIFO/LRU Ring**).
- **Dòng 233–255**: Chèn mẫu đo mới vào đuôi hàng đợi vòng `s_rq[128]` qua con trỏ `gw_reading_record_t *rec = &s_rq[rtail];`. Chú ý dòng 246: `pkt->temp_c100 / 100.0f` chuyển nhiệt độ nguyên (ví dụ `2785`) thành số thực `27.85 °C`.
- **Dòng 257–266**:
  - Sao chép `int16_t p_nid = nd->parent_node_id;` ra biến cục bộ rồi **nhả khóa `xSemaphoreGive(s_mtx)` ngay ở dòng 258 TRƯỚC KHI gọi `printf`**! Tại sao? Vì lệnh `printf` truyền hơn 100 ký tự qua bộ đệm USB Serial/UART có thể tốn vài mili-giây; nhả Mutex trước khi `printf` đảm bảo các task khác như `gw_uplink` không bị đứng chờ I/O!
  - Dòng 261–265 in dòng `[CSV_RAW]` khớp chính xác từng cột một với dòng `[CSV_HEADER]` đã in ở dòng 89 (`%lld` đi với `(long long)now_ms`, `0x%04X` in địa chỉ hex 4 chữ số có số 0 đứng đầu như `0x3A1F`, `%.2f` in nhiệt độ 2 chữ số thập phân như `27.85`).

---

### 3.5. Cụm dòng 269–336: Các hàm Tra cứu địa chỉ & Đẩy dữ liệu vào Hàng đợi `events`, `pings`, `cmd_acks`

```c
269: bool gw_registry_find_short_by_node_id(uint8_t node_id, uint16_t *out_short, bool *out_is_relay)
270: {
271:     bool found = false;
272:     xSemaphoreTake(s_mtx, portMAX_DELAY);
273:     for (size_t i = 0; i < GW_MAX_NODES; i++) {
274:         if (s_nodes[i].used && s_nodes[i].node_id == node_id) {
275:             if (out_short) {
276:                 *out_short = s_nodes[i].short_addr;
277:             }
278:             if (out_is_relay) {
279:                 *out_is_relay = s_nodes[i].is_relay;
280:             }
281:             found = true;
282:             break;
283:         }
284:     }
285:     xSemaphoreGive(s_mtx);
286:     return found;
287: }
288: 
289: int16_t gw_registry_find_node_id_by_short(uint16_t short_addr)
290: {
291:     int16_t id = -1;
292:     xSemaphoreTake(s_mtx, portMAX_DELAY);
293:     id = resolve_parent_node_id_unlocked(short_addr);
294:     xSemaphoreGive(s_mtx);
295:     return id;
296: }
297: 
298: void gw_registry_push_event(const char *type, int16_t node_id, const char *detail)
299: {
300:     xSemaphoreTake(s_mtx, portMAX_DELAY);
301:     push_event_unlocked(type, node_id, detail);
302:     xSemaphoreGive(s_mtx);
303: }
304: 
305: void gw_registry_push_ping(const gw_ping_record_t *ping)
306: {
307:     if (!ping) {
308:         return;
309:     }
310:     xSemaphoreTake(s_mtx, portMAX_DELAY);
311:     if (s_pq_cnt == GW_PING_QUEUE_CAP) {
312:         s_pq_head = (s_pq_head + 1U) % GW_PING_QUEUE_CAP;
313:         s_pq_cnt--;
314:     }
315:     size_t tail = (s_pq_head + s_pq_cnt) % GW_PING_QUEUE_CAP;
316:     s_pq[tail] = *ping;
317:     s_pq_cnt++;
318:     xSemaphoreGive(s_mtx);
319: }
320: 
321: void gw_registry_push_cmd_ack(uint32_t cmd_id, const char *status, const char *detail)
322: {
323:     xSemaphoreTake(s_mtx, portMAX_DELAY);
324:     if (s_aq_cnt == GW_CMD_ACK_QUEUE_CAP) {
325:         s_aq_head = (s_aq_head + 1U) % GW_CMD_ACK_QUEUE_CAP;
326:         s_aq_cnt--;
327:     }
328:     size_t tail = (s_aq_head + s_aq_cnt) % GW_CMD_ACK_QUEUE_CAP;
329:     s_aq[tail].cmd_id = cmd_id;
330:     strncpy(s_aq[tail].status, status ? status : "ok", sizeof(s_aq[tail].status) - 1);
331:     s_aq[tail].status[sizeof(s_aq[tail].status) - 1] = '\0';
332:     strncpy(s_aq[tail].detail, detail ? detail : "", sizeof(s_aq[tail].detail) - 1);
333:     s_aq[tail].detail[sizeof(s_aq[tail].detail) - 1] = '\0';
334:     s_aq_cnt++;
335:     xSemaphoreGive(s_mtx);
336: }
```

**Giải thích từng điểm nhấn kỹ thuật:**
- **Dòng 269–287 (`gw_registry_find_short_by_node_id`)**:
  - Khi Server ra lệnh cho `"node_id": 3`, Gateway cần biết hiện tại Node `#3` đang mang địa chỉ Zigbee 16-bit `short_addr` bao nhiêu để gửi gói ZCL tới đúng đích.
  - Hãy nhìn cách kiểm tra con trỏ tùy chọn ở dòng 275 & 278: `if (out_short) { *out_short = ...; }` và `if (out_is_relay) { *out_is_relay = ...; }`. Nhờ có 2 lệnh `if` kiểm tra khác `NULL` này, nếu người gọi chỉ cần lấy `short_addr` mà không quan tâm `is_relay` (như ở `gw_cmd.c` dòng 67: `gw_registry_find_short_by_node_id(node_id, &dst_short, NULL)`), người gọi có quyền truyền `NULL` vào đối số thứ 3 một cách hoàn toàn hợp pháp và an toàn!
- **Dòng 289–296 (`gw_registry_find_node_id_by_short`)**: Bọc khóa Mutex bên ngoài hàm `resolve_parent_node_id_unlocked(short_addr)` để tra cứu chiều ngược lại (từ `short_addr` tìm ra `node_id` khi có thông báo thiết bị rời mạng `LEAVE_INDICATION`).
- **Dòng 298–303 (`gw_registry_push_event`)**: Phiên bản công khai có khóa Mutex bọc quanh `push_event_unlocked`. Đây là mẫu thiết kế **Public Wrapper + Unlocked Helper** tiêu chuẩn để tránh lỗi tự khóa chết Mutex!
- **Dòng 305–319 (`gw_registry_push_ping`)** & **Dòng 321–336 (`gw_registry_push_cmd_ack`)**: Áp dụng cùng thuật toán hàng đợi vòng cuộn tròn `% CAP` cho mảng `s_pq[64]` (dòng 316 dùng phép gán copy struct `s_pq[tail] = *ping;`) và mảng `s_aq[32]`.

---

### 3.6. Cụm dòng 338–374: Bộ canh gác phát hiện mất kết nối (`gw_registry_tick_liveness`) & Chụp ảnh bảng Node (`snapshot_nodes`)

```c
338: void gw_registry_tick_liveness(void)
339: {
340:     int64_t up_ms = esp_timer_get_time() / 1000LL;
341:     xSemaphoreTake(s_mtx, portMAX_DELAY);
342:     for (size_t i = 0; i < GW_MAX_NODES; i++) {
343:         gw_node_entry_t *nd = &s_nodes[i];
344:         if (!nd->used || !nd->online) {
345:             continue;
346:         }
347:         uint32_t per_s = (nd->report_period_s >= 5) ? nd->report_period_s : 30U;
348:         int64_t timeout_ms = (int64_t)(3U * per_s + 15U) * 1000LL;
349:         int64_t silent_ms = up_ms - nd->last_seen_up_ms;
350:         if (silent_ms > timeout_ms) {
351:             nd->online = false;
352:             char det[96];
353:             snprintf(det, sizeof(det), "no packet for %lld s (timeout %lld s)",
354:                      (long long)(silent_ms / 1000LL), (long long)(timeout_ms / 1000LL));
355:             push_event_unlocked(nd->is_relay ? "relay_lost" : "node_offline", nd->node_id, det);
356:             ESP_LOGW(TAG, "Liveness alert: node %u (%s) OFFLINE (%s)",
357:                      nd->node_id, nd->is_relay ? "RELAY" : "LEAF", det);
358:         }
359:     }
360:     xSemaphoreGive(s_mtx);
361: }
362: 
363: size_t gw_registry_snapshot_nodes(gw_node_entry_t *out, size_t max_items)
364: {
365:     size_t n = 0;
366:     xSemaphoreTake(s_mtx, portMAX_DELAY);
367:     for (size_t i = 0; i < GW_MAX_NODES && n < max_items; i++) {
368:         if (s_nodes[i].used) {
369:             out[n++] = s_nodes[i];
370:         }
371:     }
372:     xSemaphoreGive(s_mtx);
373:     return n;
374: }
```

**Giải thích từng dòng:**
- **Công thức ngưỡng mất kết nối thích nghi (`gw_registry_tick_liveness`, dòng 338–361)**:
  - Hàm này được `uplink_worker_task` gọi đều đặn mỗi 5 giây.
  - **Dòng 344–346**: Bỏ qua các khe trống (`!nd->used`) hoặc các Node đã bị đánh dấu `offline` rồi (`!nd->online`, để không bắn lặp lại hàng trăm cảnh báo `offline` cho cùng 1 lần tắt nguồn!).
  - **Dòng 347–349**: Vì người dùng có thể đổi chu kỳ gửi `report_period_s` của từng Node từ xa (ví dụ Node 1 gửi mỗi `10 giây`, nhưng Node 4 gửi mỗi `120 giây` để tiết kiệm pin), ngưỡng timeout không được phép fix cứng một con số, mà tự động co giãn theo chu kỳ riêng của từng Node:
    $$T_{\text{timeout}} = 3 \times T_{\text{report}} + 15\text{ (giây)}$$
    (Ví dụ Node báo mỗi 10s -> quá `3*10 + 15 = 45s` không thấy tăm hơi mới kết luận rớt mạng, cho phép bỏ lỡ tối đa 3 chu kỳ liên tiếp + 15 giây dự phòng phát lại BEB!).
  - **Dòng 350–358**: Khi thời gian im lặng `silent_ms = up_ms - nd->last_seen_up_ms` vượt quá `timeout_ms`: hạ cờ `nd->online = false`, và đẩy ngay sự kiện **`"relay_lost"`** (nếu Node tắt điện là Router trung gian!) hoặc **`"node_offline"`** (nếu là Leaf) lên Web Dashboard để cảnh báo đỏ tức thời!
- **Hàm `gw_registry_snapshot_nodes` (dòng 363–374)**: Lọc lấy tất cả các phần tử `s_nodes[i].used == true` sao chép liên tiếp vào mảng `out[0 .. n-1]` (hậu tố `n++` gán vào `out[n]` trước rồi mới tăng `n` lên 1) và trả về tổng số Node thực có `n`.

---

### 3.7. Cụm dòng 376–413: Tuyệt kỹ Macro tiền xử lý `DEFINE_PEEK_POP` với toán tử ghép tên `##` & Kiểm tra dữ liệu gấp

```c
376: #define DEFINE_PEEK_POP(NAME, TYPE, ARR, CAP, HEAD, CNT)                \
377:     size_t gw_registry_peek_##NAME(TYPE *out, size_t max_items)         \
378:     {                                                                   \
379:         size_t n = 0;                                                   \
380:         xSemaphoreTake(s_mtx, portMAX_DELAY);                           \
381:         while (n < CNT && n < max_items) {                              \
382:             out[n] = ARR[(HEAD + n) % CAP];                             \
383:             n++;                                                        \
384:         }                                                               \
385:         xSemaphoreGive(s_mtx);                                          \
386:         return n;                                                       \
387:     }                                                                   \
388:     void gw_registry_pop_##NAME(size_t count)                           \
389:     {                                                                   \
390:         xSemaphoreTake(s_mtx, portMAX_DELAY);                           \
391:         if (count >= CNT) {                                             \
392:             HEAD = 0;                                                   \
393:             CNT = 0;                                                    \
394:         } else {                                                        \
395:             HEAD = (HEAD + count) % CAP;                                \
396:             CNT -= count;                                               \
397:         }                                                               \
398:         xSemaphoreGive(s_mtx);                                          \
399:     }
400: 
401: DEFINE_PEEK_POP(readings, gw_reading_record_t, s_rq, GW_READING_QUEUE_CAP, s_rq_head, s_rq_cnt)
402: DEFINE_PEEK_POP(events,   gw_event_record_t,   s_eq, GW_EVENT_QUEUE_CAP,   s_eq_head, s_eq_cnt)
403: DEFINE_PEEK_POP(pings,    gw_ping_record_t,    s_pq, GW_PING_QUEUE_CAP,    s_pq_head, s_pq_cnt)
404: DEFINE_PEEK_POP(cmd_acks, gw_cmd_ack_record_t, s_aq, GW_CMD_ACK_QUEUE_CAP, s_aq_head, s_aq_cnt)
405: 
406: bool gw_registry_has_urgent_data(void)
407: {
408:     bool has;
409:     xSemaphoreTake(s_mtx, portMAX_DELAY);
410:     has = (s_rq_cnt > 0) || (s_eq_cnt > 0) || (s_pq_cnt > 0) || (s_aq_cnt > 0);
411:     xSemaphoreGive(s_mtx);
412:     return has;
413: }
```

> [!TIP]
> **Giải mã hoàn toàn Macro sinh hàm `DEFINE_PEEK_POP` và toán tử `##` (Token-Pasting Operator) cho người mới học C:**
>
> **1. Vấn đề nếu không dùng Macro:**
> Chúng ta có **4 hàng đợi vòng** (`readings`, `events`, `pings`, `cmd_acks`), mỗi hàng đợi có kiểu phần tử khác nhau (`gw_reading_record_t`, `gw_event_record_t`...) nhưng thuật toán **Xem trước (`peek`)** và **Xóa khỏi đầu hàng (`pop`)** giống hệt nhau 100%! Nếu copy-paste thủ công ra **8 hàm**, file code sẽ phình thêm gần 100 dòng lặp đi lặp lại, và nếu muốn sửa 1 dòng logic thì phải sửa ở cả 8 chỗ (rất dễ quên hoặc gõ nhầm `s_rq_cnt` thành `s_eq_cnt`!).
>
> **2. Dấu gạch chéo ngược `\` ở cuối các dòng 376–398 là gì?**
> Trong C, một lệnh `#define` mặc định chỉ kéo dài trên 1 dòng. Dấu `\` ở cuối dòng là ký hiệu **nối dòng (line continuation)** báo cho bộ tiền xử lý (C Preprocessor) gộp toàn bộ 24 dòng từ 376 đến 399 thành một khuôn mẫu duy nhất trước khi trình biên dịch C vào cuộc.
>
> **3. Toán tử hai dấu thăng `##` hoạt động ra sao?**
> `##` là toán tử **dán/ghép tên định danh (Token Pasting)**. Khi bộ tiền xử lý gặp dòng 401:
> ```c
> DEFINE_PEEK_POP(readings, gw_reading_record_t, s_rq, GW_READING_QUEUE_CAP, s_rq_head, s_rq_cnt)
> ```
> Nó thay `NAME` bằng `readings`, và dán liền `gw_registry_peek_` với `readings` qua `##` để sinh ra **2 hàm C thật sự**:
> - `size_t gw_registry_peek_readings(gw_reading_record_t *out, size_t max_items)`
> - `void gw_registry_pop_readings(size_t count)`
> Chỉ với **4 dòng 401–404**, bộ tiền xử lý tự động sinh ra **8 hàm hoàn chỉnh, kiểm tra kiểu dữ liệu chặt chẽ (type-safe) 100%** khớp chính xác với 8 nguyên mẫu hàm ở `gw_registry.h` (dòng 128–138)!

**Giải thích cơ chế 2 pha `peek` (Xem thử) và `pop` (Xóa thật) chống mất dữ liệu khi rớt mạng:**

```mermaid
flowchart LR
    subgraph RING ["Mảng Vòng ARR[CAP] — Ví dụ CAP=8, HEAD=6, CNT=4"]
        direction LR
        C0["[0]: Mẫu #3\n(6+2)%8 = 0"]
        C1["[1]: Mẫu #4\n(6+3)%8 = 1"]
        C2["[2..5]: Trống"]
        C6["[6]: Mẫu #1\n<-- HEAD = 6"]
        C7["[7]: Mẫu #2\n(6+1)%8 = 7"]
    end

    PEEK["Bước 1: gw_registry_peek_readings(out, 2)\nCopy Mẫu #1, #2 ra mảng out\nNHƯNG GIỮ NGUYÊN HEAD=6, CNT=4!"]
    HTTP{"Bước 2: Gửi HTTP POST\nlên FastAPI Server"}
    FAIL["Mất Wi-Fi / Lỗi 500:\nKHÔNG gọi pop()!\nMẫu #1, #2 vẫn còn nguyên trong RAM\nđể lần sau gửi lại!"]
    OK["HTTP 200 OK:\nBước 3: gw_registry_pop_readings(2)\nHEAD = (6 + 2) % 8 = 0\nCNT = 4 - 2 = 2 (Chỉ xóa phần đã gửi xong!)"]

    RING --> PEEK --> HTTP
    HTTP -- "Thất bại" --> FAIL
    HTTP -- "Thành công" --> OK
```

- **Bên trong `gw_registry_peek_##NAME` (dòng 377–387)**:
  - Khóa Mutex, sao chép tối đa `max_items` phần tử từ đầu hàng `ARR[(HEAD + n) % CAP]` sang mảng `out[n]`, **hoàn toàn không sửa `HEAD` hay `CNT`**, rồi trả về số phần tử đã đọc `n`.
- **Bên trong `gw_registry_pop_##NAME` (dòng 388–399)**:
  - Chỉ được `gw_uplink` gọi **sau khi Server đã xác nhận HTTP 200 OK**!
  - Tại sao ở dòng 394–397 lại viết `HEAD = (HEAD + count) % CAP; CNT -= count;` thay vì xóa trắng cả mảng? Hãy nghĩ xem: trong 300 mili-giây mà `gw_uplink` đang bận gửi gói HTTP chứa `count = 10` mẫu cũ lên Server, nhỡ đâu có Node cảm biến vừa bắn thêm 2 mẫu mới vào đuôi hàng đợi làm `CNT` tăng từ `10` lên `12` thì sao? Nhờ chỉ dịch `HEAD` tiến lên đúng `count` (`10`) bước và trừ `CNT -= 10` (còn lại `2`), **2 mẫu mới vừa đến trong lúc đang gửi HTTP được bảo toàn nguyên vẹn 100%, không bao giờ bị xóa nhầm!**
- **Dòng 406–413 (`gw_registry_has_urgent_data`)**:
  - Kiểm tra dưới sự bảo vệ của `s_mtx` xem có bất kỳ hàng đợi nào trong 4 hàng đợi đang có dữ liệu mới chờ gửi (`cnt > 0`) hay không. Nhờ hàm này, bình thường khi không có gì mới thì Gateway đợi đủ chu kỳ `5000 ms` mới gửi Heartbeat đồng bộ, nhưng ngay khi có gói nhiệt độ mới, sự kiện mạng, kết quả Ping hay ACK lệnh vừa xuất hiện, `gw_uplink` sẽ phát hiện `has_urgent_data() == true` và **đẩy ngay lên Web Dashboard chỉ sau 400 ms** (hiển thị gần như thời gian thực)!

---

## Tổng Kết Kiến Thức Lập Trình C Rút Ra Từ Bài 02

| Kỹ thuật C / Hệ thống nhúng | Vị trí trong `gw_registry` | Bài học thiết kế đắt giá |
| :--- | :--- | :--- |
| **Mutex + Hậu tố `_unlocked`** | `s_mtx`, `push_event_unlocked`, `refresh_all_parent_ids_unlocked` | Đảm bảo an toàn đa luồng (Thread-safety) giữa 4 Task mà không bao giờ bị lỗi tự khóa chết (**Self-Deadlock**). |
| **Tách giờ UTC và giờ đơn điệu** | `last_seen_ms` vs `last_seen_up_ms` | Giờ UTC để hiển thị cho người dùng; giờ đơn điệu `esp_timer` để đo timeout không bao giờ sợ đồng hồ hệ thống nhảy giờ. |
| **Con trỏ Out-Parameter kiểm tra `NULL`** | `if (out_short) *out_short = ...` | Trả về nhiều giá trị từ 1 hàm C và cho phép người gọi truyền `NULL` cho những đầu ra không cần lấy. |
| **Hàng đợi vòng + 2 pha Peek/Pop** | `ARR[(HEAD + n) % CAP]`, `peek` rồi `pop` | Đệm dữ liệu tuần hoàn trong vùng nhớ tĩnh `.bss`, rớt mạng Wi-Fi không mất dữ liệu và không mất mẫu mới đến trong lúc đang gửi HTTP. |
| **Macro tiền xử lý `##`** | `#define DEFINE_PEEK_POP(...)` | Sinh tự động 8 hàm chuẩn kiểu dữ liệu từ 1 khuôn mẫu duy nhất, triệt tiêu lỗi copy-paste. |

Ở **Bài 03** tiếp theo, chúng ta sẽ khám phá tầng vô tuyến cốt lõi nhất của đồ án: **`gw_zb` (Zigbee 3.0 Coordinator)** — cách bắt gói tin từ tầng thấp `APS` để lấy `LQI`, cách bắn trả `TELEMETRY_ACK` tức thì giúp Node đi ngủ tiết kiệm pin, tuyệt chiêu mở `Permit-Join` độc quyền trên 1 Relay để ép mạng đi đa chặng `>= 2-hop`, và worker đo độ trễ RTT chính xác tới từng micro-giây!
