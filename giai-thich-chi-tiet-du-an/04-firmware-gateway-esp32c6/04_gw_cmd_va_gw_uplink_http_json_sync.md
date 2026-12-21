# 04.4 – `gw_cmd` & `gw_uplink`: JSON, HTTP và giao thức Peek → POST → Pop

## A. `gw_cmd` – giải mã lệnh từ Server
`gw_cmd.h` chỉ công khai `void gw_cmd_dispatch_array(const cJSON *commands_arr);`. `CMakeLists`: `REQUIRES json wsn_proto gw_registry gw_zb` (`json` là component chứa **cJSON**).

### cJSON là gì?
Chuỗi JSON được phân tích thành **cây các nút `cJSON`** trên Heap. Mỗi nút là struct có con trỏ `next/child` và các trường `valueint`, `valuedouble`, `valuestring`. Truy cập:
- `cJSON_GetObjectItemCaseSensitive(obj, "cmd_id")` → con trỏ tới nút con (hoặc `NULL` nếu thiếu).
- `cJSON_IsNumber(p)`, `cJSON_IsString(p)`, `cJSON_IsObject(p)`, `cJSON_IsArray(p)` – kiểm tra kiểu **và** `p != NULL`.
- Đọc: `j_id->valuedouble` (cJSON lưu mọi số thành `double`; `valuedouble` chứa chính xác tới 2^53 nên `cmd_id` an toàn), `j_type->valuestring` (con trỏ `char *`).

### `handle_one_command(const cJSON *item)`
1. Lấy `cmd_id` (`(uint32_t)j_id->valuedouble`), `type`, `node_id` (nếu có, ép `uint8_t`), `params`.
2. **`permit_join`**: đọc `seconds` (mặc định 120, chặn 0..254 vì `permit_duration` là `uint8_t`) và `target`. `strcmp(target,"node")==0` (so sánh chuỗi; trả 0 khi bằng nhau – *không* dùng `==` cho chuỗi C) → tra `gw_registry_find_short_by_node_id(node_id, &r_short, &is_relay)` (hai tham số đầu ra truyền địa chỉ) → phải là Relay → `gw_zb_set_permit_join(true, r_short, secs)`; ngược lại mở toàn mạng. Luôn `gw_registry_push_cmd_ack` + `gw_registry_push_event("permit_join", ...)`.
3. Các lệnh còn lại cần `dst_short`: không có → ACK `fail`.
4. **`set_config`**: `wsn_cfg_pkt_t pkt = {0}` (khởi tạo toàn bộ về 0), bật bit trong `field_mask` cho từng khóa JSON có mặt; nhiệt độ đổi sang 0.01°C: `(int16_t)lround(value * 100.0)` (`lround` làm tròn đúng, không cắt cụt như ép kiểu). `field_mask == 0` → báo lỗi. `wsn_pkt_finalize` rồi `gw_zb_send_set_config`.
5. **`ping`**: `count` mặc định 5 → `gw_zb_start_ping_burst`.
6. **`identify`**: đóng gói `wsn_identify_pkt_t` → `gw_zb_send_identify`.
7. Kiểu lạ → ACK `fail "unsupported command type"`.

`gw_cmd_dispatch_array`: macro `cJSON_ArrayForEach(item, arr)` duyệt danh sách liên kết `child → next`.

## B. `gw_uplink` – đồng bộ HTTP
`gw_uplink.h`: struct `gw_uplink_cfg_t { const char *gw_id, *sync_url, *api_key; uint32_t sync_period_ms; }` và `gw_uplink_start(const gw_uplink_cfg_t *cfg)`.

### Biến tĩnh
`s_cfg`, và các **mảng chuỗi `char s_gw_id[32]`, `s_sync_url[160]`, `s_api_key[96]`** – sao chép (`strncpy`) chuỗi vào bộ nhớ của module để không phụ thuộc vào con trỏ của người gọi (có thể trỏ tới vùng tạm).

### `http_rx_ctx_t` và `http_event_cb`
```c
typedef struct { char *buf; size_t len; size_t cap; } http_rx_ctx_t;
static esp_err_t http_event_cb(esp_http_client_event_t *evt) {
    http_rx_ctx_t *rx = (http_rx_ctx_t *)evt->user_data;
    if (evt->event_id == HTTP_EVENT_ON_DATA && rx && rx->buf && evt->data_len > 0) { ... memcpy ... }
```
Callback được thư viện HTTP gọi **nhiều lần**, mỗi lần một mảnh dữ liệu phản hồi. `user_data` là `void *` ta gài sẵn (`.user_data = &rx_ctx`) → ép về `http_rx_ctx_t *` để gom mảnh vào `rx->buf`, luôn chừa 1 byte cho ký tự kết thúc `'\0'` (`avail = cap - len - 1`).

### `perform_sync_once()` – 8 bước
1. Nếu chưa có Wi-Fi/IP → thoát.
2. Khai báo **`static`** các mảng lô dữ liệu (`readings[24]`, `nodes[16]`, `events[16]`, `pings[16]`, `acks[16]`) – quá lớn cho stack 6 KB của task nên đặt vùng nhớ tĩnh.
3. **Peek**: `gw_registry_peek_*` sao chép dữ liệu ra mảng và trả số phần tử, **chưa xóa** khỏi hàng đợi.
4. Dựng cây cJSON: `cJSON_CreateObject`, `cJSON_AddStringToObject/NumberToObject/BoolToObject/NullToObject`, `cJSON_CreateArray`, `cJSON_AddItemToArray/Object`. Trường tùy chọn (`parent_short`, `rssi`, `lqi`) chỉ thêm khi hợp lệ (`< 0xFFF8`, `!= -127`, `> 0`) khớp hợp đồng API.
5. `char *body = cJSON_PrintUnformatted(root); cJSON_Delete(root);` – in ra chuỗi (cấp phát Heap) rồi giải phóng cả cây.
6. `rx_buf = calloc(1, 4096)` (cấp phát + xóa 0) cho phản hồi; `esp_http_client_init(&hcfg)`, đặt header `Content-Type`, **`X-Gateway-Key`**, `set_post_field`, `esp_http_client_perform`.
7. **Pop chỉ khi thành công** (`err == ESP_OK && 200 ≤ status < 300`): `gw_registry_pop_*(n)`. Thất bại → dữ liệu vẫn ở hàng đợi, lần sau gửi lại (server idempotent nên không trùng).
8. Phân tích phản hồi: `cJSON_Parse(rx_buf)`; `server_epoch_ms` → `gw_time_sync_from_server(...)`; `commands` → `gw_cmd_dispatch_array(...)`; `cJSON_Delete(resp)`. Cuối cùng **`esp_http_client_cleanup(client); free(rx_buf); free(body);`** – thiếu một `free` là rò rỉ bộ nhớ, thiết bị chạy 24/7 sẽ cạn RAM.

```mermaid
sequenceDiagram
    participant R as gw_registry (RAM)
    participant U as gw_uplink
    participant S as FastAPI
    U->>R: peek (copy, chưa xóa)
    U->>S: POST /api/v1/gateway/sync
    alt HTTP 2xx
        S-->>U: {server_epoch_ms, commands[]}
        U->>R: pop (xóa lô đã gửi)
        U->>U: gw_cmd_dispatch_array
    else Lỗi mạng/HTTP khác
        Note over R: Giữ nguyên - gửi lại lần sau
    end
```

### `uplink_worker_task`
Vòng `while(true)`: mỗi 5 s `gw_registry_tick_liveness()` (phát hiện node im lặng); `due` = đến chu kỳ; `urgent` = có dữ liệu mới và đã qua 400 ms kể từ lần sync trước (đẩy nhanh nhưng tránh dồn dập); `vTaskDelay(250 ms)` nhường CPU.

### `gw_uplink_start`
Kiểm tra `cfg != NULL`, sao chép cấu hình + chuỗi (đảm bảo kết thúc bằng `'\0'` nhờ mảng lớn hơn chuỗi và `sizeof - 1`), ép tối thiểu chu kỳ ≥ 1000 ms, `xTaskCreate(uplink_worker_task, "gw_uplink", 6144, NULL, 4, NULL)` (ưu tiên 4, thấp hơn Zigbee 6 để HTTP chậm không cản sóng Zigbee).
