# Bài 04: Giao Thức Mạng Lưới Zigbee 3.0 `node_zb` — Relay Router Đa Chặng & Leaf Sleepy End Device

> **Mục tiêu bài học:** Giải phẫu **100% từng dòng code** của toàn bộ tầng mạng không dây `node_zb` (`CMakeLists.txt`, `include/node_zb.h` dài 77 dòng, và toàn bộ `node_zb.c` dài **583 dòng**). Bạn sẽ hiểu tường tận cách một vi điều khiển **ESP32-H2** đóng hai vai trò đối lập nhau bằng `#ifdef CONFIG_ZB_ZED` (**Relay Router** luôn thức chuyển tiếp gói tin vs **Leaf Sleepy End Device** ngủ Light Sleep), cách khóa đa luồng **`esp_zb_lock_acquire`** bảo vệ Zigbee Stack, cách duyệt **Bảng Định Tuyến (Routing Table)** và **Bảng Láng Giềng (Neighbor Table)** để tìm `parent_short`, `hops`, `RSSI`, `LQI`, cách xây dựng Endpoint 10 với **Custom ZCL Cluster `0xFF10`**, và toàn bộ vòng đời tín hiệu mạng trong **`esp_zb_app_signal_handler`**.

---

## 1. Bức Tranh Kiến Trúc Zigbee 3.0 Trên ESP32-H2: Hai Vai Trò & Hai Luồng Thực Thi

Trong mạng cảm biến không dây (WSN) của đồ án EE4552 gồm **1 Coordinator (ESP32-C6 Gateway)** và **5 Sensor Nodes (ESP32-H2)**:
- **Node 1 & Node 2 (`is_relay = true`, biên dịch KHÔNG có `CONFIG_ZB_ZED`):** Đóng vai trò **Zigbee Router (ZR / FFD — Full-Function Device)**. Máy thu vô tuyến IEEE 802.15.4 luôn bật (`rx_on_when_idle = true`), cho phép tối đa `16` nút con bám vào, trao đổi bản tin Link-Status mỗi `10 giây` để tự động bẻ lái định tuyến (Mesh Self-Healing), đồng thời bản thân nó cũng đọc cảm biến MCP9808 và gửi nhiệt độ của chính nó!
- **Node 3, Node 4 & Node 5 (`is_relay = false`, biên dịch CÓ `CONFIG_ZB_ZED`):** Đóng vai trò **Sleepy End Device (ZED / RFD — Reduced-Function Device)**. Giữa các lần đo/gửi, cả Radio 802.15.4 và CPU RISC-V đều tắt vào chế độ **Light Sleep** thông qua tín hiệu `ESP_ZB_COMMON_SIGNAL_CAN_SLEEP` -> `esp_zb_sleep_now()`.

```mermaid
flowchart TD
    subgraph APP_THREAD["Task 1: wsn_node_app (Priority 5 - node_app.c)"]
        A1["node_zb_get_link_info(&li)"]
        A2["node_zb_send_telemetry(&pkt)"]
        A3["node_zb_send_cmd_ack(...)"]
        A4["node_zb_open_local_permit_join() / request_rejoin()"]
    end

    LOCK["Khóa Mutex Zigbee Stack:<br/>esp_zb_lock_acquire() ... esp_zb_lock_release()"]

    subgraph ZB_THREAD["Task 2: zb_main (Priority 6 - esp_zb_stack_main_loop)"]
        SIG["esp_zb_app_signal_handler()<br/>(Boot, Steering, Rejoin, Leave, Can_Sleep)"]
        ACT["zb_action_handler() -> handle_custom_cluster_msg()<br/>(TELEMETRY_ACK, SET_CONFIG, PING_REQ, IDENTIFY)"]
        UNL["fill_link_info_unlocked() & send_custom_cmd_unlocked()<br/>(Đã giữ khóa sẵn bên trong Stack!)"]
    end

    APP_THREAD -->|"Bắt buộc xin khóa trước khi gọi Stack"| LOCK --> ZB_THREAD
    SIG --> UNL
    ACT --> UNL
    ACT -->|"Gọi ngược qua struct con trỏ hàm s_cbs"| APP_THREAD
```

> [!IMPORTANT]
> **Quy tắc sống còn về Đa luồng (Thread-Safety) trong ESP-Zigbee SDK:**
> Lõi thư viện Zigbee (ZBOSS) chạy bên trong một task riêng tên là `zb_main` (ưu tiên `6`) và **KHÔNG tự động an toàn đa luồng**.
> - Khi `zb_main` tự gọi vào `esp_zb_app_signal_handler` hoặc `zb_action_handler`, bản thân `zb_main` **đã giữ khóa Zigbee rồi** -> bên trong callback ta gọi thẳng các hàm hậu tố **`_unlocked`** (`fill_link_info_unlocked`, `send_custom_cmd_unlocked`). Nếu gọi lại `esp_zb_lock_acquire` ở đó có thể gây treo khóa (**Deadlock**)!
> - Ngược lại, khi task ứng dụng `wsn_node_app` (ưu tiên `5`) gọi các hàm công khai (`node_zb_send_telemetry`, `node_zb_get_link_info`...), ta **bắt buộc** phải xin khóa `esp_zb_lock_acquire(...)` trước khi chạm vào bất kỳ hàm `esp_zb_*` nào, và nhả khóa `esp_zb_lock_release()` ngay khi xong!

---

## 2. Giải Thích File `node/components/node_zb/CMakeLists.txt` (Dòng 1–5)

```cmake
// Dòng 1–5 của node/components/node_zb/CMakeLists.txt
idf_component_register(
    SRCS "node_zb.c"
    INCLUDE_DIRS "include"
    REQUIRES wsn_proto board freertos esp_timer nvs_flash esp_pm
)
```

- **`SRCS "node_zb.c"`** & **`INCLUDE_DIRS "include"`**: Đăng ký file nguồn `node_zb.c` và thư mục header `include/node_zb.h`.
- **`REQUIRES wsn_proto board freertos esp_timer nvs_flash esp_pm`** *(cùng với managed components `esp-zigbee-lib` / `esp-zboss-lib` tự động nạp từ `idf_component.yml`)*:
  - `wsn_proto`: Định nghĩa cấu trúc gói tin đóng gói (`wsn_telemetry_pkt_t`, `wsn_ping_pkt_t`...) và kiểm tra CRC-8 (`wsn_pkt_validate`, `wsn_pkt_finalize`).
  - `board`: Để nháy LED phản hồi (`board_led_pulse`, `board_led_identify`) ngay khi gia nhập mạng hoặc nhận lệnh Ping/Identify.
  - `esp_pm`: Thư viện **Power Management** (`esp_pm_configure`) kích hoạt chế độ tự động ngủ **Light Sleep** cho Node Leaf ZED.

---

## 3. Giải Thích Từng Dòng File `node/components/node_zb/include/node_zb.h` (Dòng 1–77)

### 3.1. Cụm Dòng 1–29: Cấu Trúc Thông Tin Liên Kết `node_link_info_t` & Bảng Con Trỏ Hàm `node_zb_callbacks_t`

```c
// Dòng 1–29 của node/components/node_zb/include/node_zb.h
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"
#include "wsn_proto.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    bool     joined;
    uint16_t self_short;
    uint16_t pan_id;
    uint8_t  channel;
    uint8_t  ieee[8];
    uint16_t parent_short;  /* Next-hop / Parent short address (0x0000 = Coordinator) */
    uint8_t  hops;          /* Estimated hop count to Coordinator (1, 2, 3...) */
    int8_t   parent_rssi;   /* Link RSSI (dBm) toward parent/next-hop */
    uint8_t  parent_lqi;    /* Link LQI (0..255) toward parent/next-hop */
} node_link_info_t;

typedef struct {
    void (*on_telemetry_ack)(const wsn_telemetry_ack_pkt_t *ack);
    void (*on_set_config)(const wsn_cfg_pkt_t *cfg_cmd);
    void (*on_identify)(const wsn_identify_pkt_t *id_cmd);
} node_zb_callbacks_t;
```

#### Giải thích chi tiết từng trường & kỹ thuật "Interface trong C":
- **Dòng 12–22 (`node_link_info_t`):** Chụp ảnh nhanh (snapshot) toàn bộ thông số vô tuyến hiện thời của Node để đính kèm vào gói Telemetry hoặc gói trả lời Ping:
  - `joined`: `true` nếu Node đã gia nhập mạng PAN hợp lệ.
  - `self_short`: Địa chỉ mạng ngắn **16-bit NWK Short Address** do mạng cấp động (ví dụ `0x3A1F`; Coordinator luôn cố định là `0x0000`).
  - `pan_id`: Mã nhận diện mạng cá nhân 16-bit (**Personal Area Network ID**).
  - `channel`: Kênh tần số hiện tại (`11..26`, mặc định `25`).
  - `ieee[8]`: Địa chỉ MAC phần cứng **64-bit IEEE EUI-64** duy nhất toàn cầu ghi chết trong eFuse của từng con chip ESP32-H2 (8 byte).
  - `parent_short`: Địa chỉ ngắn 16-bit của nút cha (với Leaf ZED) hoặc trạm chuyển tiếp kế tiếp `next-hop` về Coordinator (với Relay Router). Nhờ trường này, Web Dashboard vẽ được **cây đồ thị tô-pô mạng thời gian thực** (ai đang nối qua Relay nào, ai nối thẳng về Gateway `0x0000`)!
  - `hops`: Số chặng nhảy về tới Gateway (`1` = trực tiếp 1-hop về Gateway, `2` = đi 2-hop qua 1 Relay, `3` = qua 2 Relay...).
  - `parent_rssi`: Cường độ tín hiệu thu **RSSI** tính bằng `dBm` (`int8_t` có dấu vì luôn âm, ví dụ `-55 dBm` là sóng rất khỏe, `-88 dBm` là sóng yếu).
  - `parent_lqi`: Chỉ số chất lượng liên kết **LQI (Link Quality Indicator)** không dấu `0..255` (`255` là sạch nhiễu nhất).
- **Dòng 24–28 (`node_zb_callbacks_t` — Struct chứa 3 Con Trỏ Hàm!):**
  - Ở Bài 02 (`board.h`), ta đã học cách truyền 1 con trỏ hàm đơn lẻ. Nhưng `node_zb` có tới **3 loại bản tin điều khiển chiều xuống (downlink)** cần báo cho `node_app` xử lý:
    1. `on_telemetry_ack`: Khi Gateway báo đã nhận được gói nhiệt độ (`const wsn_telemetry_ack_pkt_t *ack`).
    2. `on_set_config`: Khi Gateway gửi lệnh đổi chu kỳ/ngưỡng từ xa (`const wsn_cfg_pkt_t *cfg_cmd`).
    3. `on_identify`: Khi Gateway gửi lệnh nháy LED tìm thiết bị (`const wsn_identify_pkt_t *id_cmd`).
  - Gom cả 3 con trỏ hàm vào 1 `struct` `node_zb_callbacks_t` chính là cách người lập trình C tạo ra **Interface** (tương tự `interface` trong Java/C# hay bảng phương thức ảo `vtable` trong C++). Mọi tham số gói tin đều có `const ... *` để hàm callback bên trên chỉ đọc dữ liệu mà không sửa vùng đệm nhận.

---

### 3.2. Cụm Dòng 30–77: Nguyên Mẫu 8 Hàm Giao Diện Công Khai Của `node_zb`

```c
// Dòng 30–77 của node/components/node_zb/include/node_zb.h
/**
 * @brief Initialize Zigbee platform, power management (Light Sleep for ZED),
 *        and spawn the Zigbee main task.
 */
esp_err_t node_zb_start(uint8_t node_id, bool is_relay, int8_t tx_power_dbm,
                        uint8_t primary_channel, const node_zb_callbacks_t *cbs);

/**
 * @brief Return true when joined to a Zigbee PAN.
 */
bool node_zb_is_joined(void);

/**
 * @brief Query live NWK short address, IEEE EUI-64, Neighbor/Route table parent,
 *        estimated hop count, RSSI, and LQI (thread-safe).
 */
void node_zb_get_link_info(node_link_info_t *out);

/**
 * @brief Send packed WSN telemetry frame to Coordinator (0x0000) and update local
 *        standard ZCL Temperature Measurement (0x0402) MeasuredValue attribute.
 */
esp_err_t node_zb_send_telemetry(const wsn_telemetry_pkt_t *pkt);

/**
 * @brief Send command execution ACK (WSN_CMD_CONFIG_ACK) back to Coordinator (0x0000).
 */
esp_err_t node_zb_send_cmd_ack(uint32_t cmd_id, uint8_t node_id, uint8_t status);

/**
 * @brief On a Relay Router (ZR), open Permit-Joining locally for duration_s seconds
 *        so multi-hop Leaf nodes can associate specifically through this Relay (Test T3).
 */
esp_err_t node_zb_open_local_permit_join(uint8_t duration_s);

/**
 * @brief Trigger network rejoin/steering recovery when consecutive application ACKs fail (Test T6).
 */
void node_zb_request_rejoin(void);

/**
 * @brief Erase Zigbee persistent storage and reboot (triggered by 3s BOOT button hold).
 */
void node_zb_factory_reset(void);

#ifdef __cplusplus
}
#endif
```

- 8 nguyên mẫu hàm này cung cấp toàn bộ dịch vụ mạng Zigbee an toàn đa luồng cho `node_app`: khởi chạy (`node_zb_start`), kiểm tra kết nối (`node_zb_is_joined`), lấy thông tin đường truyền (`node_zb_get_link_info`), gửi dữ liệu nhiệt độ (`node_zb_send_telemetry`), gửi xác nhận lệnh (`node_zb_send_cmd_ack`), mở cửa cho nút con gia nhập qua Relay (`node_zb_open_local_permit_join`), chủ động tìm lại cha mới khi mất kết nối (`node_zb_request_rejoin`), và xóa trắng cấu hình mạng khôi phục xuất xưởng (`node_zb_factory_reset`).

---

## 4. Giải Thích Từng Dòng File `node/components/node_zb/node_zb.c` (Toàn Bộ Dòng 1–583)

### 4.1. Cụm Dòng 1–37: `#include`, Biến `volatile`, Chuỗi Pascal ZCL & Hàm Hẹn Giờ `bdb_commission_cb`

```c
// Dòng 1–37 của node/components/node_zb/node_zb.c
#include "node_zb.h"
#include <string.h>
#include "board.h"
#include "esp_check.h"
#include "esp_log.h"
#ifdef CONFIG_PM_ENABLE
#include "esp_pm.h"
#endif
#include "esp_zigbee_core.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "ha/esp_zigbee_ha_standard.h"
#include "nwk/esp_zigbee_nwk.h"
#include "zcl/esp_zigbee_zcl_temperature_meas.h"

static const char *TAG = "node_zb";

static uint8_t s_node_id = 1;
static bool s_is_relay = false;
static int8_t s_tx_power_dbm = 8;
static uint8_t s_primary_channel = 25;
static node_zb_callbacks_t s_cbs = {0};
static volatile bool s_joined = false;
static volatile bool s_steering_busy = false;

/* Manufacturer / Model Pascal strings (1st byte = length per ZCL spec) */
static char s_manuf_name[] = "\x09""HUST_WSN1";
static char s_model_id[]   = "\x0B""ESP32H2_MCP";

static void bdb_commission_cb(uint8_t mode_mask)
{
    if (esp_zb_bdb_start_top_level_commissioning(mode_mask) != ESP_OK) {
        ESP_LOGW(TAG, "BDB commissioning (0x%02x) start failed", mode_mask);
        s_steering_busy = false;
    }
}
```

#### Giải thích cực kỳ chi tiết các điểm mấu chốt cho người mới học:
- **Dòng 1–14:** Nạp `<string.h>` (cho `memset`, `memcpy`), `#ifdef CONFIG_PM_ENABLE` nạp `"esp_pm.h"`, và 4 header chính thức của **ESP-Zigbee SDK**: lõi Zigbee (`esp_zigbee_core.h`), chuẩn Home Automation (`esp_zigbee_ha_standard.h`), API truy vấn bảng mạng NWK (`esp_zigbee_nwk.h`), và Cluster đo nhiệt độ chuẩn `0x0402` (`esp_zigbee_zcl_temperature_meas.h`).
- **Dòng 18–24 — Tại sao `s_joined` và `s_steering_busy` BẮT BUỘC phải có từ khóa `volatile`?**
  - Các biến `s_node_id`, `s_is_relay`, `s_tx_power_dbm`, `s_primary_channel`, `s_cbs` chỉ được gán **1 lần duy nhất** lúc khởi tạo trong `node_zb_start()` trước khi các task chạy song song, nên không cần `volatile`.
  - Ngược lại, **`s_joined`** và **`s_steering_busy`** liên tục được **ghi (write)** bởi Task `zb_main` (khi rớt mạng hoặc vào mạng thành công trong `esp_zb_app_signal_handler`) và được **đọc (read)** bất đồng bộ bởi Task `wsn_node_app`!
  - Nếu **không có `volatile`**, trình biên dịch GCC bật tối ưu hóa (`-O2` / `-Os`) thấy bên trong một vòng lặp của `wsn_node_app` không có lệnh nào sửa `s_joined`, nó sẽ đọc `s_joined` từ RAM vào thanh ghi CPU **chỉ 1 lần đầu** rồi cứ kiểm tra thanh ghi đó mãi mãi — dẫn tới lỗi kinh điển: mạng đã vào rồi mà task ứng dụng vẫn tưởng chưa vào! Từ khóa **`volatile`** ra lệnh cho trình biên dịch: *"Biến này có thể thay đổi bất ngờ từ luồng khác, MỖI LẦN đọc/ghi bắt buộc phải truy xuất trực tiếp ô nhớ RAM thực sự!"*.
- **Dòng 27–28 — Tại sao chuỗi `s_manuf_name` lại viết kỳ lạ `"\x09""HUST_WSN1"`?**
  - Trong ngôn ngữ C, chuỗi thông thường (C-string) kết thúc bằng byte `0x00` (`'\0'`).
  - Nhưng đặc tả **Zigbee Cluster Library (ZCL Character String — kiểu `0x42`)** dùng định dạng **Chuỗi Pascal**: **Byte đầu tiên (byte 0) phải chứa ĐỘ DÀI của chuỗi**, theo sau mới là các ký tự ASCII!
  - Chuỗi `"HUST_WSN1"` có đúng **9 ký tự** -> byte đầu là `0x09` (`"\x09"`). Chuỗi `"ESP32H2_MCP"` có **11 ký tự** (`11` ở hệ 16 là `0x0B` -> `"\x0B"`).
  - *Tại sao phải tách thành 2 cặp nháy kép liền nhau `"\x09""HUST_WSN1"` mà không viết liền `"\x09HUST_WSN1"`?* Trong C, hai chuỗi đặt cạnh nhau sẽ tự nối thành 1 mảng liên tục. Tách đôi ra là một mẹo cực giỏi: nếu tên hãng bắt đầu bằng chữ `A..F` (ví dụ `"ABCDEF"`), viết liền `"\x09ABCDEF"` sẽ bị trình biên dịch hiểu nhầm cả cụm `\x09ABCDEF` là **một mã hex duy nhất** và báo lỗi tràn byte! Tách `"\x09""..."` ngắt dứt khoát mã hex 1 byte ở byte đầu tiên!
- **Dòng 30–36 (`bdb_commission_cb`):**
  - Hàm callback nhỏ truyền cho bộ hẹn giờ nội bộ của Zigbee (`esp_zb_scheduler_alarm`) để thử quét tìm mạng lại sau `2s` hoặc `3s` mỗi khi quét thất bại hoặc bị rời mạng. **BDB (Base Device Behavior)** là quy chuẩn gia nhập mạng của Zigbee 3.0; `esp_zb_bdb_start_top_level_commissioning(mode_mask)` kích hoạt quá trình quét kênh và xin gia nhập (Network Steering).

---

### 4.2. Cụm Dòng 38–129: Duyệt Bảng Định Tuyến & Bảng Láng Giềng Tìm Cha, Số Hop, RSSI, LQI (`fill_link_info_unlocked`)

```c
// Dòng 38–129 của node/components/node_zb/node_zb.c
/* Must be called while holding Zigbee lock (or from inside a Zigbee callback) */
static void fill_link_info_unlocked(node_link_info_t *out)
{
    memset(out, 0, sizeof(*out));
    out->joined = s_joined && esp_zb_bdb_dev_joined();
    out->self_short = esp_zb_get_short_address();
    out->pan_id = esp_zb_get_pan_id();
    out->channel = esp_zb_get_current_channel();
    esp_zb_get_long_address(out->ieee);
    out->parent_short = 0xFFFFU;
    out->parent_rssi = -127;
    out->parent_lqi = 0;
    out->hops = 0;

    if (!out->joined || out->self_short >= 0xFFF8U) {
        return;
    }

    if (!s_is_relay) {
        /* Sleepy End Device (ZED): find entry with relationship == PARENT */
        esp_zb_nwk_info_iterator_t it = ESP_ZB_NWK_INFO_ITERATOR_INIT;
        esp_zb_nwk_neighbor_info_t nbr;
        while (esp_zb_nwk_get_next_neighbor(&it, &nbr) == ESP_OK) {
            if (nbr.relationship == ESP_ZB_NWK_RELATIONSHIP_PARENT) {
                out->parent_short = nbr.short_addr;
                out->parent_rssi = nbr.rssi;
                out->parent_lqi = nbr.lqi;
                if (nbr.short_addr == 0x0000U) {
                    out->hops = 1;
                } else {
                    out->hops = (nbr.depth > 0 && nbr.depth < 15) ? (uint8_t)(nbr.depth + 1U) : 2U;
                }
                return;
            }
        }
    } else {
        /* Router (Relay): 1) inspect routing table toward Coordinator 0x0000 */
        uint16_t next_hop = 0xFFFFU;
        esp_zb_nwk_info_iterator_t rit = ESP_ZB_NWK_INFO_ITERATOR_INIT;
        esp_zb_nwk_route_info_t rt;
        while (esp_zb_nwk_get_next_route(&rit, &rt) == ESP_OK) {
            if (rt.dest_addr == 0x0000U && rt.flags.status == ESP_ZB_NWK_ROUTE_STATE_ACTIVE) {
                next_hop = rt.next_hop_addr;
                break;
            }
        }

        /* 2) Scan Neighbor Table for Coordinator (0x0000) or next_hop or best parent router */
        esp_zb_nwk_info_iterator_t it = ESP_ZB_NWK_INFO_ITERATOR_INIT;
        esp_zb_nwk_neighbor_info_t nbr;
        esp_zb_nwk_neighbor_info_t best = {0};
        bool found_best = false;

        while (esp_zb_nwk_get_next_neighbor(&it, &nbr) == ESP_OK) {
            if (nbr.relationship == ESP_ZB_NWK_RELATIONSHIP_CHILD ||
                nbr.relationship == ESP_ZB_NWK_RELATIONSHIP_PREVIOUS_CHILD ||
                nbr.relationship == ESP_ZB_NWK_RELATIONSHIP_UNAUTHENTICATED_CHILD) {
                continue;
            }
            if (next_hop != 0xFFFFU && nbr.short_addr == next_hop) {
                best = nbr;
                found_best = true;
                break;
            }
            if (nbr.relationship == ESP_ZB_NWK_RELATIONSHIP_PARENT) {
                best = nbr;
                found_best = true;
                if (next_hop == 0xFFFFU) {
                    break;
                }
            }
            if (nbr.short_addr == 0x0000U && nbr.lqi > 0) {
                best = nbr;
                found_best = true;
            } else if (!found_best && nbr.device_type != ESP_ZB_DEVICE_TYPE_ED && nbr.lqi > best.lqi) {
                best = nbr;
                found_best = true;
            }
        }

        if (found_best) {
            out->parent_short = best.short_addr;
            out->parent_rssi = best.rssi;
            out->parent_lqi = best.lqi;
            out->hops = (best.short_addr == 0x0000U) ? 1U :
                        ((best.depth > 0 && best.depth < 15) ? (uint8_t)(best.depth + 1U) : 2U);
        } else {
            out->parent_short = 0x0000U;
            out->hops = 1U;
        }
    }
}
```

#### Giải phẫu thuật toán trích xuất tô-pô mạng (Điểm cộng lớn nhất của đồ án!):
1. **Khởi tạo mặc định an toàn (Dòng 41–54):**
   - **`memset(out, 0, sizeof(*out));`**: Chú ý `sizeof(*out)` (có dấu `*`!) trả về kích thước thật của cả struct `node_link_info_t`, còn nếu viết nhầm `sizeof(out)` thì nó chỉ xóa có 4 byte đầu (kích thước của biến con trỏ)!
   - Lấy các thông tin cơ bản từ Stack: `esp_zb_bdb_dev_joined()`, `esp_zb_get_short_address()`, `esp_zb_get_pan_id()`, `esp_zb_get_current_channel()`, và `esp_zb_get_long_address(out->ieee)` (ở đây `out->ieee` là mảng `uint8_t[8]` nên truyền tên mảng chính là truyền địa chỉ phần tử đầu `&out->ieee[0]`).
   - Gán giá trị mặc định chưa biết cha: `parent_short = 0xFFFFU`, `parent_rssi = -127` dBm.
   - **Dòng 52 (`if (!out->joined || out->self_short >= 0xFFF8U) return;`):** Trong chuẩn Zigbee PRO, dải địa chỉ `0xFFF8 .. 0xFFFF` là địa chỉ quảng bá đặc biệt / chưa được cấp phát (`0xFFFE`). Nếu chưa có địa chỉ hợp lệ thì dừng ngay.

2. **Nhánh 1 — Khi Node là Leaf Sleepy End Device (`if (!s_is_relay)` — Dòng 56–72):**
   - Trong mạng cây/lưới Zigbee, một **End Device** luôn gắn kết với **đúng 1 nút Cha duy nhất (Parent)** (có thể là Coordinator `0x0000` nếu ở gần, hoặc là một Relay Router nếu ở xa).
   - Ta tạo biến con chạy `esp_zb_nwk_info_iterator_t it = ESP_ZB_NWK_INFO_ITERATOR_INIT;` và lặp `while (esp_zb_nwk_get_next_neighbor(&it, &nbr) == ESP_OK)` để quét từng dòng trong **Bảng Láng Giềng (Neighbor Table)** của tầng NWK.
   - Khi gặp mục có mối quan hệ `nbr.relationship == ESP_ZB_NWK_RELATIONSHIP_PARENT`:
     - Lấy ngay `parent_short = nbr.short_addr`, `parent_rssi = nbr.rssi`, `parent_lqi = nbr.lqi`.
     - **Tính số chặng `hops`:** Nếu cha chính là Coordinator (`0x0000U`) -> `hops = 1` (1 chặng trực tiếp). Nếu cha là một Relay Router: độ sâu cây `nbr.depth` của Relay nối thẳng Coordinator là `1` -> số chặng của Leaf là `nbr.depth + 1 = 2` chặng (nếu `depth` chưa đồng bộ tức `0` hoặc `>=15` thì gán mặc định `2` chặng vì đã đi qua 1 Router khác `0x0000`).

3. **Nhánh 2 — Khi Node là Relay Router (`else` — Dòng 73–128):**
   - Khác với End Device chỉ nhìn thấy 1 cha cố định, một **Zigbee Router** định tuyến gói tin động theo giao thức **AODV (Ad-hoc On-Demand Distance Vector) / Many-to-One Routing**! Lúc đầu nó có thể gia nhập qua Coordinator, nhưng sau đó định tuyến vòng qua một Router khác có sóng tốt hơn.
   - Do đó, thuật toán thực hiện **2 bước chuẩn xác**:
     - **Bước 1 — Tra Bảng Định Tuyến (`esp_zb_nwk_get_next_route` — Dòng 75–83):** Tìm tuyến đường đang hoạt động (`ESP_ZB_NWK_ROUTE_STATE_ACTIVE`) hướng về đích Coordinator `rt.dest_addr == 0x0000U` để biết chính xác trạm kế tiếp `next_hop = rt.next_hop_addr`.
     - **Bước 2 — Quét Bảng Láng Giềng để lấy RSSI, LQI và Depth của trạm kế tiếp đó (Dòng 86–127):**
       - **Dòng 92–96:** Bỏ qua ngay (`continue`) mọi nút là **con (`CHILD`)** của Relay này (vì ta đang tìm đường đi *lên* về phía Gateway, không được chọn ngược xuống các nút Leaf con!).
       - Ưu tiên 1 (Dòng 97–101): Khớp chính xác `nbr.short_addr == next_hop` trong bảng định tuyến -> chốt ngay (`break`)!
       - Ưu tiên 2 (Dòng 102–108): Nút có quan hệ `PARENT` lúc gia nhập (nếu chưa có route `next_hop` riêng thì dừng chọn luôn).
       - Ưu tiên 3 & 4 (Dòng 109–115): Bản thân Coordinator `0x0000U` nếu nghe thấy sóng (`nbr.lqi > 0`), hoặc Router láng giềng (`device_type != ED`) có chất lượng sóng `LQI` cao nhất.

---

### 4.3. Cụm Dòng 131–259: Gửi & Nhận Gói Tin Trên Custom ZCL Cluster `0xFF10` (Phân Tích `struct` Lồng Nhau & `union`)

```c
// Dòng 131–259 của node/components/node_zb/node_zb.c
static void send_custom_cmd_unlocked(uint16_t dst_short, uint8_t dst_ep, uint16_t cmd_id,
                                     uint8_t direction, const void *payload, uint16_t len)
{
    esp_zb_zcl_custom_cluster_cmd_t req = {
        .zcl_basic_cmd = {
            .dst_addr_u.addr_short = dst_short,
            .dst_endpoint = dst_ep,
            .src_endpoint = WSN_ZB_ENDPOINT,
        },
        .address_mode = ESP_ZB_APS_ADDR_MODE_16_ENDP_PRESENT,
        .profile_id = ESP_ZB_AF_HA_PROFILE_ID,
        .cluster_id = WSN_ZB_CLUSTER_ID,
        .dis_default_resp = 1,
        .direction = direction,
        .custom_cmd_id = cmd_id,
        .data = {
            .type = ESP_ZB_ZCL_ATTR_TYPE_SET,
            .size = len,
            .value = (void *)payload,
        },
    };
    esp_zb_zcl_custom_cluster_cmd_req(&req);
}

static esp_err_t handle_custom_cluster_msg(const esp_zb_zcl_custom_cluster_command_message_t *msg)
{
    ESP_RETURN_ON_FALSE(msg != NULL, ESP_FAIL, TAG, "null zcl msg");
    if (msg->info.status != ESP_ZB_ZCL_STATUS_SUCCESS || msg->info.cluster != WSN_ZB_CLUSTER_ID) {
        return ESP_OK;
    }

    const void *buf = msg->data.value;
    uint16_t len = msg->data.size;
    uint8_t cmd = msg->info.command.id;

    switch (cmd) {
    case WSN_CMD_TELEMETRY_ACK:
        if (wsn_pkt_validate(buf, len, sizeof(wsn_telemetry_ack_pkt_t))) {
            wsn_telemetry_ack_pkt_t ack;
            memcpy(&ack, buf, sizeof(ack));
            if (ack.node_id == s_node_id && s_cbs.on_telemetry_ack) {
                s_cbs.on_telemetry_ack(&ack);
            }
        }
        break;

    case WSN_CMD_SET_CONFIG:
        if (wsn_pkt_validate(buf, len, sizeof(wsn_cfg_pkt_t))) {
            wsn_cfg_pkt_t cfg;
            memcpy(&cfg, buf, sizeof(cfg));
            if (cfg.node_id == 0 || cfg.node_id == s_node_id) {
                if (s_cbs.on_set_config) {
                    s_cbs.on_set_config(&cfg);
                }
            }
        }
        break;

    case WSN_CMD_PING_REQ:
        if (wsn_pkt_validate(buf, len, sizeof(wsn_ping_pkt_t))) {
            wsn_ping_pkt_t ping;
            memcpy(&ping, buf, sizeof(ping));

            node_link_info_t li;
            fill_link_info_unlocked(&li);

            wsn_ping_rsp_pkt_t rsp = {
                .cmd_id = ping.cmd_id,
                .token = ping.token,
                .gw_tx_us_low = ping.gw_tx_us_low,
                .node_id = s_node_id,
                .hops = li.hops,
                .parent_short = li.parent_short,
                .parent_rssi = li.parent_rssi,
                .parent_lqi = li.parent_lqi,
            };
            wsn_pkt_finalize(&rsp, sizeof(rsp));
            send_custom_cmd_unlocked(msg->info.src_address.u.short_addr,
                                     msg->info.src_endpoint,
                                     WSN_CMD_PING_RSP,
                                     ESP_ZB_ZCL_CMD_DIRECTION_TO_CLI,
                                     &rsp, sizeof(rsp));
            board_led_pulse(25);
            ESP_LOGI(TAG, "PING_REQ token=%u -> replied PING_RSP (hops=%u, parent=0x%04X)",
                     ping.token, rsp.hops, rsp.parent_short);
        }
        break;

    case WSN_CMD_IDENTIFY:
        if (wsn_pkt_validate(buf, len, sizeof(wsn_identify_pkt_t))) {
            wsn_identify_pkt_t id_pkt;
            memcpy(&id_pkt, buf, sizeof(id_pkt));
            if (id_pkt.node_id == 0 || id_pkt.node_id == s_node_id) {
                if (s_cbs.on_identify) {
                    s_cbs.on_identify(&id_pkt);
                } else {
                    board_led_identify(id_pkt.seconds);
                }
                wsn_cmd_ack_pkt_t cack = {
                    .cmd_id = id_pkt.cmd_id,
                    .node_id = s_node_id,
                    .status = 0,
                };
                wsn_pkt_finalize(&cack, sizeof(cack));
                send_custom_cmd_unlocked(0x0000U, WSN_ZB_ENDPOINT, WSN_CMD_CONFIG_ACK,
                                         ESP_ZB_ZCL_CMD_DIRECTION_TO_CLI, &cack, sizeof(cack));
            }
        }
        break;

    default:
        break;
    }
    return ESP_OK;
}

static esp_err_t zb_action_handler(esp_zb_core_action_callback_id_t callback_id, const void *message)
{
    switch (callback_id) {
    case ESP_ZB_CORE_CMD_CUSTOM_CLUSTER_REQ_CB_ID:
    case ESP_ZB_CORE_CMD_CUSTOM_CLUSTER_RESP_CB_ID:
        return handle_custom_cluster_msg((const esp_zb_zcl_custom_cluster_command_message_t *)message);
    case ESP_ZB_CORE_IDENTIFY_EFFECT_CB_ID:
        board_led_identify(5);
        return ESP_OK;
    default:
        return ESP_OK;
    }
}
```

#### Bóc tách cặn kẽ từng khái niệm C & Zigbee trong cụm này:
1. **Hàm đóng gói & phát ZCL Custom Command `send_custom_cmd_unlocked` (Dòng 131–153):**
   - Gửi mảng byte nhị phân tùy biến `payload` (tối đa 39 byte — nằm gọn trong 1 khung IEEE 802.15.4 127 byte mà không bị phân mảnh APS!) tới địa chỉ ngắn `dst_short` (`0x0000` cho Gateway), Endpoint `WSN_ZB_ENDPOINT` (`10`), Profile Home Automation (`0x0104`), Cluster riêng `WSN_ZB_CLUSTER_ID` (`0xFF10`).
   - **`.dis_default_resp = 1` (Dòng 143 — Tối ưu hóa băng thông cực đắt giá!):** Mặc định trong chuẩn ZCL, cứ mỗi lệnh gửi đi, tầng ZCL của bên nhận sẽ tự động dội ngược lại 1 gói *ZCL Default Response* dư thừa làm tốn gấp đôi lượng gói tin trên không trung! Đặt `dis_default_resp = 1` tắt gói phản hồi thừa của ZCL vì giao thức của ta đã có gói ACK ứng dụng chuyên dụng `WSN_CMD_TELEMETRY_ACK` và `WSN_CMD_CONFIG_ACK` kèm CRC-8!
   - `.data.type = ESP_ZB_ZCL_ATTR_TYPE_SET`: Báo cho ESP-Zigbee SDK truyền nguyên khối mảng byte thô (raw byte buffer) có kích thước `.size = len` tại địa chỉ `.value = (void *)payload`.

2. **Giải thích biểu thức truy cập 4 tầng có cả `union`: `msg->info.src_address.u.short_addr` (Dòng 208):**
   - Người mới học C nhìn thấy chuỗi `msg->info.src_address.u.short_addr` thường choáng ngợp. Hãy bóc từng dấu từ trái sang phải:
     1. **`msg->info`**: `msg` là một **con trỏ** (`const esp_zb_zcl_custom_cluster_command_message_t *`), nên bước đầu tiên đi từ con trỏ vào struct bắt buộc dùng **mũi tên `->`** để chạm tới thành viên `info`!
     2. **`.src_address`**: Bản thân `info` là một biến `struct` nằm trực tiếp bên trong `*msg` (không phải con trỏ), nên từ đây trở đi ta dùng **dấu chấm `.`**!
     3. **`.u` (`union` trong C là gì?)**: Trong Zigbee, địa chỉ người gửi có thể là địa chỉ ngắn **16-bit (`uint16_t short_addr`)** HOẶC địa chỉ dài MAC **64-bit (`uint8_t ieee_addr[8]`)**, không bao giờ dùng cả hai cùng lúc. Trong C, **`struct`** cấp phát ô nhớ riêng nối tiếp cho mọi thành viên, còn **`union` (`u`)** cho tất cả thành viên **dùng chung cùng một vùng nhớ chồng lên nhau** (chỉ tốn 8 byte thay vì $2 + 8 = 10$ byte!).
     4. **`.short_addr`**: Lấy đúng cách đọc 2 byte địa chỉ ngắn 16-bit của người vừa gửi gói `PING_REQ` để gửi trả `PING_RSP` ngay về địa chỉ đó! (Tương tự ở dòng 136: `.dst_addr_u.addr_short = dst_short` cũng là ghi vào thành viên `addr_short` của `union dst_addr_u`).

3. **Tại sao phải `memcpy(&ack, buf, sizeof(ack))` thay vì ép kiểu con trỏ trực tiếp `(wsn_telemetry_ack_pkt_t *)buf`? (Dòng 168–170, 178–180, 190–192, 220–222):**
   - Trước hết, `wsn_pkt_validate(buf, len, sizeof(...))` kiểm tra đủ **4 lớp khiên bảo vệ**: `magic == 0x57 ('W')`, `version == 0x01`, `len == sizeof(...)`, và **`CRC-8/MAXIM`** khớp 100%.
   - Sau đó, vì vùng đệm `buf` bên trong bộ thu Zigbee có thể bắt đầu tại một địa chỉ lẻ (ví dụ `0x40812301`, không chia hết cho 4), nếu ép kiểu con trỏ trực tiếp để đọc trường `uint32_t seq`, một số kiến trúc CPU sẽ bị lỗi **Unaligned Memory Access Fault** và vi phạm luật *Strict Aliasing* của C. Dùng `memcpy(&ack, buf, sizeof(ack))` chép từng byte sang biến cục bộ `ack` căn chỉnh chuẩn trên Stack là kỹ thuật an toàn tuyệt đối 100%!

4. **Logic xử lý 4 lệnh Downlink từ Gateway (Dòng 166–240):**
   - **`WSN_CMD_TELEMETRY_ACK` (`0x02`):** Kiểm tra đúng `ack.node_id == s_node_id` và con trỏ hàm `s_cbs.on_telemetry_ack != NULL` rồi gọi ngược lên `node_app`: `s_cbs.on_telemetry_ack(&ack)`.
   - **`WSN_CMD_SET_CONFIG` (`0x10`):** Chấp nhận cả lệnh gửi riêng cho Node (`cfg.node_id == s_node_id`) lẫn lệnh quảng bá cho mọi Node (`cfg.node_id == 0`), chuyển lên `s_cbs.on_set_config(&cfg)`.
   - **`WSN_CMD_PING_REQ` (`0x20`):** Phản xạ cực nhanh ngay tại tầng Zigbee! Gọi `fill_link_info_unlocked(&li)` lấy số `hops`, `parent_short`, `rssi`, `lqi` tức thời, đóng dấu `wsn_pkt_finalize(&rsp, sizeof(rsp))` (tự điền `magic`, `version`, `crc8`), bắn trả `WSN_CMD_PING_RSP` (`0x21`) kèm nguyên xi `token` và mốc thời gian `gw_tx_us_low` để Gateway trừ thời gian tính chính xác **RTT (Round-Trip Time)** tới từng micro-giây! Đồng thời nháy nhẹ LED `board_led_pulse(25)`.
   - **`WSN_CMD_IDENTIFY` (`0x30`):** Gọi `s_cbs.on_identify(&id_pkt)` để nháy LED đỏ 4 Hz trong `id_pkt.seconds` giây và gửi trả ngay gói xác nhận thực thi lệnh `WSN_CMD_CONFIG_ACK` (`0x11`, `status = 0`) về Coordinator `0x0000U`.

5. **Hàm phân phối sự kiện ZCL `zb_action_handler` (Dòng 247–259):**
   - Nhận mọi sự kiện ZCL từ lõi Zigbee (được đăng ký ở dòng 451 bằng `esp_zb_core_action_handler_register(zb_action_handler)`).
   - Bắt cả 2 mã callback `CUSTOM_CLUSTER_REQ_CB_ID` và `CUSTOM_CLUSTER_RESP_CB_ID`: ép kiểu con trỏ vô kiểu `const void *message` về `(const esp_zb_zcl_custom_cluster_command_message_t *)message` rồi giao cho `handle_custom_cluster_msg`.
   - Hỗ trợ luôn cả lệnh ZCL Identify chuẩn quốc tế (`ESP_ZB_CORE_IDENTIFY_EFFECT_CB_ID` -> nháy LED 5 giây) để tương thích với cả công cụ Zigbee tiêu chuẩn bên thứ ba!

---

### 4.4. Cụm Dòng 261–374: Hàm Hook Toàn Cục `esp_zb_app_signal_handler` — Bộ Não Điều Khiển Gia Nhập, Khôi Phục & Ngủ Light Sleep

```c
// Dòng 261–374 của node/components/node_zb/node_zb.c
void esp_zb_app_signal_handler(esp_zb_app_signal_t *signal_struct)
{
    uint32_t *p_sg_p = signal_struct->p_app_signal;
    esp_err_t err_status = signal_struct->esp_err_status;
    esp_zb_app_signal_type_t sig_type = *p_sg_p;

    switch (sig_type) {
    case ESP_ZB_ZDO_SIGNAL_SKIP_STARTUP:
        ESP_LOGI(TAG, "Zigbee stack initialized, starting BDB init");
        esp_zb_bdb_start_top_level_commissioning(ESP_ZB_BDB_MODE_INITIALIZATION);
        break;

    case ESP_ZB_BDB_SIGNAL_DEVICE_FIRST_START:
    case ESP_ZB_BDB_SIGNAL_DEVICE_REBOOT:
        if (err_status == ESP_OK) {
            esp_zb_set_tx_power(s_tx_power_dbm);
            bool fn = esp_zb_bdb_is_factory_new();
            ESP_LOGI(TAG, "Node %u (%s) boot: factory_new=%d, tx_pwr=%d dBm",
                     s_node_id, s_is_relay ? "RELAY/ZR" : "LEAF/ZED", (int)fn, (int)s_tx_power_dbm);
            if (fn) {
                s_joined = false;
                s_steering_busy = true;
                esp_zb_bdb_start_top_level_commissioning(ESP_ZB_BDB_MODE_NETWORK_STEERING);
            } else {
                s_joined = esp_zb_bdb_dev_joined();
                s_steering_busy = false;
                ESP_LOGI(TAG, "Resumed PAN=0x%04X ch=%u short=0x%04X",
                         esp_zb_get_pan_id(), esp_zb_get_current_channel(), esp_zb_get_short_address());
                board_led_pulse(120);
            }
        } else {
            s_joined = false;
            s_steering_busy = true;
            ESP_LOGW(TAG, "Reboot/rejoin failed (%s) -> retry steering in 2s", esp_err_to_name(err_status));
            esp_zb_scheduler_alarm((esp_zb_callback_t)bdb_commission_cb,
                                   ESP_ZB_BDB_MODE_NETWORK_STEERING, 2000);
        }
        break;

    case ESP_ZB_BDB_SIGNAL_STEERING:
        if (err_status == ESP_OK) {
            s_joined = true;
            s_steering_busy = false;
            node_link_info_t li;
            fill_link_info_unlocked(&li);
            ESP_LOGI(TAG, "JOINED PAN=0x%04X ch=%u short=0x%04X parent=0x%04X hops=%u rssi=%d lqi=%u",
                     li.pan_id, li.channel, li.self_short, li.parent_short,
                     li.hops, (int)li.parent_rssi, li.parent_lqi);
            board_led_pulse(250);
        } else {
            s_joined = false;
            ESP_LOGW(TAG, "Steering failed (%s), retrying in 3s...", esp_err_to_name(err_status));
            esp_zb_scheduler_alarm((esp_zb_callback_t)bdb_commission_cb,
                                   ESP_ZB_BDB_MODE_NETWORK_STEERING, 3000);
        }
        break;

    case ESP_ZB_BDB_SIGNAL_TC_REJOIN_DONE:
        if (err_status == ESP_OK) {
            s_joined = true;
            s_steering_busy = false;
            node_link_info_t li;
            fill_link_info_unlocked(&li);
            ESP_LOGI(TAG, "TC REJOIN OK -> new parent=0x%04X hops=%u", li.parent_short, li.hops);
            board_led_pulse(150);
        } else {
            s_joined = false;
            ESP_LOGW(TAG, "TC Rejoin failed (%s) -> steering in 2s", esp_err_to_name(err_status));
            esp_zb_scheduler_alarm((esp_zb_callback_t)bdb_commission_cb,
                                   ESP_ZB_BDB_MODE_NETWORK_STEERING, 2000);
        }
        break;

    case ESP_ZB_ZDO_SIGNAL_LEAVE:
        s_joined = false;
        ESP_LOGW(TAG, "Left Zigbee network -> restarting steering in 2s");
        esp_zb_scheduler_alarm((esp_zb_callback_t)bdb_commission_cb,
                               ESP_ZB_BDB_MODE_NETWORK_STEERING, 2000);
        break;

    case ESP_ZB_NWK_SIGNAL_NO_ACTIVE_LINKS_LEFT:
        ESP_LOGW(TAG, "No active router links left!");
        break;

    case ESP_ZB_ZDO_SIGNAL_DEVICE_ANNCE:
        if (s_is_relay) {
            esp_zb_zdo_signal_device_annce_params_t *da =
                (esp_zb_zdo_signal_device_annce_params_t *)esp_zb_app_signal_get_params(p_sg_p);
            if (da) {
                ESP_LOGI(TAG, "[RELAY] Child/peer announced: short=0x%04X", da->device_short_addr);
            }
        }
        break;

    case ESP_ZB_NWK_SIGNAL_PERMIT_JOIN_STATUS:
        if (err_status == ESP_OK) {
            uint8_t dur = *(uint8_t *)esp_zb_app_signal_get_params(p_sg_p);
            ESP_LOGI(TAG, "Permit-Join window: %u s", dur);
        }
        break;

#ifdef CONFIG_ZB_ZED
    case ESP_ZB_COMMON_SIGNAL_CAN_SLEEP:
        /* Put radio + MCU into Light Sleep until next Zigbee or FreeRTOS wakeup */
        esp_zb_sleep_now();
        break;
#endif

    default:
        ESP_LOGD(TAG, "ZDO signal: %s (0x%x) status=%s",
                 esp_zb_zdo_signal_to_string(sig_type), sig_type, esp_err_to_name(err_status));
        break;
    }
}
```

#### Giải thích cơ chế Hook đặc biệt, Con trỏ tín hiệu & Sơ đồ chuyển trạng thái mạng:
- **Tại sao `esp_zb_app_signal_handler` KHÔNG có từ khóa `static` và cũng không thấy truyền vào hàm `register` nào?**
  - Đây là cơ chế **Linker Symbol Hook** của ESP-Zigbee SDK! Bên trong thư viện nhị phân biên dịch sẵn `libesp_zb_api.a` của Espressif có câu lệnh gọi hàm `extern void esp_zb_app_signal_handler(esp_zb_app_signal_t *);`. Khi Linker ghép toàn bộ dự án, nó tìm đúng hàm toàn cục mang tên chính xác từng chữ `esp_zb_app_signal_handler` trong `node_zb.c` để nối vào! Nếu bạn thêm `static` vào đầu dòng 261, Linker sẽ báo lỗi *"undefined reference to `esp_zb_app_signal_handler`"* ngay!
- **Giải mã con trỏ ở Dòng 263–265 và Dòng 357:**
  - `uint32_t *p_sg_p = signal_struct->p_app_signal;`: Lấy con trỏ trỏ tới mã tín hiệu.
  - `esp_zb_app_signal_type_t sig_type = *p_sg_p;`: Giải tham chiếu `*p_sg_p` để đọc giá trị mã tín hiệu.
  - Ở Dòng 357: `uint8_t dur = *(uint8_t *)esp_zb_app_signal_get_params(p_sg_p);` — Hàm `esp_zb_app_signal_get_params` trả về con trỏ vô kiểu `void *` trỏ tới tham số đính kèm tín hiệu; ta ép kiểu sang con trỏ 1 byte `(uint8_t *)` rồi dùng dấu `*` ở đầu để đọc số giây mở mạng `dur`!

```mermaid
stateDiagram-v2
    [*] --> SKIP_STARTUP: esp_zb_start(false)
    SKIP_STARTUP --> BDB_INIT: esp_zb_bdb_start_top_level_commissioning(INITIALIZATION)
    BDB_INIT --> FACTORY_NEW: FIRST_START / REBOOT (factory_new == true)
    BDB_INIT --> RESUMED_JOINED: REBOOT (factory_new == false & err == ESP_OK)<br/>Khôi phục PAN, Channel, ShortAddr từ phân vùng zb_storage!
    BDB_INIT --> RETRY_STEER: REBOOT err != ESP_OK (Mất cha cũ)
    FACTORY_NEW --> STEERING: Bắt đầu NETWORK_STEERING (Quét kênh tìm Permit-Join)
    RETRY_STEER --> STEERING: Hẹn esp_zb_scheduler_alarm sau 2s..3s
    STEERING --> RETRY_STEER: err != ESP_OK (Gateway chưa mở Permit-Join)
    STEERING --> JOINED_ACTIVE: err == ESP_OK (s_joined = true, nháy LED 250ms)
    RESUMED_JOINED --> JOINED_ACTIVE: s_joined = true, nháy LED 120ms
    JOINED_ACTIVE --> TC_REJOIN: Rớt cha / Relay tắt nguồn -> Trust Center Rejoin
    TC_REJOIN --> JOINED_ACTIVE: err == ESP_OK (Tìm được cha mới!)
    TC_REJOIN --> RETRY_STEER: err != ESP_OK -> Quét Steering lại sau 2s
    JOINED_ACTIVE --> RETRY_STEER: Nhận lệnh ZDO_SIGNAL_LEAVE
    JOINED_ACTIVE --> LIGHT_SLEEP: [Chỉ Leaf ZED] CAN_SLEEP -> esp_zb_sleep_now()
    LIGHT_SLEEP --> JOINED_ACTIVE: Hết giờ Timer / GPIO9 BOOT / GPIO12 ALERT đánh thức
```

- **Điểm sáng thực tiễn ở Dòng 362–367 (`#ifdef CONFIG_ZB_ZED` -> `ESP_ZB_COMMON_SIGNAL_CAN_SLEEP`):**
  - Bất cứ khi nào cả Zigbee Radio không bận phát/thu và các task FreeRTOS khác (như `wsn_node_app`) cũng đang nằm ngủ chờ `xEventGroupWaitBits` / `vTaskDelay`, Stack phát ra tín hiệu `ESP_ZB_COMMON_SIGNAL_CAN_SLEEP`. Chỉ với một lệnh **`esp_zb_sleep_now()`**, toàn bộ Modem 802.15.4 + Flash + CPU của Node Leaf lập tức chìm vào giấc ngủ **Light Sleep**, tự động thức dậy đúng mili-giây hẹn tiếp theo!

---

### 4.5. Cụm Dòng 376–461: Cấu Hình Quản Lý Nguồn `power_save_init` & Xây Dựng Endpoint 10 Trong `zigbee_main_task`

```c
// Dòng 376–461 của node/components/node_zb/node_zb.c
static esp_err_t power_save_init(void)
{
#if defined(CONFIG_PM_ENABLE) && defined(CONFIG_ZB_ZED)
    esp_pm_config_t pm_cfg = {
        .max_freq_mhz = CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ,
        .min_freq_mhz = CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ,
#if CONFIG_FREERTOS_USE_TICKLESS_IDLE
        .light_sleep_enable = true,
#endif
    };
    ESP_RETURN_ON_ERROR(esp_pm_configure(&pm_cfg), TAG, "esp_pm_configure failed");
    ESP_LOGI(TAG, "Sleepy End Device Light-Sleep PM enabled");
#endif
    return ESP_OK;
}

static void zigbee_main_task(void *arg)
{
    (void)arg;
    esp_zb_cfg_t zb_nwk_cfg;
    memset(&zb_nwk_cfg, 0, sizeof(zb_nwk_cfg));

#ifdef CONFIG_ZB_ZED
    /* Leaf Sleepy End Device (RFD, rx_on_when_idle = false) */
    zb_nwk_cfg.esp_zb_role = ESP_ZB_DEVICE_TYPE_ED;
    zb_nwk_cfg.install_code_policy = false;
    zb_nwk_cfg.nwk_cfg.zed_cfg.ed_timeout = ESP_ZB_ED_AGING_TIMEOUT_16MIN;
    /* Poll parent every 3000 ms while awake/associated so downlink commands arrive promptly */
    zb_nwk_cfg.nwk_cfg.zed_cfg.keep_alive = 3000;
    esp_zb_sleep_enable(true);
    esp_zb_sleep_set_threshold(40);
#else
    /* Relay Router (FFD, rx_on_when_idle = true, multi-hop packet forwarding) */
    zb_nwk_cfg.esp_zb_role = ESP_ZB_DEVICE_TYPE_ROUTER;
    zb_nwk_cfg.install_code_policy = false;
    zb_nwk_cfg.nwk_cfg.zczr_cfg.max_children = 16;
#endif

    esp_zb_init(&zb_nwk_cfg);

#ifndef CONFIG_ZB_ZED
    /* Faster link-status exchange (10 s) so Relay failure & LQI cost updates react faster (Test T6) */
    esp_zb_nwk_set_link_status_period(10);
#endif

    /* Build Endpoint 10: Standard HA Temperature Sensor + Custom WSN Cluster (0xFF10) */
    esp_zb_temperature_sensor_cfg_t temp_cfg = ESP_ZB_DEFAULT_TEMPERATURE_SENSOR_CONFIG();
    temp_cfg.temp_meas_cfg.min_value = -4000;  /* -40.00 C */
    temp_cfg.temp_meas_cfg.max_value = 12500;  /* +125.00 C */
    temp_cfg.temp_meas_cfg.measured_value = 2500;

    esp_zb_cluster_list_t *cluster_list = esp_zb_temperature_sensor_clusters_create(&temp_cfg);
    esp_zb_attribute_list_t *basic_cluster =
        esp_zb_cluster_list_get_cluster(cluster_list, ESP_ZB_ZCL_CLUSTER_ID_BASIC, ESP_ZB_ZCL_CLUSTER_SERVER_ROLE);
    if (basic_cluster) {
        esp_zb_basic_cluster_add_attr(basic_cluster, ESP_ZB_ZCL_ATTR_BASIC_MANUFACTURER_NAME_ID, s_manuf_name);
        esp_zb_basic_cluster_add_attr(basic_cluster, ESP_ZB_ZCL_ATTR_BASIC_MODEL_IDENTIFIER_ID, s_model_id);
    }

    esp_zb_attribute_list_t *wsn_srv = esp_zb_zcl_attr_list_create(WSN_ZB_CLUSTER_ID);
    ESP_ERROR_CHECK(esp_zb_cluster_list_add_custom_cluster(cluster_list, wsn_srv, ESP_ZB_ZCL_CLUSTER_SERVER_ROLE));

    esp_zb_attribute_list_t *wsn_cli = esp_zb_zcl_attr_list_create(WSN_ZB_CLUSTER_ID);
    ESP_ERROR_CHECK(esp_zb_cluster_list_add_custom_cluster(cluster_list, wsn_cli, ESP_ZB_ZCL_CLUSTER_CLIENT_ROLE));

    esp_zb_ep_list_t *ep_list = esp_zb_ep_list_create();
    esp_zb_endpoint_config_t ep_cfg = {
        .endpoint = WSN_ZB_ENDPOINT,
        .app_profile_id = ESP_ZB_AF_HA_PROFILE_ID,
        .app_device_id = ESP_ZB_HA_TEMPERATURE_SENSOR_DEVICE_ID,
        .app_device_version = 1,
    };
    ESP_ERROR_CHECK(esp_zb_ep_list_add_ep(ep_list, cluster_list, ep_cfg));
    ESP_ERROR_CHECK(esp_zb_device_register(ep_list));

    esp_zb_core_action_handler_register(zb_action_handler);

    uint32_t primary_mask = (s_primary_channel >= 11 && s_primary_channel <= 26)
                                ? (1UL << s_primary_channel)
                                : ESP_ZB_TRANSCEIVER_ALL_CHANNELS_MASK;
    ESP_ERROR_CHECK(esp_zb_set_primary_network_channel_set(primary_mask));
    ESP_ERROR_CHECK(esp_zb_set_secondary_network_channel_set(ESP_ZB_TRANSCEIVER_ALL_CHANNELS_MASK));

    ESP_ERROR_CHECK(esp_zb_start(false));
    esp_zb_stack_main_loop();
}
```

#### Giải thích chi tiết từng khối cấu hình Zigbee:
1. **`power_save_init()` (Dòng 376–390):** Chỉ kích hoạt khi biên dịch cho **Node Leaf ZED** (`CONFIG_PM_ENABLE` && `CONFIG_ZB_ZED`). Bật `.light_sleep_enable = true` kết hợp `CONFIG_FREERTOS_USE_TICKLESS_IDLE`: khi FreeRTOS rơi vào `IDLE` task đủ lâu, PMU tự tắt xung nhịp CPU và phối hợp với `esp_zb_sleep_now()`.
2. **Phân nhánh vai trò trong `zigbee_main_task` (Dòng 398–419):**
   - **Nhánh `#ifdef CONFIG_ZB_ZED` (Leaf Node 3, 4, 5):**
     - `esp_zb_role = ESP_ZB_DEVICE_TYPE_ED`.
     - `ed_timeout = ESP_ZB_ED_AGING_TIMEOUT_16MIN`: Báo với nút Cha (Relay/Gateway) giữ bảng con trong 16 phút không xóa nếu Leaf ngủ sâu.
     - `keep_alive = 3000`: Vì Leaf tắt bộ thu radio khi ngủ, Gateway/Relay không thể bắn thẳng gói lệnh xuống Leaf bất cứ lúc nào mà phải **cất gói lệnh vào hàng đợi đệm (Indirect Transmission Queue)** của nút Cha. Cứ mỗi `3000 ms`, Leaf thức dậy vài mili-giây gửi khung **MAC Data Request (Poll)** hỏi Cha *"Có thư cho con không?"* để kéo lệnh `SET_CONFIG` / `PING_REQ` / `IDENTIFY` về kịp thời!
     - `esp_zb_sleep_enable(true)` và `esp_zb_sleep_set_threshold(40)`: Chỉ vào Light Sleep khi khoảng rảnh tiếp theo dài hơn `40 ms` (tránh tốn năng lượng bật/tắt radio cho những khoảng rảnh quá ngắn vài ms).
   - **Nhánh `#else` (Relay Router Node 1, 2):**
     - `esp_zb_role = ESP_ZB_DEVICE_TYPE_ROUTER`, nhận tối đa `max_children = 16` nút con.
     - `esp_zb_nwk_set_link_status_period(10)` (Dòng 418): Chuẩn Zigbee mặc định gửi bản tin Link-Status mỗi 15 giây; rút xuống `10 giây` giúp mạng phát hiện một Relay bị rút điện (Test T6) và cập nhật chi phí đường truyền LQI nhanh hơn 33%!
3. **Cấu trúc phân cấp dữ liệu ZCL trên Endpoint 10 (Dòng 422–449):**
   - Trong Zigbee: **1 Device** chứa danh sách **Endpoints (`ep_list`)** -> **Endpoint 10 (`WSN_ZB_ENDPOINT`)** chứa danh sách **Clusters (`cluster_list`)** -> mỗi **Cluster** chứa danh sách **Attributes (`attribute_list`)** và xử lý các **Commands**:
     - Tạo bộ Cluster chuẩn của Cảm biến Nhiệt độ Home Automation (`esp_zb_temperature_sensor_clusters_create`): gồm **Basic (`0x0000`)**, **Identify (`0x0003`)**, và **Temperature Measurement (`0x0402`)** với dải đo `-4000..+12500` (`-40.00..+125.00 °C`).
     - Gắn tên hãng `s_manuf_name` (`HUST_WSN1`) và mã model `s_model_id` (`ESP32H2_MCP`) vào Cluster Basic.
     - Gắn thêm **Custom Cluster `0xFF10` (`WSN_ZB_CLUSTER_ID`) ở cả 2 vai trò `SERVER_ROLE` và `CLIENT_ROLE`** (Dòng 435–439) để truyền/nhận song công mọi bản tin hai chiều (`TO_SRV` và `TO_CLI`) không bị tầng lọc ZCL từ chối!
4. **Mặt nạ kênh tần số 32-bit & Vòng lặp vĩnh viễn (Dòng 453–460):**
   - `1UL << s_primary_channel` (với kênh `25` -> bit số 25 được bật = `0x02000000`): Khi quét mạng lần đầu, Node quét ưu tiên đúng kênh `25` trước tiên nên bắt được mạng chỉ trong **vài trăm mili-giây**! Nếu kênh 25 không thấy mạng, tập kênh phụ `secondary_network_channel_set` (`ALL_CHANNELS_MASK`, bit 11..26) vẫn cho phép tìm trên mọi kênh 802.15.4 khác.
   - `esp_zb_start(false)`: Tham số `autostart = false` để quyền điều khiển quy trình BDB nằm trọn vẹn trong `esp_zb_app_signal_handler` (bắt đầu từ `SKIP_STARTUP`).
   - `esp_zb_stack_main_loop()`: Vòng lặp vô tận chạy máy trạng thái MAC/NWK/APS/ZCL của Zigbee (hàm này không bao giờ `return`).

---

### 4.6. Cụm Dòng 463–583: Tám Hàm API Công Khai An Toàn Đa Luồng (`esp_zb_lock_acquire`)

```c
// Dòng 463–583 của node/components/node_zb/node_zb.c
esp_err_t node_zb_start(uint8_t node_id, bool is_relay, int8_t tx_power_dbm,
                        uint8_t primary_channel, const node_zb_callbacks_t *cbs)
{
    s_node_id = node_id;
    s_is_relay = is_relay;
    s_tx_power_dbm = tx_power_dbm;
    s_primary_channel = primary_channel;
    if (cbs) {
        s_cbs = *cbs;
    }

    ESP_RETURN_ON_ERROR(power_save_init(), TAG, "PM init failed");

    esp_zb_platform_config_t platform_cfg = {
        .radio_config = { .radio_mode = ZB_RADIO_MODE_NATIVE },
        .host_config  = { .host_connection_mode = ZB_HOST_CONNECTION_MODE_NONE },
    };
    ESP_RETURN_ON_ERROR(esp_zb_platform_config(&platform_cfg), TAG, "platform_config failed");

    BaseType_t ok = xTaskCreate(zigbee_main_task, "zb_main", 6144, NULL, 6, NULL);
    return (ok == pdPASS) ? ESP_OK : ESP_ERR_NO_MEM;
}

bool node_zb_is_joined(void)
{
    return s_joined;
}

void node_zb_get_link_info(node_link_info_t *out)
{
    if (!out) {
        return;
    }
    if (esp_zb_lock_acquire(pdMS_TO_TICKS(500))) {
        fill_link_info_unlocked(out);
        esp_zb_lock_release();
    } else {
        memset(out, 0, sizeof(*out));
    }
}

esp_err_t node_zb_send_telemetry(const wsn_telemetry_pkt_t *pkt)
{
    ESP_RETURN_ON_FALSE(pkt != NULL, ESP_ERR_INVALID_ARG, TAG, "null pkt");
    if (!s_joined) {
        return ESP_ERR_INVALID_STATE;
    }
    if (!esp_zb_lock_acquire(pdMS_TO_TICKS(1000))) {
        return ESP_ERR_TIMEOUT;
    }

    /* Keep standard ZCL Temperature Measurement (0x0402) attribute synchronized */
    int16_t zcl_temp = pkt->temp_c100;
    esp_zb_zcl_set_attribute_val(WSN_ZB_ENDPOINT,
                                 ESP_ZB_ZCL_CLUSTER_ID_TEMP_MEASUREMENT,
                                 ESP_ZB_ZCL_CLUSTER_SERVER_ROLE,
                                 ESP_ZB_ZCL_ATTR_TEMP_MEASUREMENT_VALUE_ID,
                                 &zcl_temp, false);

    send_custom_cmd_unlocked(0x0000U, WSN_ZB_ENDPOINT, WSN_CMD_TELEMETRY,
                             ESP_ZB_ZCL_CMD_DIRECTION_TO_SRV, pkt, sizeof(*pkt));
    esp_zb_lock_release();
    return ESP_OK;
}

esp_err_t node_zb_send_cmd_ack(uint32_t cmd_id, uint8_t node_id, uint8_t status)
{
    if (!s_joined) {
        return ESP_ERR_INVALID_STATE;
    }
    wsn_cmd_ack_pkt_t ack = {
        .cmd_id = cmd_id,
        .node_id = node_id,
        .status = status,
    };
    wsn_pkt_finalize(&ack, sizeof(ack));

    if (!esp_zb_lock_acquire(pdMS_TO_TICKS(1000))) {
        return ESP_ERR_TIMEOUT;
    }
    send_custom_cmd_unlocked(0x0000U, WSN_ZB_ENDPOINT, WSN_CMD_CONFIG_ACK,
                             ESP_ZB_ZCL_CMD_DIRECTION_TO_CLI, &ack, sizeof(ack));
    esp_zb_lock_release();
    return ESP_OK;
}

esp_err_t node_zb_open_local_permit_join(uint8_t duration_s)
{
    if (!s_is_relay || !s_joined) {
        return ESP_ERR_INVALID_STATE;
    }
    if (!esp_zb_lock_acquire(pdMS_TO_TICKS(1000))) {
        return ESP_ERR_TIMEOUT;
    }
    esp_err_t err = esp_zb_bdb_open_network(duration_s);
    esp_zb_lock_release();
    ESP_LOGI(TAG, "[RELAY] Local permit-join opened for %u s (err=%s)", duration_s, esp_err_to_name(err));
    return err;
}

void node_zb_request_rejoin(void)
{
    if (s_steering_busy) {
        return;
    }
    if (esp_zb_lock_acquire(pdMS_TO_TICKS(500))) {
        s_steering_busy = true;
        ESP_LOGW(TAG, "Triggering BDB steering/rejoin after consecutive link failures...");
        esp_zb_bdb_start_top_level_commissioning(ESP_ZB_BDB_MODE_NETWORK_STEERING);
        esp_zb_lock_release();
    }
}

void node_zb_factory_reset(void)
{
    ESP_LOGW(TAG, "Performing Zigbee factory reset!");
    if (esp_zb_lock_acquire(pdMS_TO_TICKS(1000))) {
        esp_zb_factory_reset();
        esp_zb_lock_release();
    }
}
```

#### Giải thích từng hàm công khai:
1. **`node_zb_start` (Dòng 463–484):**
   - Sao chép cấu hình và bảng 3 con trỏ hàm `if (cbs) { s_cbs = *cbs; }`.
   - Gọi `power_save_init()` và `esp_zb_platform_config(&platform_cfg)` với `ZB_RADIO_MODE_NATIVE` (dùng bộ thu phát IEEE 802.15.4 tích hợp sẵn bên trong silicon ESP32-H2, không cần chip radio rời bên ngoài).
   - **`xTaskCreate(zigbee_main_task, "zb_main", 6144, NULL, 6, NULL)`**: Tạo tiến trình FreeRTOS tên `"zb_main"`, cấp **`6144` byte Stack** (trên ESP-IDF, kích thước Stack trong `xTaskCreate` tính bằng **byte**, không phải word 4-byte như FreeRTOS gốc!), tham số `arg = NULL`, **mức ưu tiên `6`** (cao hơn mức `5` của `wsn_node_app` để khung tin vô tuyến luôn được xử lý kịp thời hạn MAC/NWK!), không cần lưu handle task (`NULL`). Kiểm tra `ok == pdPASS` trả về `ESP_OK` hoặc `ESP_ERR_NO_MEM` (hết Heap RAM).
2. **`node_zb_is_joined` (Dòng 486–489):** Đọc trực tiếp biến `volatile bool s_joined` trong 1 chu kỳ lệnh nguyên tử mà không cần tốn thời gian xin khóa.
3. **`node_zb_get_link_info` (Dòng 491–502):** Xin khóa `esp_zb_lock_acquire(pdMS_TO_TICKS(500))` tối đa `500 ms` -> gọi `fill_link_info_unlocked(out)` -> nhả khóa `esp_zb_lock_release()`. Nếu hết 500 ms không lấy được khóa thì xóa sạch `out` về 0 (`joined = false`) an toàn.
4. **`node_zb_send_telemetry` (Dòng 504–526):**
   - Xin khóa tối đa `1000 ms`.
   - **Đồng bộ hóa chuẩn công nghiệp kép (Dòng 515–520):** Ngoài việc bắn gói tin nén 39 byte hiệu năng cao của đồ án qua Custom Cluster `0xFF10` (`WSN_CMD_TELEMETRY`), hàm còn gọi `esp_zb_zcl_set_attribute_val(...)` cập nhật thuộc tính `MeasuredValue` của Cluster chuẩn **ZCL Temperature Measurement (`0x0402`)** (theo chuẩn ZCL, `MeasuredValue` cũng dùng đơn vị `0.01 °C` y hệt `pkt->temp_c100`!). Nhờ vậy nếu dùng sniffer Wireshark hoặc Home Assistant / Zigbee2MQTT đọc thuộc tính chuẩn, Node vẫn trả lời đúng nhiệt độ thực!
5. **`node_zb_send_cmd_ack` (Dòng 528–547):** Đóng gói struct 9 byte `wsn_cmd_ack_pkt_t`, tính CRC-8 bằng `wsn_pkt_finalize`, xin khóa Zigbee và gửi `WSN_CMD_CONFIG_ACK` về Coordinator `0x0000U`.
6. **`node_zb_open_local_permit_join` (Dòng 549–561):** Chỉ chạy trên Relay Router (`s_is_relay && s_joined`). Khi bấm ngắn nút BOOT trên Relay (trong lúc Coordinator đang đóng Permit-Join), lệnh `esp_zb_bdb_open_network(duration_s)` mở cửa kết nạp **chỉ tại Relay này** trong `180 giây`, giúp sinh viên dễ dàng demo ép Node Leaf 3, 4, 5 bám vào Relay 1 hoặc Relay 2 tạo mạng **2-hop thực tế ngay trên một mặt bàn thí nghiệm** (Bài kiểm thử T3)!
7. **`node_zb_request_rejoin` (Dòng 563–574):** Dùng cờ `s_steering_busy` chống gọi chồng chéo, xin khóa và kích hoạt lại `NETWORK_STEERING` khi tầng ứng dụng phát hiện mất liên tiếp 2 gói không có ACK (Bài kiểm thử T6: rút điện Relay đang gánh Leaf -> Leaf chủ động quét tìm Relay khác hoặc nối thẳng về Gateway!).
8. **`node_zb_factory_reset` (Dòng 576–583):** Xin khóa và gọi `esp_zb_factory_reset()` — xóa sạch thông tin mạng PAN/khóa bảo mật lưu trong phân vùng `zb_storage` rồi tự động khởi động lại chip về trạng thái mới xuất xưởng (`factory_new = true`), sẵn sàng gia nhập một mạng Gateway mới khi giữ nút BOOT 3 giây!

---

## 5. Tổng Kết Kiến Thức C Nhúng & Zigbee Rút Ra Từ Bài 04

| Khái niệm trong code | Ý nghĩa cốt lõi cho người mới học |
| :--- | :--- |
| `volatile bool s_joined` | Bắt buộc dùng `volatile` cho biến chia sẻ giữa task Zigbee và task Ứng dụng để ngăn trình biên dịch đọc giá trị cũ cache trong thanh ghi CPU. |
| `"\x09""HUST_WSN1"` | Chuỗi Pascal chuẩn ZCL (byte 0 chứa độ dài chuỗi) kết hợp tách nháy kép C để ngăn lỗi nuốt ký tự hex tiếp theo. |
| `msg->info.src_address.u.short_addr` | Đọc biểu thức lồng nhau: `->` cho con trỏ `msg`, `.` cho các `struct` con và `union u` dùng chung bộ nhớ cho địa chỉ 16-bit / 64-bit. |
| `esp_zb_lock_acquire` vs `_unlocked` | Mọi hàm gọi từ task ngoài vào Zigbee Stack phải bọc khóa Mutex; mọi hàm gọi từ bên trong callback của Stack đã giữ khóa sẵn nên phải dùng bản `_unlocked`. |
| `Routing Table` + `Neighbor Table` | ZED tìm cha trực tiếp qua `RELATIONSHIP_PARENT`; Router kết hợp tra `next_hop` về `0x0000` trong bảng định tuyến với bảng láng giềng để lấy `hops`, `RSSI`, `LQI`. |
| `keep_alive = 3000` + `esp_zb_sleep_now()` | Cốt lõi của Sleepy End Device: ngủ Light Sleep tắt cả CPU lẫn Radio, định kỳ poll nút Cha nhận lệnh downlink và thức dậy theo lịch FreeRTOS/GPIO. |
