# Chương 1.3 – Cẩm nang Nền tảng Lập trình cho Người Mới Bắt đầu (Áp dụng Trực tiếp trong Dự án)

Trước khi đọc giải thích từng dòng code ở các chương 02 → 06, cậu hãy đọc qua cuốn cẩm nang ngắn này. Mọi khái niệm từng khiến người mới học C, Python, JavaScript cảm thấy "khó hiểu" (như **con trỏ `*` và `&`**, **mũi tên `->`**, **con trỏ hàm Callback**, **`static` / `volatile`**, **phép dịch bit `1ULL << pin`**, **`yield`**, **`async/await`**) đều được giải thích bằng hình ảnh trực quan ngay trên code của dự án này.

---

## 1. Quy ước Đặt tên Biến & Hàm trong Dự án (Nhìn Tên Đoán Ngay Bản Chất!)

Trong code chuyên nghiệp, tên biến không đặt ngẫu nhiên (`a`, `b`, `x1`) mà mang theo **ý nghĩa + đơn vị đo + phạm vi sống**:

| Mẫu tên trong dự án | Ví dụ thực tế | Ý nghĩa giúp cậu nhận biết ngay |
|---|---|---|
| `UPPER_SNAKE_CASE` | `WSN_PROTO_MAGIC`, `BOARD_PIN_LED_RED`, `TX_RING_CAP` | **Hằng số cố định** (`#define` hoặc `enum` hoặc hằng cấu hình Python/JS) — không bao giờ thay đổi khi chạy. |
| Tiền tố **`s_`** (trong file `.c`) | `s_lock`, `s_ring`, `s_joined`, `s_bus`, `s_nodes` | **`static` (nội bộ file)**: biến toàn cục nhưng bị khóa kín bên trong đúng 1 file `.c` đó, các file khác không thể đụng vào. |
| Tiền tố **`g_`** (trong file `.c`) | `g_wsn_pending_cfg_cmd_id` | **`global` (toàn cục)**: biến chia sẻ có thể khai báo `extern` để truy cập giữa các khối. |
| Hậu tố **`_t`** (trong C) | `wsn_telemetry_pkt_t`, `node_link_info_t`, `uint16_t` | **`type` (kiểu dữ liệu)**: đây là **tên khuôn kiểu dữ liệu** (tạo bởi `typedef`), chưa phải là biến! |
| Hậu tố đơn vị **`_s`, `_ms`, `_us`** | `report_period_s`, `ack_timeout_ms`, `t_tx_us` | Đơn vị thời gian: **giây (`s`)**, **mili-giây (`ms` = $10^{-3}$ s)**, **micro-giây (`us` = $10^{-6}$ s)**. Tránh lỗi cộng nhầm giây với mili-giây! |
| Hậu tố **`_c` vs `_c100`** | `temp_c = 25.44` vs `temp_c100 = 2544` | `_c` là độ C số thực (`float`); `_c100` là **độ C nhân 100 thành số nguyên** (`0.01°C`) để truyền qua sóng Zigbee chỉ tốn đúng **2 byte** thay vì 4 byte float! |
| Tiền tố **`out_` / `inout_`** | `uint32_t *out_delay_ms`, `node_runtime_cfg_t *inout_cfg` | Con trỏ dùng để hàm **ghi kết quả đầu ra** trả ngược về cho nơi gọi. |
| Hậu tố **`_cb`** | `board_btn_cb_t`, `led_timer_cb`, `http_event_cb` | **`Callback` (hàm gọi lại / con trỏ hàm)**. |

---

## 2. Bảng Kiểu Dữ liệu Số trong Lập trình Nhúng C (`<stdint.h>`)

Trong C truyền thống, kiểu `int` lúc thì 16-bit, lúc thì 32-bit tùy chip. Khi gửi gói tin qua sóng Zigbee từ chip này sang chip khác, lệch 1 byte là hỏng toàn bộ gói tin! Vì vậy dự án dùng bộ kiểu cố định số bit của chuẩn `<stdint.h>`:

| Kiểu dữ liệu | Số bit | Số byte | Dải giá trị lưu được | Tại sao chọn kiểu này trong dự án? |
|---|---|---|---|---|
| `bool` | 8 bit | 1 B | `false` (`0`) hoặc `true` (`1`) | Lưu trạng thái đúng/sai (`online`, `is_relay`, `s_joined`). |
| `uint8_t` | 8 bit | 1 B | `0` đến `255` (`u` = unsigned không dấu) | Lưu `node_id` (1..5), `channel` (11..26), `lqi` (0..255), `flags` (8 cờ bit), `crc8`. |
| `int8_t` | 8 bit | 1 B | `-128` đến `+127` (có dấu âm) | Lưu cường độ sóng **`rssi`** vì RSSI luôn là số âm (ví dụ `-61 dBm`, `-127` = chưa rõ)! |
| `uint16_t` | 16 bit | 2 B | `0` đến `65.535` (`0x0000..0xFFFF`) | Lưu địa chỉ ngắn Zigbee `short_addr` (`0x1234`), `pan_id`, `boot_id`, chu kỳ `report_period_s` (5..3600s). |
| `int16_t` | 16 bit | 2 B | `-32.768` đến `+32.767` | Lưu nhiệt độ **`temp_c100`** (`-4000` = `-40.00°C` đến `+12500` = `+125.00°C`). Có dấu để đo được nhiệt độ âm! |
| `uint32_t` | 32 bit | 4 B | `0` đến `4.294.967.295` (~4.29 tỷ) | Lưu số thứ tự gói tin **`seq`**, `uptime_ms` (đếm được 49.7 ngày liên tục), `cmd_id`. |
| `int64_t` | 64 bit | 8 B | $\pm 9.22 \times 10^{18}$ | Lưu đồng hồ micro-giây `esp_timer_get_time()` và mốc thời gian thực **`gw_rx_ms` (`1765950000000` ms)** — nếu dùng 32-bit sẽ bị tràn số ngay! |
| `size_t` | 32 bit (trên RISC-V) | 4 B | Số nguyên không âm dùng cho kích thước bộ nhớ & chỉ số vòng lặp `for (size_t i = 0; ...)` | Chuẩn C cho `sizeof(...)`, độ dài mảng, số phần tử hàng đợi. |
| `esp_err_t` | 32 bit | 4 B | `ESP_OK` (`0` = thành công), khác `0` là mã lỗi (`ESP_FAIL`, `ESP_ERR_TIMEOUT`...) | Mọi hàm phần cứng trong ESP-IDF đều trả về `esp_err_t` để kiểm tra lỗi. |

---

## 3. Ba Từ khóa "Thần chú" trong C Nhúng: `static`, `const`, `volatile`

### 3.1. `static` — Có 2 nghĩa tùy chỗ đặt!
1. **Đặt ngoài hàm (ở đầu file `.c`)**:
   ```c
   static i2c_master_bus_handle_t s_bus = NULL;
   static esp_err_t read_reg16(uint8_t reg, uint16_t *out) { ... }
   ```
   $\Rightarrow$ **"Riêng tư (Private) trong file này"**: Biến `s_bus` sống suốt thời gian chạy chương trình nhưng bị giấu kín trong `mcp9808.c`. File khác dù cố tình gọi cũng không thấy, tránh đụng độ tên biến giữa hàng chục module.
2. **Đặt bên trong hàm** (xem `gw_uplink.c` hàm `perform_sync_once`):
   ```c
   static gw_reading_record_t readings[MAX_BATCH_READINGS];
   ```
   $\Rightarrow$ **"Đặt ở vùng nhớ tĩnh RAM chung thay vì trên Stack"**: Mỗi Task FreeRTOS chỉ được cấp một ngăn xếp (Stack) nhỏ 4 KB – 6 KB. Nếu khai báo mảng lớn không có `static`, mảng sẽ đè lên Stack dễ gây sập chip (`Stack Overflow`). Thêm `static` đưa mảng ra vùng nhớ tĩnh an toàn!

### 3.2. `const` — Cam kết "Chỉ đọc, không sửa"
```c
esp_err_t node_zb_send_telemetry(const wsn_telemetry_pkt_t *pkt);
```
$\Rightarrow$ Hàm nhận địa chỉ của gói tin `pkt` để đọc dữ liệu gửi đi, và chữ `const` là lời hứa được trình biên dịch kiểm tra: **"Hàm này tuyệt đối không được vô tình sửa hỏng nội dung bên trong `*pkt` của người gọi!"**.

### 3.3. `volatile` — Cảnh báo "Biến này có thể đổi bất ngờ từ luồng khác!"
```c
static volatile bool s_joined = false;
static volatile uint32_t s_last_acked_seq = 0;
```
$\Rightarrow$ Bình thường trình biên dịch GCC rất thông minh (`-O3`): nếu thấy vòng lặp `while (!s_joined)` mà trong vòng lặp không ai sửa `s_joined`, nó có thể nạp `s_joined` vào thanh ghi CPU đúng 1 lần rồi lặp vô tận! Nhưng trong thực tế, **Task Zigbee chạy song song** sẽ bật `s_joined = true` khi ghép mạng xong. Từ khóa `volatile` bắt buộc CPU **mỗi lần đọc đều phải xuống tận ô nhớ RAM đọc giá trị mới nhất**!

---

## 4. Giải mã Toàn diện về CON TRỎ (`*`, `&`), CON TRỎ CẤU TRÚC (`->` vs `.`) & `void *`

Hãy tưởng tượng bộ nhớ RAM của vi điều khiển như một dãy nhà có đánh số địa chỉ (`0x40801000`, `0x40801001`...):

```mermaid
flowchart LR
    subgraph CALLER["Trong hàm gọi (ví dụ node_app.c)"]
        SMP["Biến struct: smp\nĐịa chỉ nhà: 0x40802000\n┌──────────────────┐\n│ temp_c100 = 0    │\n│ temp_c    = 0.0  │\n└──────────────────┘"]
    end

    subgraph CALLEE["Trong hàm được gọi: mcp9808_read(mcp9808_sample_t *out)"]
        PTR["Biến con trỏ: out\nGiá trị lưu trong out = 0x40802000\n(chỉ tốn 4 bytes lưu số nhà!)"]
    end

    PTR -->|"Dấu mũi tên: out->temp_c100 = 2644\nĐi theo địa chỉ 0x40802000 sang sửa trực tiếp smp!"| SMP
```

### 4.1. Bốn quy tắc vàng để không bao giờ nhầm dấu `&`, `*`, `.`, `->`
1. **Dấu `&ten_bien` (Toán tử lấy địa chỉ – "Số nhà của biến này là bao nhiêu?")**:
   - Khi gọi `mcp9808_read(&smp)`: ta **không** copy cả hộp `smp` đưa cho hàm (vì trong C truyền giá trị chỉ sửa trên bản photo, hàm kết thúc là mất!). Ta truyền **`&smp` (địa chỉ nhà của `smp`)** để hàm `mcp9808_read` đến tận nơi ghi nhiệt độ vào!
2. **Dấu `*` trong khai báo `mcp9808_sample_t *out` vs trong câu lệnh `*out_delay_ms = 500`**:
   - Khi khai báo `uint32_t *out_delay_ms`: dấu `*` báo rằng `out_delay_ms` là **biến con trỏ** (chứa địa chỉ của một ô `uint32_t`).
   - Khi viết câu lệnh `*out_delay_ms = delay;`: dấu `*` là **giải tham chiếu (mở cửa ngôi nhà tại địa chỉ đó)** để ghi số `delay` vào bên trong!
   - **Luôn kiểm tra khác `NULL` (`0`) trước khi mở cửa**: `if (out_delay_ms != NULL) { *out_delay_ms = delay; }` — nếu con trỏ bằng `NULL` (chưa trỏ đi đâu) mà cố tình `*out_delay_ms` sẽ gây lỗi sập chương trình (`Load/StoreProhibited Panic`)!
3. **Dấu chấm `.` vs Dấu mũi tên `->` khi dùng `struct`**:
   - Dùng **dấu chấm `.`** khi biến trong tay cậu là **bản thân hộp `struct`**:
     ```c
     mcp9808_sample_t smp;
     float t = smp.temp_c;   // smp là struct thật -> dùng dấu chấm (.)
     ```
   - Dùng **mũi tên `->`** khi biến trong tay cậu là **con trỏ trỏ tới `struct`**:
     ```c
     void print_sample(const mcp9808_sample_t *p) {
         float t = p->temp_c; // p là CON TRỎ struct -> dùng mũi tên (->)
         // Thực chất p->temp_c chỉ là cách viết gọn đẹp của: (*p).temp_c
     }
     ```
   - Khi nhiều `struct` lồng nhau (xem `node_zb.c` dòng 195):
     ```c
     uint16_t src = msg->info.src_address.u.short_addr;
     ```
     Đọc từ trái sang phải cực dễ:
     + `msg` là **con trỏ** (`const esp_zb_zcl_custom_cluster_command_message_t *`) $\Rightarrow$ dùng **`->`** để vào trường `info`.
     + `info` là một **struct con nằm trực tiếp bên trong** (không phải con trỏ) $\Rightarrow$ dùng **`.`** vào `src_address`.
     + `src_address` là struct con $\Rightarrow$ dùng **`.`** vào `u` (`union`), rồi **`.`** lấy `short_addr`!
4. **Con trỏ tổng quát `void *` ("Chiếc hộp không nhãn kiểu")**:
   - Hàm `uint8_t wsn_crc8(const void *data, size_t len)` cần tính mã kiểm lỗi CRC-8 cho **bất kỳ loại gói tin nào** (`wsn_telemetry_pkt_t`, `wsn_ping_pkt_t`, `wsn_cfg_pkt_t`...).
   - Nếu khai báo `const wsn_telemetry_pkt_t *data` thì không truyền được gói Ping vào! Vì vậy C cung cấp `const void *data` — nhận địa chỉ của **mọi kiểu dữ liệu**.
   - Bên trong hàm, muốn đọc từng byte một thì ta ép kiểu sang con trỏ byte 1-byte:
     ```c
     const uint8_t *p = (const uint8_t *)data; // Giờ p[0], p[1], ..., p[len-1] là từng byte liên tiếp!
     ```

---

## 5. Giải mã CON TRỎ HÀM & CALLBACK ("Để lại số điện thoại, khi nào có việc thì gọi!")

Trong C, không chỉ biến dữ liệu mới có địa chỉ trong bộ nhớ, mà **mỗi hàm code sau khi biên dịch cũng nằm tại một địa chỉ trong bộ nhớ Flash**! Một biến lưu địa chỉ của hàm được gọi là **Con trỏ hàm (Function Pointer)**.

Hãy xem ví dụ thật trong `firmware/node/components/board/include/board.h`:
```c
typedef void (*board_btn_cb_t)(board_btn_event_t ev, void *ctx);
```
Cách đọc cú pháp này cho người mới:
- `(*board_btn_cb_t)`: `board_btn_cb_t` là kiểu **con trỏ trỏ tới một hàm**.
- `(board_btn_event_t ev, void *ctx)`: hàm đó nhận vào 2 tham số (`ev` cho biết nhấn ngắn hay nhấn dài, `ctx` là con trỏ ngữ cảnh tùy ý).
- `void` ở đầu: hàm đó không trả về giá trị.

**Tại sao phải dùng Con trỏ hàm (`Callback`)?**
1. Module hạ tầng `board.c` chỉ biết việc vật lý: *"Chân GPIO9 vừa bị nhấn giữ 3 giây!"*. Nó không nên biết (và không được phép phụ thuộc vào) việc tầng trên muốn làm gì khi giữ 3 giây.
2. Khi khởi động, tầng trên `node_app.c` viết sẵn hàm `static void on_button_event(board_btn_event_t ev, void *ctx)` rồi truyền tên hàm đó vào:
   ```c
   board_init(on_button_event, NULL); // Truyền địa chỉ hàm on_button_event xuống cho board.c cất giữ!
   ```
3. Bên trong `board.c`, nó lưu vào biến tĩnh `static board_btn_cb_t s_btn_cb = btn_cb;`. Đến lúc người dùng thực sự nhấn nút 3 giây, `board.c` chỉ việc "bấm số gọi lại":
   ```c
   if (s_btn_cb != NULL) {
       s_btn_cb(BOARD_BTN_LONG_PRESS, s_btn_ctx); // Chính là nhảy tới chạy hàm on_button_event() ở node_app.c!
   }
   ```
Cùng nguyên lý y hệt này xuất hiện xuyên suốt toàn bộ dự án:
- **Trong `node_zb.h`**: `struct node_zb_callbacks_t` gom hẳn **3 con trỏ hàm** (`on_telemetry_ack`, `on_set_config`, `on_identify`) thành một bảng giao tiếp gọn gàng!
- **Trong Python FastAPI**: `Depends(require_admin)` chính là truyền hàm `require_admin` cho FastAPI tự gọi trước khi vào API.
- **Trong JavaScript**: `new IntersectionObserver((entries) => { ... })` hay `ws.onMessage((msg) => { ... })` chính là truyền hàm ẩn danh (Arrow Function Callback)!

---

## 6. Phép Toán Thao tác Bit (Bitwise Operations) Dùng Rất Nhiều trong Vi điều khiển

Vi điều khiển làm việc sát phần cứng nên thường nhồi **8 trạng thái đúng/sai vào đúng 1 byte `uint8_t flags`** (tiết kiệm 8 lần băng thông sóng radio!):

| Phép toán | Ví dụ trong code dự án | Giải thích dễ hiểu bằng nhị phân |
|---|---|---|
| Dịch trái `1U << n` | `#define WSN_FLAG_TEMP_HIGH (1U << 0)` (`0000 0001` = 1)<br>`#define WSN_FLAG_LATE (1U << 4)` (`0001 0000` = 16) | Tạo một mặt nạ (**Bitmask**) chỉ có đúng **bit thứ `n` bằng `1`**, các bit khác bằng `0`. Với chân GPIO tới 32–64 chân thì phải viết `1ULL << pin` (`ULL` = 64-bit) để không bị tràn quá 32 bit! |
| Bật 1 cờ: `flags \|= MASK` (OR) | `flags \|= WSN_FLAG_TEMP_HIGH;` | Phép `OR (\|)` giữ nguyên mọi bit cũ và ép bit tương ứng lên `1`. |
| Tắt 1 cờ: `reg &= ~MASK` (AND NOT) | `s_cached_cfg_reg &= ~MCP9808_CFG_SHDN;` | Dấu `~` đảo ngược `0001` thành `1110`, đem `AND (&)` sẽ xóa đúng bit đó về `0` mà không ảnh hưởng các bit xung quanh! |
| Kiểm tra 1 cờ: `(flags & MASK) != 0` | `if (pkt->flags & WSN_FLAG_IS_RELAY)` | Che tất cả các bit khác về `0`, chỉ kiểm tra riêng bit cần hỏi có đang bật `1` hay không. |
| Ghép 2 byte thành số 16-bit | `(rx[0] << 8) \| rx[1]` (`mcp9808.c`) | Cảm biến I2C gửi byte cao trước (`rx[0]`), byte thấp sau (`rx[1]`). Dịch `rx[0]` sang trái 8 ô rồi ghép `rx[1]` vào 8 ô thấp! |

---

## 7. Tại sao Struct Gói tin Radio Phải Có `__attribute__((packed))`?

Trong `wsn_proto.h`, cậu sẽ thấy mọi khung tin đều viết:
```c
typedef struct __attribute__((packed)) {
    uint8_t  magic;      // 1 byte
    uint8_t  version;    // 1 byte
    uint8_t  node_id;    // 1 byte
    uint8_t  flags;      // 1 byte
    ...
} wsn_telemetry_pkt_t;
```
- Mặc định, CPU 32-bit thích đọc các biến 4-byte (`uint32_t`) nằm ở địa chỉ chia hết cho 4, nên trình biên dịch C sẽ tự ý **nhét thêm các byte rác trống (padding bytes)** vào giữa các trường của `struct`!
- Nếu có byte rác chèn ngầm, `sizeof(struct)` sẽ phình to ra và vị trí các byte không còn khớp nhau giữa bên gửi và bên nhận.
- Chỉ thị `__attribute__((packed))` ra lệnh cho GCC: **"Xếp khít rịt từng byte sát cạnh nhau đúng thứ tự khai báo, cấm chèn bất kỳ byte đệm nào!"** $\Rightarrow$ Tổng đúng `39 bytes` chuẩn từng bit trên sóng Zigbee!

---

## 8. Bốn Công cụ Đa nhiệm FreeRTOS trên ESP32-H2 & ESP32-C6

Trên ESP32 chạy hệ điều hành thời gian thực **FreeRTOS**, nhiều công việc (`Task`) chạy song song như nhiều công nhân cùng làm trong một xưởng:
1. **`xTaskCreate(ham_task, "ten", stack_bytes, tham_so, do_uu_tien, NULL)`**: Thuê thêm một công nhân mới chạy vòng lặp `while (true)` độc lập (ví dụ `zb_main` lo sóng Zigbee, `wsn_node_app` lo đọc cảm biến).
2. **`vTaskDelay(pdMS_TO_TICKS(260))`**: Bảo công nhân hiện tại *"Đi nghỉ 260 mili-giây đi, nhường CPU cho công nhân khác làm hoặc cho chip chìm vào Light Sleep tiết kiệm pin!"* (khác hẳn vòng lặp `for` chờ rỗng làm đốt 100% pin!).
3. **`Mutex` (`xSemaphoreCreateMutex`, `xSemaphoreTake`, `xSemaphoreGive`)**: **"Chìa khóa phòng kho duy nhất"**. Khi cả Task Zigbee và Task HTTP cùng muốn sửa bảng `s_nodes[]` hoặc Ring Buffer `s_ring[]`, ai vào trước phải `Take` chìa khóa, sửa xong `Give` trả chìa khóa; người đến sau tự động đứng đợi ở cửa $\Rightarrow$ không bao giờ bị xé rách dữ liệu (**Race Condition**)!
4. **`EventGroup` (`xEventGroupWaitBits` / `xEventGroupSetBits`)**: **"Bảng đèn báo hiệu liên luồng"**. Khi `node_app` vừa phát gói tin xong, nó gọi `xEventGroupWaitBits(..., EV_ACK_RECEIVED, ..., 1800ms)` rồi đi ngủ chờ. Ngay khoảnh khắc Task Zigbee nhận được gói `ACK` từ Gateway bay về, Task Zigbee bấm nút `xEventGroupSetBits(s_ev, EV_ACK_RECEIVED)` đánh thức `node_app` dậy ngay lập tức (chỉ sau ~20 ms thay vì phải ngủ đủ 1800 ms)!
