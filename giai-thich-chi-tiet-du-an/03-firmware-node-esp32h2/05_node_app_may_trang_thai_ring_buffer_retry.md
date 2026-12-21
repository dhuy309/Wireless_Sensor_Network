# 03.5 – `node_app`: Máy trạng thái lấy mẫu, Ring Buffer, ACK + Retry

Files: `node/components/node_app/CMakeLists.txt`, `include/node_app.h`, `node_app.c`.
Đây là "bộ não điều phối" của mỗi node: nó **không** biết chi tiết I2C hay Zigbee, mà chỉ gọi các module khác (`mcp9808`, `node_zb`, `board`, `node_store`, `wsn_backoff`, `wsn_proto`).

## 1. `CMakeLists.txt`
`REQUIRES wsn_proto wsn_backoff board mcp9808 node_store node_zb freertos esp_timer` = danh sách component mà `node_app.c` `#include` header của chúng. Quên một mục → lỗi "No such file".

## 2. `node_app.h`
```c
typedef struct {
    uint8_t  node_id;           // 1..5
    bool     is_relay;
    uint8_t  zb_channel;
    int8_t   zb_tx_power_dbm;   // int8_t vì công suất có thể âm (-15..+20 dBm)
    uint16_t default_report_s;
    uint16_t default_sample_s;
    int16_t  default_high_c100; // 0.01°C, có dấu để chứa nhiệt độ âm
    int16_t  default_low_c100;
    uint8_t  max_app_retries;
    uint32_t ack_timeout_ms;
    bool     allow_mock_sensor;
} node_app_init_t;
esp_err_t node_app_start(const node_app_init_t *init);
```
`main.c` điền struct này từ `CONFIG_*` (Kconfig) rồi truyền **địa chỉ** `&app_cfg`. `const` hứa hàm chỉ đọc. Trả `esp_err_t` (`ESP_OK` = 0 là thành công).

## 3. `node_app.c` – phần khai báo
| Khai báo | Giải thích |
|---|---|
| `static const char *TAG = "node_app";` | Chuỗi nhãn cho `ESP_LOGI(TAG,...)`; `static` = chỉ file này thấy. |
| `#define EV_ACK_RECEIVED (1U << 0)` … `EV_FACTORY_RESET (1U << 4)` | Mỗi sự kiện là **một bit** trong EventGroup (bit0..bit4). |
| `#define TX_RING_CAP 16U` | Sức chứa hàng đợi lưu-và-chuyển-tiếp. |
| `typedef struct { uint32_t seq; uint32_t uptime_ms; int16_t temp_c100; uint8_t flags; } staged_sample_t;` | Một mẫu đã chốt, chờ gửi (11 byte logic). |
| `static node_app_init_t s_init; static node_runtime_cfg_t s_cfg;` | Bản sao cấu hình khởi tạo + cấu hình đang chạy (có thể bị đổi từ xa). |
| `static SemaphoreHandle_t s_lock; static EventGroupHandle_t s_ev;` | **Handle** (con trỏ ẩn) tới mutex và event group do FreeRTOS cấp phát. |
| `static bool s_sensor_ok; static uint32_t s_seq_counter;` | Cảm biến có sống không; bộ đếm số thứ tự gói. |
| `static volatile uint32_t s_last_acked_seq; static uint32_t s_consecutive_tx_failures;` | `volatile`: được **ghi từ task Zigbee** (callback ACK) và **đọc từ task ứng dụng** → bắt buộc đọc RAM mỗi lần. |
| `s_ring[TX_RING_CAP]`, `s_ring_head`, `s_ring_count` | Mảng vòng 16 phần tử + vị trí đầu + số phần tử. |
| `s_acc_temp_c100` (`int32_t`), `s_acc_samples`, `s_latched_flags`, `s_last_temp_c100`, `s_prev_threshold_alert` | Bộ tích lũy: cộng dồn nhiệt độ các mẫu để lấy **trung bình** khi báo cáo; `int32_t` để cộng nhiều giá trị `int16_t` không tràn. |

## 4. Ring Buffer (hàng đợi vòng)
```mermaid
flowchart LR
    subgraph RING["s_ring[16] (head=2, count=3)"]
      i0["[0]"] --- i1["[1]"] --- i2["[2] ← head (cũ nhất)"] --- i3["[3]"] --- i4["[4] ← tail+1 (ô ghi tiếp)"]
    end
```
- `ring_push`: lấy mutex; nếu **đầy** (`count == 16`) → bỏ phần tử cũ nhất (`head = (head+1) % 16; count--`); ô ghi = `(head + count) % 16`; ghi; `count++`; nhả mutex. Toán tử `%` (chia lấy dư) làm chỉ số "quay vòng" 15 → 0.
- `ring_peek(staged_sample_t *out)`: sao chép phần tử đầu ra `*out` **không xóa**; trả `true` nếu có. Dùng `*out = s_ring[s_ring_head]` (gán struct cả khối).
- `ring_pop`: bỏ phần tử đầu (`head++`, `count--`) – chỉ gọi **sau khi gửi thành công**.
- Mutex `s_lock` bảo vệ vì task ứng dụng và (gián tiếp) callback có thể chạm vào dữ liệu cùng lúc.

Vì sao dùng "peek rồi mới pop"? Nếu gửi thất bại, gói **vẫn còn** trong buffer → đây chính là cơ chế **không mất mẫu khi đứt Relay** (bài T6).

## 5. Callback (con trỏ hàm) – nhận sự kiện từ module khác
- `on_button_event(board_btn_event_t ev, void *ctx)`: chạy trong ngữ cảnh polling nút. Chỉ **đặt cờ** (`xEventGroupSetBits`) rồi thoát nhanh: nhấn dài → `EV_FACTORY_RESET`; nhấn ngắn → (Relay: `EV_BTN_PermitJoin | EV_FORCE_REPORT`, Leaf: `EV_FORCE_REPORT`). Nguyên tắc: callback không làm việc nặng, chỉ báo cho task chính.
- `on_zb_telemetry_ack(const wsn_telemetry_ack_pkt_t *ack)`: nếu `ack->boot_id == s_cfg.boot_id` (ACK của đúng "đời" khởi động) thì `s_last_acked_seq = ack->seq` và bật bit `EV_ACK_RECEIVED` đánh thức task đang chờ.
- `on_zb_set_config(const wsn_cfg_pkt_t *cmd)`: kiểm tra từng trường theo `cmd->field_mask` (`&` với `WSN_CFG_MASK_*`), chỉ chấp nhận trong biên (`WSN_REPORT_PERIOD_MIN_S..MAX`), kiểm `low < high`; nếu hợp lệ thì gán `s_cfg = updated` (làm việc trên **bản sao `updated`** rồi mới gán một lần → không bao giờ để cấu hình nửa vời), lưu NVS (`node_store_save_cfg`), nạp lại ngưỡng cho MCP9808, rồi ghi `g_wsn_pending_cfg_cmd_id / status` và đặt bit `EV_CFG_UPDATED`. **Việc gửi ACK cấu hình** để task chính làm (không gửi ngay trong callback Zigbee để tránh khóa lồng nhau/deadlock).
- `g_wsn_pending_cfg_cmd_id`, `g_wsn_pending_cfg_status`: biến toàn cục `volatile` làm "hộp thư" giữa callback và task chính (khai báo `extern` trong hàm, định nghĩa ngay dưới).
- `on_zb_identify`: nháy LED `id_cmd->seconds` giây.

## 6. `perform_sensor_sample(bool *out_urgent_alert)`
1. `*out_urgent_alert = false` (nếu con trỏ khác NULL).
2. Đọc cảm biến: `err = s_sensor_ok ? mcp9808_read(&smp) : ESP_ERR_NOT_FOUND;` — `&smp` truyền địa chỉ để driver điền kết quả.
3. Nếu lỗi: có `allow_mock_sensor` → sinh sóng giả lập `2500 + node_id*35 + (sec%70)*5` (đơn vị 0.01°C); nếu không → đặt cờ `WSN_FLAG_SENSOR_ERR` và dùng lại giá trị cũ.
4. Lấy `hi/lo` dưới mutex.
5. So ngưỡng: `temp_c100 >= hi` → `WSN_FLAG_TEMP_HIGH`; `<= lo` → `WSN_FLAG_TEMP_LOW`; chân ALERT phần cứng hoặc cờ so sánh của MCP9808 → `WSN_FLAG_HW_ALERT`.
6. Cộng vào bộ tích lũy; `s_latched_flags |= flags` (cờ "dính": nếu giữa hai lần báo cáo có lúc vượt ngưỡng thì gói báo cáo vẫn mang cờ).
7. **Phát hiện cạnh lên**: `now_alert && !s_prev_threshold_alert` → `*out_urgent_alert = true` ⇒ gửi **ngay** thay vì chờ hết chu kỳ.

## 7. `stage_report_packet()`
Lấy nhiệt độ trung bình `s_acc_temp_c100 / s_acc_samples` (nếu chưa có mẫu thì dùng mẫu cuối), gom cờ, xóa bộ tích lũy, `s_seq_counter++`, tạo `staged_sample_t item = {...}` (khởi tạo theo tên trường – *designated initializer*) và `ring_push(&item)`.

## 8. `transmit_one_staged_with_backoff(const staged_sample_t *item, bool is_backlog)`
```mermaid
flowchart TD
    S[Bắt đầu] --> J{node_zb_is_joined?}
    J -- Không --> F0[return false]
    J -- Có --> P[Dựng wsn_telemetry_pkt_t, memset 0, điền trường, wsn_pkt_finalize]
    P --> T[Bật TX marker IO2, node_zb_send_telemetry]
    T --> W[xEventGroupWaitBits chờ EV_ACK_RECEIVED tối đa ack_timeout_ms]
    W --> A{ACK đúng seq?}
    A -- Có --> OK[consecutive_failures=0, return true]
    A -- Không --> B{wsn_backoff_next_delay?}
    B -- Hết lượt --> FF[failures++, nếu >=2 → node_zb_request_rejoin, return false]
    B -- Còn --> D[vTaskDelay backoff] --> P
```
Điểm đáng chú ý:
- `memset(&pkt, 0, sizeof(pkt))`: xóa sạch struct (kể cả byte lẻ) trước khi điền → gói không chứa rác bộ nhớ.
- `memcpy(pkt.ieee, li.ieee, 8)`: sao chép 8 byte địa chỉ IEEE (mảng không gán được bằng `=`).
- `pkt.retry = bo.attempt` – số lần thử lại thực tế được gửi lên server để thống kê.
- `xEventGroupClearBits` trước khi gửi để xóa ACK cũ còn sót; `xEventGroupWaitBits(s_ev, EV_ACK_RECEIVED, pdTRUE /*xóa bit khi thoát*/, pdFALSE /*chỉ cần 1 bit*/, pdMS_TO_TICKS(timeout))`.
- `esp_timer_get_time()` trả micro-giây `int64_t`; hiệu hai lần đo /1000 → RTT mili-giây của ACK.
- Điều kiện thành công kép: `(bits & EV_ACK_RECEIVED) && s_last_acked_seq == item->seq` (đúng gói chứ không phải ACK trễ của gói trước).
- `board_tx_marker_set(true/false)` kéo chân IO2 lên/xuống để bạn đo thời gian TX bằng oscilloscope.

## 9. `flush_tx_ring()`
Lặp tối đa 4 gói mỗi lượt: `ring_peek` → tính tuổi `age_ms`; >5 s coi là *backlog* → đặt cờ `LATE`; gửi thành công mới `ring_pop`, thất bại thì `break` (giữ nguyên để lượt sau).

## 10. `node_app_task` – vòng lặp chính
- Khởi tạo `next_sample_ms`, `next_report_ms = now + jitter(report*1000, 15%)`.
- Mỗi vòng: tính khoảng ngủ tới mốc gần nhất (≥20 ms; 100 ms nếu nút BOOT đang giữ để nhận diện nhấn dài), `xEventGroupWaitBits` chờ **sự kiện hoặc hết giờ** (ngủ thật sự → FreeRTOS được phép đưa chip vào Light Sleep).
- Xử lý bit: `EV_FACTORY_RESET` (nháy LED rồi `node_zb_factory_reset`), `EV_BTN_PermitJoin` (Relay mở permit-join 180 s), `EV_CFG_UPDATED` (gửi `node_zb_send_cmd_ack(cid, node_id, st)` rồi dời mốc lấy mẫu/báo cáo).
- Đến mốc mẫu → `perform_sensor_sample`; đến mốc báo cáo / khẩn cấp / nhấn nút → `stage_report_packet(); flush_tx_ring();` rồi đặt mốc kế tiếp có **jitter ±10%**.
- Nhánh `else if (s_ring_count > 0 && node_zb_is_joined())`: vừa nối lại mạng thì tự xả tồn đọng.

## 11. `node_app_start`
Sao chép `*init` vào `s_init` (copy struct bằng `=`), tạo mutex + event group, `board_init(on_button_event, NULL)` (đăng ký callback), nạp cấu hình mặc định rồi `node_store_init_and_load(&s_cfg)` (NVS ghi đè nếu có và tăng `boot_id`), khởi tạo MCP9808 (Leaf: `low_power_shutdown_between_reads = !is_relay`), điền `node_zb_callbacks_t cbs = { .on_telemetry_ack = ..., ... }` (gán **tên hàm** = địa chỉ hàm), `node_zb_start(...)`, cuối cùng `xTaskCreate(node_app_task, "wsn_node_app", 4096, NULL, 5, NULL)` (stack 4096 byte, ưu tiên 5).
