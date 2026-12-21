# 04.3 – `gw_zb`: Zigbee Coordinator, ACK tức thì, đo RTT, Permit-Join riêng Relay

Files: `gw_zb/CMakeLists.txt`, `idf_component.yml`, `include/gw_zb.h`, `gw_zb.c`.

## 1. Build & API công khai
- `REQUIRES wsn_proto gw_registry gw_time freertos esp_timer nvs_flash`; `idf_component.yml` kéo `esp-zigbee-lib ~1.6.9` và `esp-zboss-lib ~1.6.0` từ Component Registry.
- `gw_zb.h` công khai: `gw_zb_start`, `gw_zb_send_set_config`, `gw_zb_start_ping_burst`, `gw_zb_send_identify`, `gw_zb_set_permit_join`, `gw_zb_factory_reset`. Mọi cấu trúc nội bộ giấu trong `.c`.

## 2. Biến tĩnh
| Biến | Ý nghĩa |
|---|---|
| `s_primary_channel`, `s_tx_power_dbm`, `s_boot_permit_s` | Tham số nhận từ `gw_zb_start`. |
| `volatile bool s_started` | Ghi từ callback tín hiệu Zigbee, đọc từ các task khác → `volatile`. |
| `lqi_slot_t s_lqi_cache[24]`, `s_lqi_idx` | Bộ nhớ đệm vòng "địa chỉ ngắn → LQI cuối cùng" thu ở tầng APS. |
| `ping_tracker_t s_ping`, `s_next_token` | Trạng thái một phép đo RTT đang chạy (token, thời điểm gửi `tx_us`, `got_rsp`, `rtt_ms`…). |

## 3. `aps_indication_observer(esp_zb_apsde_data_ind_t ind)`
Đăng ký bằng `esp_zb_aps_data_indication_handler_register(aps_indication_observer)` (truyền **tên hàm** = con trỏ hàm). Mỗi gói APS đến, stack gọi hàm này **trước** khi xử lý ZCL. Hàm chỉ ghi `ind.lqi` vào cache theo `ind.src_short_addr` rồi `return false` = "tôi chưa xử lý, hãy tiếp tục như bình thường". (Ở đây `ind` được truyền **theo giá trị** – struct nhỏ, copy rẻ.)

## 4. `lookup_coord_neighbor_link_unlocked`
Khởi tạo `*out_rssi=-127, *out_lqi=0` (ghi qua con trỏ), tìm LQI trong cache, rồi duyệt **Neighbor Table** bằng iterator: `esp_zb_nwk_info_iterator_t it = ESP_ZB_NWK_INFO_ITERATOR_INIT; while (esp_zb_nwk_get_next_neighbor(&it, &nbr) == ESP_OK)` — `&it` để hàm *cập nhật* bộ đếm, `&nbr` để *điền* bản ghi. Gặp `nbr.short_addr == short_addr` thì lấy RSSI/LQI thật. Hậu tố `_unlocked` = hàm này **không tự lấy khóa Zigbee**, người gọi phải đang ở trong callback hoặc đã giữ khóa.

## 5. `send_custom_cmd_unlocked(...)`
Tạo `esp_zb_zcl_custom_cluster_cmd_t req = {...}` bằng khởi tạo theo tên: địa chỉ đích 16-bit, endpoint, `ESP_ZB_APS_ADDR_MODE_16_ENDP_PRESENT`, profile HA, `cluster_id = WSN_ZB_CLUSTER_ID (0xFF10)`, `dis_default_resp = 1` (không cần "default response" thừa), `custom_cmd_id`, và `data = {.type = ESP_ZB_ZCL_ATTR_TYPE_SET, .size, .value}` — mẹo của SDK để gửi **mảng byte tùy ý**. `payload` là `const void *` nên ép `(void *)payload` khi gán vào trường không-const.

## 6. `handle_custom_cluster_msg(const esp_zb_zcl_custom_cluster_command_message_t *msg)`
- `msg->info.cluster`, `msg->info.command.id`, `msg->data.value/size`, `msg->info.src_address.u.short_addr` (mũi tên rồi chấm ở các struct lồng).
- **`WSN_CMD_TELEMETRY`**: `wsn_pkt_validate` (magic+version+độ dài+CRC); `memcpy(&pkt, buf, sizeof(pkt))` (copy ra biến cục bộ để tránh vấn đề căn lề bộ nhớ); dựng `wsn_telemetry_ack_pkt_t ack` (có `server_epoch_s` nếu đã đồng bộ giờ), `wsn_pkt_finalize`, **gửi ACK ngay lập tức** (để Leaf thôi retry và đi ngủ), rồi tra RSSI/LQI và gọi `gw_registry_ingest_telemetry(&pkt, src_short, hop_rssi, hop_lqi)`.
- **`WSN_CMD_CONFIG_ACK`**: validate, định dạng `"node=%u status=%u"` bằng `snprintf` (an toàn kích thước), `gw_registry_push_cmd_ack(cmd_id, ok/fail, det)`.
- **`WSN_CMD_PING_RSP`**: lấy `rx_us = esp_timer_get_time()` *ngay đầu nhánh* (giảm sai số), nếu `rsp.token == s_ping.token` thì `rtt_ms = (rx_us - tx_us)/1000.0f`, `aps_ack_ms` từ mốc xác nhận APS, `s_ping.hops = rsp.hops`, rồi **`xSemaphoreGive(s_ping.done_sem)`** để đánh thức task đang chờ.

## 7. `esp_zb_app_signal_handler` (hàm "hook" do stack gọi)
Switch theo `*signal_struct->p_app_signal`:
- `SKIP_STARTUP` → khởi tạo BDB.
- `DEVICE_FIRST_START/REBOOT` → `esp_zb_set_tx_power`; *factory new* → `NETWORK_FORMATION` (lập PAN); đã có mạng → `esp_zb_bdb_open_network(s_boot_permit_s)` + `gw_registry_set_zb_meta(...)` + sự kiện `gw_boot`.
- `BDB_SIGNAL_FORMATION` OK → `s_started = true`, mở steering/permit-join, ghi sự kiện; lỗi → hẹn thử lại bằng `esp_zb_scheduler_alarm((esp_zb_callback_t)bdb_commission_cb, mode, 1500)` (**con trỏ hàm + tham số + độ trễ ms**).
- `DEVICE_ANNCE`, `DEVICE_UPDATE`, `LEAVE_INDICATION`: ép con trỏ tham số `(esp_zb_zdo_signal_*_params_t *)esp_zb_app_signal_get_params(p_sg_p)` (con trỏ `void *` ép sang đúng kiểu struct) rồi đọc trường bằng `->`; `LEAVE` không rejoin → sự kiện `node_left`.
- `PERMIT_JOIN_STATUS` → cập nhật metadata gửi lên server.

## 8. `coordinator_main_task`
`esp_zb_init(&cfg)` với vai trò `ESP_ZB_DEVICE_TYPE_COORDINATOR`, `max_children = 24`; `esp_zb_nwk_set_link_status_period(10)` (gói link-status 10 s để phát hiện mất Relay nhanh); xây danh sách cluster: Basic, Identify, Temperature (client) + **custom 0xFF10 cả server lẫn client**; endpoint device-id `HOME_GATEWAY`; đăng ký observer APS, handler trạng thái gửi, `esp_zb_core_action_handler_register(zb_action_handler)`; đặt mặt nạ kênh `1UL << channel`; `esp_zb_start(false)`; `esp_zb_stack_main_loop()` (không bao giờ trở về).

## 9. `gw_zb_start`
Lưu tham số, `s_ping.done_sem = xSemaphoreCreateBinary()`, `esp_zb_platform_config` (radio native, không host), `xTaskCreate(coordinator_main_task, "zb_coord", 6144, NULL, 6, NULL)`.

## 10. Các hàm gửi lệnh
`gw_zb_send_set_config / send_identify`: nếu `!s_started` → `ESP_ERR_INVALID_STATE`; `esp_zb_lock_acquire(pdMS_TO_TICKS(1000))` (**khóa Zigbee bắt buộc** khi gọi API từ task ngoài); gửi; `esp_zb_lock_release()`.

### `gw_zb_set_permit_join(bool target_only_relay, uint16_t relay_short, uint8_t duration_s)`
- Toàn mạng: `esp_zb_bdb_open_network(duration)` (0 → `close_network`).
- **Chỉ một Relay** (để ép Leaf đi ≥2 hop): mở Trust Center rồi gửi **hai** `esp_zb_zdo_permit_joining_req`: (1) tới `0x0000` với `permit_duration = 0` → đóng cửa Coordinator; (2) tới `relay_short` với `duration_s`, `tc_significance = 1`. Callback `permit_join_zdo_cb(esp_zb_zdp_status_t, void *user_ctx)` nhận ngữ cảnh là địa chỉ relay: truyền `(void *)(uintptr_t)relay_short` – ép số nguyên 16-bit qua `uintptr_t` (số nguyên cùng cỡ con trỏ) rồi mới thành `void *`, và trong callback ép ngược `(uint16_t)(uintptr_t)user_ctx`.

## 11. Đo RTT: `gw_zb_start_ping_burst` + `ping_worker_task`
```mermaid
sequenceDiagram
    participant U as gw_cmd / gw_uplink
    participant S as gw_zb_start_ping_burst
    participant W as ping_worker_task
    participant ZB as Stack Zigbee
    participant N as Node
    U->>S: (cmd_id,node,short,count)
    S->>S: job = malloc(sizeof(ping_job_t))
    S->>W: xTaskCreate(..., job)
    loop count lần
      W->>W: ghi s_ping.token/tx_us, waiting=true
      W->>ZB: PING_REQ (giữ lock khi gửi)
      ZB->>N: ...
      N-->>ZB: PING_RSP
      ZB->>W: callback xSemaphoreGive(done_sem)
      W->>W: xSemaphoreTake(done_sem, 4500ms) → ghi gw_ping_record_t vào registry, in [CSV_PING]
    end
    W->>W: push_cmd_ack(ok nếu có ≥1 phản hồi), free ở đầu task, vTaskDelete(NULL)
```
- **Cấp phát động**: `ping_job_t *job = malloc(...)`; truyền con trỏ cho task mới; trong task: `ping_job_t job = *(ping_job_t *)arg; free(arg);` – sao chép ra stack rồi **giải phóng ngay** (nếu quên `free` → rò rỉ bộ nhớ). Lỗi tạo task cũng phải `free(job)`.
- **Binary semaphore** khác mutex: không có "chủ sở hữu"; một bên `Give` (callback), bên kia `Take` (task) – mô hình "tín hiệu". `xSemaphoreTake(..., 0)` đầu vòng để xóa tín hiệu sót.
- Timeout 4500 ms vì Leaf ngủ chỉ "hé" mỗi 3 s (`keep_alive`).
- `token` tăng dần (bỏ qua 0) để loại phản hồi muộn của lần ping trước.
- In CSV: `printf("[CSV_PING],%lld,%u,%u,%.2f,%.2f,%u,1\n", (long long)ts, ...)` — `%lld` cần ép `long long` vì `int64_t` có thể là `long`.

## 12. `gw_zb_factory_reset`
Lấy khóa Zigbee, `esp_zb_factory_reset()` (xóa phân vùng `zb_storage`, khởi động lại), nhả khóa.
