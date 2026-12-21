# Bài 01: Giải Thích Từng Dòng Code `main.c`, `gw_time` (Đồng Hồ UTC) & `gw_wifi` (Wi-Fi 6 + Trọng Tài Chung Sống Sóng RF Coexistence)

Chào bạn! Chào mừng bạn bước vào phần phân tích chuyên sâu **100% từng dòng mã nguồn** của **Gateway trung tâm dùng vi điều khiển `ESP32-C6`** trong hệ thống mạng cảm biến không dây Zigbee đo nhiệt độ (`wsn-zigbee-temp`).

Nếu các Node cảm biến dùng chip `ESP32-H2` (chỉ có radio IEEE 802.15.4 / Zigbee, không có Wi-Fi để tối ưu năng lượng), thì **Gateway** bắt buộc phải dùng chip **`ESP32-C6`** vì con chip này sở hữu đồng thời **2 bộ thu phát sóng vô tuyến 2.4 GHz trên cùng một đế silicon**:
1. **IEEE 802.15.4 Radio**: Đóng vai trò **Zigbee 3.0 Coordinator** (địa chỉ mạng `0x0000`) tạo mạng PAN và thu thập dữ liệu nhiệt độ từ các Node Relay/Leaf.
2. **Wi-Fi 6 (IEEE 802.11ax) Radio**: Kết nối vào Access Point của phòng thí nghiệm để đẩy dữ liệu JSON lên máy chủ FastAPI và kéo lệnh điều khiển xuống.

Trong Bài 01 này, chúng ta sẽ mổ xẻ **từng dòng code từ dòng 1 đến dòng cuối cùng** của 3 phần nền móng khởi động Gateway:
1. **Chương trình chính & Nút bấm vật lý**: `gateway/main/CMakeLists.txt`, `gateway/main/Kconfig.projbuild` và `gateway/main/main.c` (92 dòng).
2. **Module quản lý thời gian thực 3 tầng**: `gw_time/CMakeLists.txt` (5 dòng), `gw_time.h` (33 dòng), `gw_time.c` (62 dòng).
3. **Module kết nối Wi-Fi STA & Chia khe thời gian ăng-ten (RF Coexistence)**: `gw_wifi/CMakeLists.txt` (5 dòng), `gw_wifi.h` (29 dòng), `gw_wifi.c` (86 dòng).

---

## Tổng Quan Kiến Trúc Khởi Động & Sơ Đồ Luồng Dữ Liệu / Con Trỏ

Trước khi đi vào từng dòng lệnh C, hãy nhìn bức tranh tổng thể khi bạn cấp nguồn USB 5V cho mạch `ESP32-C6` Gateway:

```mermaid
flowchart TD
    BOOT["Cấp nguồn ESP32-C6\nROM Bootloader -> FreeRTOS gọi app_main()"] --> NVS["1. nvs_flash_init()\nKhởi tạo bộ nhớ Flash không bay hơi NVS"]
    NVS --> REG["2. gw_registry_init()\nTạo Mutex + Xóa bảng 16 Node + In [CSV_HEADER]"]
    REG --> WIFI["3. gw_wifi_start(SSID, PASS)\nBật Wi-Fi STA + Bật esp_coex_wifi_i154_enable()"]
    WIFI --> ZB["4. gw_zb_start(Ch 25, 10dBm, 180s)\nTạo task 'zb_coord' chạy Zigbee 3.0 Coordinator"]
    ZB --> UPLINK["5. gw_uplink_start(&ucfg)\nTạo task 'gw_uplink' đồng bộ HTTP JSON mỗi 5s"]
    UPLINK --> BTN["6. xTaskCreate(gw_button_monitor_task)\nTạo task 'gw_btn' quét nút BOOT GPIO9 mỗi 80ms"]

    WIFI -. "Đăng ký con trỏ hàm Callback\n&wifi_event_handler" .-> EVLOOP["ESP Default Event Loop Task"]
    EVLOOP -- "IP_EVENT_STA_GOT_IP\n(void *data -> ip_event_got_ip_t *ev)" --> SNTP["gw_time_start_sntp()\nĐồng bộ giờ UTC từ pool.ntp.org"]
    UPLINK -- "HTTP 200 OK trả về server_epoch_ms" --> SRVTIME["gw_time_sync_from_server(int64_t)\nsettimeofday(&tv, NULL) kỷ luật giờ LAN không cần Internet"]
```

---

## Phần 0: Nhìn Nhanh Các File Cấu Hình Gốc Của Project `gateway/`

Khi đọc `main.c`, bạn sẽ thấy các hằng số bắt đầu bằng `CONFIG_WSN_...` (như `CONFIG_WSN_GW_ID`, `CONFIG_WSN_WIFI_SSID`) và `CONFIG_ESP_COEX_SW_COEXIST_ENABLE`. Các hằng số này được hệ thống build ESP-IDF tự động sinh ra vào file `sdkconfig.h` dựa trên các file cấu hình dưới đây:

### 0.1. `gateway/CMakeLists.txt` (Dòng 1–9) & `gateway/partitions.csv` (Dòng 1–6) & `gateway/sdkconfig.defaults` (Dòng 1–19)

```cmake
# gateway/CMakeLists.txt (Dòng 1-9)
cmake_minimum_required(VERSION 3.16)

set(EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../components"
    "${CMAKE_CURRENT_LIST_DIR}/components"
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(wsn_zigbee_gateway)
```
- `EXTRA_COMPONENT_DIRS` chỉ cho CMake biết nơi tìm cả thư mục component dùng chung (`../components` chứa `wsn_proto`, `wsn_backoff`) lẫn thư mục component riêng của Gateway (`./components` chứa `gw_time`, `gw_wifi`, `gw_registry`, `gw_zb`, `gw_cmd`, `gw_uplink`).
- Trong `gateway/partitions.csv` (dòng 1–6), ngoài phân vùng `nvs` (`24 KB`), `phy_init` (`4 KB`) và `factory` (`1900 KB` chứa code chương trình), bảng phân vùng Flash 4MB còn khai báo thêm 2 phân vùng bắt buộc cho thư viện Zigbee ZBOSS của Espressif:
  - `zb_storage` (`16 KB`): Lưu khóa bảo mật mạng Zigbee (Network Key), PAN ID, kênh sóng, danh sách thiết bị con (Child Table) để khi mất điện bật lại mạng Zigbee không bị mất!
  - `zb_fct` (`1 KB`): Phân vùng Factory dữ liệu hiệu chuẩn Zigbee.
- Trong `gateway/sdkconfig.defaults` (dòng 1–19), 4 dòng cấu hình phần cứng quan trọng nhất là:
  - `CONFIG_IDF_TARGET="esp32c6"`: Chọn đích biên dịch kiến trúc RISC-V 32-bit của chip `ESP32-C6`.
  - `CONFIG_ZB_ENABLED=y`, `CONFIG_ZB_ZCZR=y`, `CONFIG_ZB_RADIO_NATIVE=y`: Bật stack Zigbee với thư viện đầy đủ tính năng **ZCZR** (*Zigbee Coordinator / Zigbee Router*) chạy trực tiếp trên radio 802.15.4 nội tại (Native) của `ESP32-C6`.
  - `CONFIG_ESP_COEX_SW_COEXIST_ENABLE=y`: Bật bộ **Trọng tài chia sẻ sóng RF bằng phần mềm (Software RF Coexistence)** để Wi-Fi và Zigbee không "giẫm chân" làm hỏng gói tin của nhau trên cùng 1 ăng-ten 2.4 GHz.

### 0.2. `gateway/main/CMakeLists.txt` (Dòng 1–5) & `gateway/main/Kconfig.projbuild` (Dòng 1–55)

```cmake
# gateway/main/CMakeLists.txt (Dòng 1-5)
idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES nvs_flash esp_driver_gpio freertos esp_timer gw_wifi gw_time gw_registry gw_zb gw_uplink
)
```
- Hàm `idf_component_register` đăng ký component chính `main` với file nguồn duy nhất `"main.c"`, thư mục header `"."`, và danh sách `REQUIRES` khai báo rõ các thư viện ESP-IDF (`nvs_flash`, `esp_driver_gpio`, `freertos`, `esp_timer`) cùng 5 module tự viết của Gateway để trình biên dịch tự động nối đường dẫn `#include` và liên kết thư viện (linker).
- File `gateway/main/Kconfig.projbuild` (dòng 1–55) định nghĩa menu cấu hình (`idf.py menuconfig`) mang tên `"WSN Zigbee-WiFi Gateway Configuration (EE4552)"`. Mọi mục `config XYZ` trong Kconfig khi biên dịch sẽ được tự động thêm tiền tố `CONFIG_` thành macro C:
  - `CONFIG_WSN_GW_ID` (mặc định `"GW-C6-01"`),
  - `CONFIG_WSN_WIFI_SSID` (`"HUST_WSN_LAB"`), `CONFIG_WSN_WIFI_PASSWORD` (`"12345678"`),
  - `CONFIG_WSN_SERVER_SYNC_URL` (`"http://192.168.1.100:8000/api/v1/gateway/sync"`),
  - `CONFIG_WSN_GATEWAY_API_KEY` (`"wsn-zigbee-gw-secret-key-2026"`),
  - `CONFIG_WSN_GW_SYNC_PERIOD_MS` (`5000` ms),
  - `CONFIG_WSN_ZB_CHANNEL` (`25` — tần số `2475 MHz`, nằm ngoài rìa kênh Wi-Fi 1/6 và cách xa trung tâm kênh 11 để giảm nhiễu chéo!),
  - `CONFIG_WSN_ZB_TX_POWER_DBM` (`10` dBm), `CONFIG_WSN_BOOT_PERMIT_JOIN_S` (`180` giây), `CONFIG_WSN_GW_BTN_GPIO` (`9` — nút BOOT trên kit `ESP32-C6-DevKitC-1`).

---

## Phần 1: Giải Thích Từng Dòng `gateway/main/main.c` (Dòng 1–92)

### 1.1. Cụm dòng 1–14: Khai báo thư viện (`#include`) và nhãn ghi log (`TAG`)

```c
1: #include "driver/gpio.h"
2: #include "esp_err.h"
3: #include "esp_log.h"
4: #include "esp_timer.h"
5: #include "freertos/FreeRTOS.h"
6: #include "freertos/task.h"
7: #include "gw_registry.h"
8: #include "gw_uplink.h"
9: #include "gw_wifi.h"
10: #include "gw_zb.h"
11: #include "nvs_flash.h"
12: 
13: static const char *TAG = "wsn_gw_main";
14: 
```

**Giải thích từng dòng cho người mới học C:**
- **Dòng 1 (`"driver/gpio.h"`)**: Thư viện điều khiển chân vào/ra số (General Purpose Input/Output) của ESP-IDF — dùng để cấu hình và đọc trạng thái nút bấm vật lý `BOOT` (GPIO 9).
- **Dòng 2 (`"esp_err.h"`)**: Định nghĩa kiểu mã lỗi `esp_err_t` (bản chất là `int`, trong đó `ESP_OK = 0` là thành công, các số khác 0 là mã lỗi) và macro kiểm tra lỗi `ESP_ERROR_CHECK(...)`.
- **Dòng 3 (`"esp_log.h"`)**: Cung cấp các macro in thông báo ra cổng USB Serial có màu sắc và nhãn thời gian: `ESP_LOGI` (Info - màu xanh lá), `ESP_LOGW` (Warning - màu vàng), `ESP_LOGE` (Error - màu đỏ).
- **Dòng 4 (`"esp_timer.h"`)**: Bộ đếm thời gian phần cứng độ phân giải cao (64-bit micro-giây) với hàm `esp_timer_get_time()`.
- **Dòng 5–6 (`"freertos/FreeRTOS.h"`, `"freertos/task.h"`)**: Hệ điều hành thời gian thực FreeRTOS — cho phép một con chip chạy song song nhiều "tiến trình nhẹ" gọi là **Task** (`xTaskCreate`, `vTaskDelay`). Lưu ý trong ESP-IDF, `FreeRTOS.h` luôn phải được `#include` đứng trước `task.h` hoặc `semphr.h`.
- **Dòng 7–10**: Lần lượt nạp giao diện (`.h`) của 4 module thành phần của Gateway: sổ đăng ký trung tâm (`gw_registry.h`), đồng bộ HTTP (`gw_uplink.h`), kết nối Wi-Fi (`gw_wifi.h`), và điều phối Zigbee (`gw_zb.h`).
- **Dòng 11 (`"nvs_flash.h"`)**: Thư viện quản lý bộ nhớ **NVS** (*Non-Volatile Storage* — vùng nhớ lưu trữ dạng khóa-giá trị trong Flash, nơi driver Wi-Fi lưu dữ liệu hiệu chuẩn RF PHY).
- **Dòng 13 (`static const char *TAG = "wsn_gw_main";`)**:
  - `char *TAG`: Biến con trỏ kiểu ký tự, trỏ tới địa chỉ ký tự đầu tiên `'w'` của chuỗi hằng `"wsn_gw_main"` nằm trong bộ nhớ Flash (vùng `.rodata` chỉ đọc).
  - `const`: Báo cho trình biên dịch rằng nội dung các ký tự mà `TAG` trỏ tới là **bất biến (chỉ đọc)**, không ai được phép sửa `TAG[0] = 'X'`.
  - `static` (ở ngoài mọi hàm — gọi là **phạm vi tệp / file-scope**): Giới hạn tầm nhìn (internal linkage) của biến `TAG` **chỉ tồn tại bên trong riêng file `main.c`**. Nhờ có `static`, dù cả 6 file `.c` khác trong dự án cũng đặt biến tên là `TAG`, trình liên kết (Linker) sẽ không bao giờ báo lỗi trùng tên biến toàn cục (`multiple definition of TAG`)!

---

### 1.2. Cụm dòng 15–56: Tiến trình quét nút bấm vật lý `gw_button_monitor_task`

```c
15: static void gw_button_monitor_task(void *arg)
16: {
17:     (void)arg;
18:     const gpio_num_t btn_io = (gpio_num_t)CONFIG_WSN_GW_BTN_GPIO;
19:     gpio_config_t cfg = {
20:         .pin_bit_mask = (1ULL << btn_io),
21:         .mode = GPIO_MODE_INPUT,
22:         .pull_up_en = GPIO_PULLUP_ENABLE,
23:         .pull_down_en = GPIO_PULLDOWN_DISABLE,
24:         .intr_type = GPIO_INTR_DISABLE,
25:     };
26:     gpio_config(&cfg);
27: 
28:     bool pressed = false;
29:     bool long_done = false;
30:     int64_t t_down = 0;
31: 
32:     while (true) {
33:         bool down = (gpio_get_level(btn_io) == 0);
34:         int64_t now = esp_timer_get_time();
35: 
36:         if (down && !pressed) {
37:             pressed = true;
38:             long_done = false;
39:             t_down = now;
40:         } else if (down && pressed && !long_done && (now - t_down) >= 4000000LL) {
41:             long_done = true;
42:             ESP_LOGW(TAG, "BOOT button held 4s -> Zigbee Factory Reset!");
43:             gw_zb_factory_reset();
44:         } else if (!down && pressed) {
45:             int64_t held = now - t_down;
46:             pressed = false;
47:             if (!long_done && held >= 50000LL) {
48:                 ESP_LOGI(TAG, "BOOT short press -> opening Permit-Join for 180 s");
49:                 (void)gw_zb_set_permit_join(false, 0x0000U, 180);
50:                 gw_registry_push_event("permit_join", -1, "button opened permit_join 180s");
51:             }
52:         }
53:         vTaskDelay(pdMS_TO_TICKS(80));
54:     }
55: }
56: 
```

**Giải thích từng dòng cực chi tiết:**
- **Dòng 15 (`static void gw_button_monitor_task(void *arg)`)**:
  - Mọi hàm Task trong FreeRTOS đều bắt buộc phải có đúng chữ ký (khuôn mẫu hàm): trả về `void` và nhận duy nhất 1 tham số con trỏ đa năng `void *arg` (`TaskFunction_t`).
  - Tại sao FreeRTOS dùng `void *`? Vì trong ngôn ngữ C không có kiểu dữ liệu tổng quát (Generics/Template). Một con trỏ `void *` là "con trỏ không định kiểu", có thể chứa địa chỉ của bất kỳ biến, mảng hay `struct` nào mà người lập trình muốn truyền vào khi tạo task.
- **Dòng 17 (`(void)arg;`)**: Task này không cần tham số đầu vào (ở dòng 91 ta truyền `NULL`). Ép kiểu `(void)arg;` là mẹo chuẩn trong C nhúng để báo với trình biên dịch GCC rằng *"Tôi cố tình không dùng biến `arg` đâu, đừng cảnh báo `unused parameter` nhé!"*.
- **Dòng 18 (`const gpio_num_t btn_io = (gpio_num_t)CONFIG_WSN_GW_BTN_GPIO;`)**:
  - `CONFIG_WSN_GW_BTN_GPIO` là số nguyên `9` (từ Kconfig). Ta ép kiểu tường minh sang kiểu liệt kê `gpio_num_t` (`GPIO_NUM_9`) của ESP-IDF và khóa bằng `const` vì số hiệu chân phần cứng không bao giờ thay đổi lúc chạy.
- **Dòng 19–25 (Khởi tạo biến cấu trúc `gpio_config_t cfg`)**:
  - Cú pháp `.ten_truong = gia_tri` gọi là **Designated Initializer** (khởi tạo chỉ định tên trường từ chuẩn C99), giúp code tự giải thích và các trường không liệt kê sẽ tự động bằng `0`.
  - **Dòng 20 (`.pin_bit_mask = (1ULL << btn_io)`)**: Trường `pin_bit_mask` có kiểu `uint64_t` (64 bit, mỗi bit đại diện cho 1 chân GPIO từ GPIO0 đến GPIO63).
    - Tại sao phải viết `1ULL` (*Unsigned Long Long* — số nguyên không dấu 64-bit) mà không viết `1 << btn_io`? Vì chữ số `1` trần trụi trong C chỉ là kiểu `int` 32-bit có dấu! Nếu một ngày `btn_io >= 31`, phép dịch trái `1 << 32` trên số 32-bit sẽ gây lỗi **Undefined Behavior** (tràn bit). Viết `1ULL << 9` tạo mặt nạ 64-bit an toàn tuyệt đối (bit số 9 bật lên `1`, tức `0x0000000000000200`).
  - **Dòng 21 (`.mode = GPIO_MODE_INPUT`)**: Chân GPIO9 đóng vai trò ngõ vào để đọc điện áp nút nhấn.
  - **Dòng 22–23 (`.pull_up_en = GPIO_PULLUP_ENABLE`, `.pull_down_en = GPIO_PULLDOWN_DISABLE`)**: Trên mạch `ESP32-C6`, nút `BOOT` nối một đầu vào GPIO9, đầu kia nối xuống đất (`GND`). Khi chưa bấm nút, nếu không có điện trở kéo lên nguồn `3.3V` (`PULLUP`), chân GPIO sẽ bị "lơ lửng" (floating) thu nhiễu loạn xạ lúc `0` lúc `1`. Bật điện trở kéo lên nội tại giúp: **Chưa bấm = Mức cao (`1` / 3.3V)**; **Đang bấm = Mức thấp (`0` / 0V - Active Low)**.
  - **Dòng 24 (`.intr_type = GPIO_INTR_DISABLE`)**: Tắt ngắt phần cứng GPIO vì ta dùng vòng lặp quét định kỳ (polling) mỗi 80 ms — vừa đơn giản vừa miễn nhiễm hoàn toàn với nhiễu gai điện từ khi tiếp điểm cơ khí nảy (contact bounce).
- **Dòng 26 (`gpio_config(&cfg);`)**:
  - Toán tử **`&`** (lấy địa chỉ): Biến `cfg` nằm trên vùng nhớ Stack của task. Thay vì sao chép cả khối `struct gpio_config_t` vào hàm, hàm `gpio_config(const gpio_config_t *pGPIOConfig)` yêu cầu nhận **con trỏ** trỏ tới `cfg`, nên ta truyền `&cfg` (địa chỉ ô nhớ của `cfg`).
- **Dòng 28–30 (3 biến trạng thái cục bộ của máy trạng thái nút nhấn)**:
  - `bool pressed = false;`: Ghi nhớ ở chu kỳ trước nút có đang được nhấn giữ hay không.
  - `bool long_done = false;`: Đánh dấu đã kích hoạt lệnh "nhấn giữ 4 giây" chưa (để khi người dùng nhả tay ra sau 4 giây, không bị kích hoạt nhầm sang lệnh "nhấn ngắn"!).
  - `int64_t t_down = 0;`: Lưu mốc thời gian (tính bằng micro-giây từ lúc bật máy) ngay khoảnh khắc ngón tay vừa chạm nút.
- **Dòng 32 (`while (true)`)**: Vòng lặp vô tận giữ cho Task sống suốt thời gian Gateway hoạt động.
- **Dòng 33 (`bool down = (gpio_get_level(btn_io) == 0);`)**: Đọc mức logic hiện tại của chân GPIO9. Vì nút là Active-Low (nhấn nối GND = `0`), biểu thức so sánh `== 0` chuyển đổi thành biến logic `down = true` khi nút đang bị đè xuống.
- **Dòng 34 (`int64_t now = esp_timer_get_time();`)**: Lấy đồng hồ micro-giây đơn điệu (monotonic timer 64-bit, tăng đều 1.000.000 đơn vị mỗi giây kể từ lúc chip khởi động, không bao giờ bị nhảy lùi khi chỉnh giờ UTC).
- **Dòng 36–40 (`if (down && !pressed)`) — Cạnh xuống (vừa mới nhấn nút)**:
  - Lúc trước chưa nhấn (`!pressed`), bây giờ thấy nhấn (`down`): cập nhật `pressed = true`, xóa cờ `long_done = false`, và bấm giờ `t_down = now`.
- **Dòng 40–43 (`else if (down && pressed && !long_done && (now - t_down) >= 4000000LL)`) — Đang giữ lì đủ 4 giây**:
  - `4000000LL` là `4,000,000` micro-giây = **4.0 giây** (hậu tố `LL` ép hằng số nguyên sang kiểu 64-bit `long long` khớp với `int64_t`).
  - Ngay khi giữ đủ 4 giây: đặt `long_done = true`, in cảnh báo vàng `ESP_LOGW`, và gọi `gw_zb_factory_reset()` xóa sạch cấu hình mạng Zigbee trong phân vùng `zb_storage` rồi tự khởi động lại chip!
- **Dòng 44–52 (`else if (!down && pressed)`) — Cạnh lên (vừa nhả ngón tay ra)**:
  - Tính tổng thời gian đã đè nút: `int64_t held = now - t_down;` và đặt lại `pressed = false`.
  - **Dòng 47 (`if (!long_done && held >= 50000LL)`)**: Nếu chưa từng chạm mốc 4 giây (`!long_done`) VÀ thời gian giữ ít nhất đạt `50,000` µs = **50 mili-giây** (bộ lọc chống dội phím / debounce tránh nhiễu tĩnh điện giả), thì đây chính là một cú **nhấn ngắn hợp lệ**!
  - **Dòng 49 (`(void)gw_zb_set_permit_join(false, 0x0000U, 180);`)**: Mở cửa mạng Zigbee (`Permit-Join`) trên toàn mạng trong **180 giây** để kỹ thuật viên phòng lab có thể cho Node mới gia nhập mạng ngay mà không cần mở máy tính bấm trên Web Dashboard! `(void)` ở đầu báo rõ ta bỏ qua giá trị trả về `esp_err_t`.
  - **Dòng 50 (`gw_registry_push_event("permit_join", -1, "button opened permit_join 180s");`)**: Ghi một bản ghi sự kiện vào hàng đợi sự kiện (`node_id = -1` nghĩa là sự kiện cấp toàn mạng, không gắn riêng cho 1 node nào) để lần đồng bộ HTTP kế tiếp báo lên Web Dashboard biết người dùng vừa bấm nút trên mạch.
- **Dòng 53 (`vTaskDelay(pdMS_TO_TICKS(80));`)**:
  - **Cực kỳ quan trọng trong FreeRTOS**: Nếu một vòng lặp `while (true)` không có lệnh ngủ nhường CPU, task đó sẽ chiếm 100% CPU và kích hoạt Task Watchdog Timer làm treo/reset chip!
  - `pdMS_TO_TICKS(80)` đổi `80 ms` sang số nhịp tick của hệ điều hành (với `CONFIG_FREERTOS_HZ=1000`, 80 ms = 80 ticks). `vTaskDelay` đưa task `gw_btn` vào trạng thái **Blocked (Ngủ)** hoàn toàn không tốn 1 chu kỳ CPU nào trong suốt 80 ms, nhường toàn bộ vi xử lý RISC-V cho Wi-Fi, Zigbee và HTTP chạy!

---

### 1.3. Cụm dòng 57–92: Hàm điểm vào hệ thống `app_main(void)`

```c
57: void app_main(void)
58: {
59:     esp_err_t ret = nvs_flash_init();
60:     if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
61:         ESP_ERROR_CHECK(nvs_flash_erase());
62:         ret = nvs_flash_init();
63:     }
64:     ESP_ERROR_CHECK(ret);
65: 
66:     ESP_LOGI(TAG, "==============================================================");
67:     ESP_LOGI(TAG, " EE4552 WSN Gateway (%s) | SoC: ESP32-C6 (Zigbee + Wi-Fi 6)", CONFIG_WSN_GW_ID);
68:     ESP_LOGI(TAG, " Zigbee Ch: %d | Sync URL: %s", CONFIG_WSN_ZB_CHANNEL, CONFIG_WSN_SERVER_SYNC_URL);
69:     ESP_LOGI(TAG, "==============================================================");
70: 
71:     gw_registry_init();
72: 
73:     /* 1) Start Wi-Fi STA + RF Coexistence Arbitrator */
74:     ESP_ERROR_CHECK(gw_wifi_start(CONFIG_WSN_WIFI_SSID, CONFIG_WSN_WIFI_PASSWORD));
75: 
76:     /* 2) Start Zigbee 3.0 Coordinator (forms PAN & listens on Endpoint 10 / Cluster 0xFF10) */
77:     ESP_ERROR_CHECK(gw_zb_start((uint8_t)CONFIG_WSN_ZB_CHANNEL,
78:                                 (int8_t)CONFIG_WSN_ZB_TX_POWER_DBM,
79:                                 (uint8_t)CONFIG_WSN_BOOT_PERMIT_JOIN_S));
80: 
81:     /* 3) Start HTTP Uplink & Downlink Command Sync Worker */
82:     gw_uplink_cfg_t ucfg = {
83:         .gw_id = CONFIG_WSN_GW_ID,
84:         .sync_url = CONFIG_WSN_SERVER_SYNC_URL,
85:         .api_key = CONFIG_WSN_GATEWAY_API_KEY,
86:         .sync_period_ms = (uint32_t)CONFIG_WSN_GW_SYNC_PERIOD_MS,
87:     };
88:     ESP_ERROR_CHECK(gw_uplink_start(&ucfg));
89: 
90:     /* 4) Start physical BOOT button helper */
91:     xTaskCreate(gw_button_monitor_task, "gw_btn", 3072, NULL, 3, NULL);
92: }
```

**Giải thích từng dòng cực chi tiết:**
- **Dòng 57 (`void app_main(void)`)**: Trong lập trình C trên máy tính (PC), hàm bắt đầu là `int main(void)`. Còn trong ESP-IDF, đoạn mã khởi động của hãng Espressif sẽ khởi tạo bộ nhớ, bộ lập lịch FreeRTOS rồi tạo sẵn một "Main Task" tự động gọi hàm **`void app_main(void)`**. Khi `app_main` chạy tới dòng 92 và kết thúc (`return`), Main Task tự hủy giải phóng RAM, còn các Task con do nó sinh ra (`zb_coord`, `gw_uplink`, `gw_btn`, Wi-Fi task...) vẫn tiếp tục chạy bền bỉ 24/7!
- **Dòng 59–64 (Khởi tạo phân vùng Flash NVS chuẩn mực của ESP-IDF)**:
  - `nvs_flash_init()` gắn (mount) phân vùng `nvs` trong Flash. Driver Wi-Fi của ESP32-C6 bắt buộc cần NVS để đọc/lưu thông số hiệu chuẩn RF và khóa Wi-Fi.
  - Nếu phân vùng NVS bị đầy không còn trang trống (`ESP_ERR_NVS_NO_FREE_PAGES`) hoặc định dạng phiên bản mới (`ESP_ERR_NVS_NEW_VERSION_FOUND`), dòng 61–62 sẽ xóa sạch phân vùng NVS (`nvs_flash_erase()`) rồi khởi tạo lại (`nvs_flash_init()`).
  - `ESP_ERROR_CHECK(ret)`: Macro bảo vệ nghiêm ngặt — nếu `ret != ESP_OK`, nó sẽ in ngay tên file, số dòng, tên mã lỗi ra Serial rồi `abort()` khởi động lại chip thay vì để hệ thống chạy tiếp trong trạng thái hỏng ngầm.
- **Dòng 66–69**: In banner thông tin khởi động rõ ràng ra cổng USB Serial: Mã định danh Gateway (`%s` -> `"GW-C6-01"`), kênh sóng Zigbee (`%d` -> `25`), và địa chỉ API Server (`%s`).
- **Dòng 71 (`gw_registry_init();`)**: Phải gọi **trước tiên** (trước cả Wi-Fi, Zigbee và HTTP) để tạo khóa bảo vệ `Mutex`, dọn sạch bảng 16 Node và in dòng tiêu đề `[CSV_HEADER]` ra Serial. Nếu khởi động Zigbee trước khi gọi `gw_registry_init()`, một gói tin đến sớm sẽ chạm vào Mutex `NULL` gây lỗi crash con trỏ!
- **Dòng 74 (`ESP_ERROR_CHECK(gw_wifi_start(...))`)**: Bước 1 — Bật giao diện mạng TCP/IP, kết nối Wi-Fi chế độ trạm khách (`STA`) không chặn (non-blocking), và bật bộ chia khe thời gian ăng-ten **Wi-Fi + IEEE 802.15.4 Coexistence**.
- **Dòng 77–79 (`ESP_ERROR_CHECK(gw_zb_start(...))`)**: Bước 2 — Khởi chạy task Zigbee 3.0 Coordinator trên kênh 25 (`uint8_t`), công suất phát `10 dBm` (`int8_t` có dấu vì công suất dBm có thể âm như `-5 dBm`), và thời gian mở mạng lúc khởi động `180 giây` (`uint8_t`).
- **Dòng 82–88 (Cấu hình và khởi chạy Worker đồng bộ HTTP)**:
  - Tạo biến cấu trúc cục bộ `gw_uplink_cfg_t ucfg` trên Stack của `app_main`, gán các con trỏ chuỗi hằng (`gw_id`, `sync_url`, `api_key`) và chu kỳ đồng bộ `5000 ms`.
  - Truyền địa chỉ `&ucfg` vào `gw_uplink_start(&ucfg)`. Lưu ý tinh tế: bên trong `gw_uplink_start` (ta sẽ học ở Bài 04), hàm này sẽ **sao chép toàn bộ nội dung chuỗi** vào các mảng `static` riêng của `gw_uplink.c` trước khi `app_main` kết thúc, nên khi `ucfg` trên Stack của `app_main` bị thu hồi cũng không bao giờ gây lỗi con trỏ treo (dangling pointer)!
- **Dòng 91 (`xTaskCreate(gw_button_monitor_task, "gw_btn", 3072, NULL, 3, NULL);`)**: Bước 4 — Tạo task theo dõi nút nhấn vật lý với 6 đối số của `xTaskCreate`:
  1. `gw_button_monitor_task`: **Con trỏ hàm** (trong C, tên hàm viết không có ngoặc `()` tự động phân rã thành địa chỉ bộ nhớ của hàm đó!).
  2. `"gw_btn"`: Tên task (dùng để debug xem thống kê CPU/Stack).
  3. `3072`: Kích thước vùng nhớ **Stack riêng** cấp cho task này — trong ESP-IDF đơn vị là **byte** (`3072 bytes = 3 KB`, đủ rộng để gọi `ESP_LOGI` và các hàm Zigbee/Registry).
  4. `NULL`: Tham số `void *arg` truyền vào hàm task (không dùng).
  5. `3`: Độ ưu tiên (Priority) của task — thấp hơn `gw_uplink` (ưu tiên `4`) và thấp hơn `zb_coord` (ưu tiên `6`), đảm bảo việc quét nút bấm không bao giờ làm trễ gói tin Zigbee hay HTTP!
  6. `NULL`: Con trỏ nhận `TaskHandle_t` trả về (ta không cần giữ handle để xóa/tạm dừng task này nên truyền `NULL`).

---

## Phần 2: Giải Thích Từng Dòng Module `gw_time` (Đồng Hồ Thời Gian Thực 3 Tầng)

### Tại sao Gateway cần module `gw_time` thiết kế 3 tầng thông minh?
Các vi điều khiển như `ESP32-C6` hay `ESP32-H2` **không có pin cúc áo CMOS** nuôi đồng hồ thời gian thực (RTC) khi rút điện. Vừa cắm điện lên, đồng hồ hệ thống của chip bắt đầu từ ngày `1970-01-01 00:00:00 UTC` (Epoch = `0`).
- Nếu phòng thí nghiệm **có Internet**: khi Wi-Fi nhận IP, giao thức **SNTP** (*Simple Network Time Protocol*) sẽ hỏi máy chủ `"pool.ntp.org"` để lấy giờ quốc tế UTC chính xác.
- Nhưng thực tế khi chấm đồ án trên lớp / phòng Lab: giảng viên và sinh viên thường phát **mạng LAN Wi-Fi nội bộ (cục Router không cắm dây WAN Internet, hoặc Hotspot cục bộ)** nối ESP32-C6 với Laptop chạy FastAPI Server! Lúc đó `"pool.ntp.org"` không truy cập được!
- Giải pháp cực hay của `gw_time`: Ngay trong phản hồi JSON của `POST /api/v1/gateway/sync`, máy chủ FastAPI luôn đính kèm trường `"server_epoch_ms"` (giờ UTC chuẩn của Laptop). Hàm `gw_time_sync_from_server()` sẽ dùng chính con số này để chỉnh đồng hồ hệ thống của ESP32-C6 (`settimeofday`), giúp toàn bộ bản ghi nhiệt độ vẫn có nhãn thời gian thực chuẩn xác đến từng mili-giây ngay cả trong mạng LAN cô lập hoàn toàn khỏi Internet!

```mermaid
flowchart LR
    CALL["Gọi gw_time_now_ms()"] --> GET["gettimeofday(&tv, NULL)\nsys_ms = tv_sec*1000 + tv_usec/1000"]
    GET --> CHK1{"sys_ms >= 2024-01-01\n(1704067200000 ms)?"}
    CHK1 -- "Đúng (Tầng 1: Đã đồng bộ\nqua SNTP hoặc settimeofday)" --> RET1["Trả về sys_ms\n(Epoch UTC chuẩn)"]
    CHK1 -- "Sai (Đồng hồ POSIX\nvẫn ở năm 1970)" --> UP["up_ms = esp_timer_get_time() / 1000"]
    UP --> CHK2{"s_server_offset_ms > 0?\n(Tầng 2: Có độ lệch Server)"}
    CHK2 -- "Đúng" --> RET2["Trả về up_ms + s_server_offset_ms"]
    CHK2 -- "Sai (Tầng 3: Vừa bật máy,\nchưa có Wi-Fi/Server)" --> RET3["Trả về up_ms\n(Thời gian chạy đơn điệu từ lúc boot)"]
```

---

### 2.1. `gateway/components/gw_time/CMakeLists.txt` (Dòng 1–5)

```cmake
1: idf_component_register(
2:     SRCS "gw_time.c"
3:     INCLUDE_DIRS "include"
4:     REQUIRES esp_netif esp_timer
5: )
```
- **Dòng 1–5**: Đăng ký component `gw_time` biên dịch từ file nguồn `"gw_time.c"`, mở thư mục `"include"` cho các component khác thấy `"gw_time.h"`, và khai báo phụ thuộc vào `esp_netif` (chứa thư viện `esp_netif_sntp.h`) cùng `esp_timer` (bộ đếm micro-giây 64-bit).

---

### 2.2. `gateway/components/gw_time/include/gw_time.h` (Dòng 1–33)

```c
1: #pragma once
2: 
3: #include <stdbool.h>
4: #include <stdint.h>
5: 
6: #ifdef __cplusplus
7: extern "C" {
8: #endif
9: 
10: /**
11:  * @brief Start SNTP client (pool.ntp.org / time.google.com) once IP is up.
12:  */
13: void gw_time_start_sntp(void);
14: 
15: /**
16:  * @brief Discipline UTC epoch clock using server_epoch_ms returned by FastAPI
17:  *        (works even on isolated lab LANs without Internet/NTP access).
18:  */
19: void gw_time_sync_from_server(int64_t server_epoch_ms);
20: 
21: /**
22:  * @brief Return current UTC epoch in milliseconds (or monotonic uptime ms if not yet synced).
23:  */
24: int64_t gw_time_now_ms(void);
25: 
26: /**
27:  * @brief Return true if wall-clock UTC (> 2024-01-01) is synchronized.
28:  */
29: bool gw_time_is_synced(void);
30: 
31: #ifdef __cplusplus
32: }
33: #endif
```

**Giải thích từng dòng cho người mới học C:**
- **Dòng 1 (`#pragma once`)**: Chỉ thị tiền xử lý chống nạp trùng (Include Guard). Nếu một file `.c` vô tình `#include "gw_time.h"` trực tiếp và gián tiếp nhiều lần, trình biên dịch chỉ đọc nội dung file này đúng 1 lần duy nhất.
- **Dòng 3–4 (`<stdbool.h>`, `<stdint.h>`)**: Hai thư viện chuẩn C99 tối quan trọng trong lập trình nhúng:
  - `<stdbool.h>` cho kiểu `bool` (`true` / `false`).
  - `<stdint.h>` cho các kiểu số nguyên có **độ rộng bit cố định chính xác** trên mọi vi điều khiển như `uint8_t`, `uint16_t`, `uint32_t`, `int64_t`.
- **Dòng 6–8 & 31–33 (`#ifdef __cplusplus extern "C" { ... } #endif`)**: Cổng tương thích C/C++. Nếu sau này có file C++ (`.cpp`) nào gọi hàm của `gw_time.h`, khối `extern "C"` ngăn trình biên dịch C++ đổi tên hàm (name mangling), giúp liên kết mượt mà với mã máy biên dịch từ `gw_time.c`.
- **Dòng 10–29 (4 nguyên mẫu hàm / Function Prototypes)**:
  - `gw_time_start_sntp(void)`: Khởi chạy tiến trình nền SNTP hỏi giờ Internet khi Wi-Fi vừa có IP.
  - `gw_time_sync_from_server(int64_t server_epoch_ms)`: Đồng bộ đồng hồ bằng mốc thời gian mili-giây nhận từ máy chủ FastAPI.
  - `gw_time_now_ms(void)`: Lấy thời gian hiện tại (trả về kiểu **`int64_t`**).
  - `gw_time_is_synced(void)`: Kiểm tra xem Gateway đã biết giờ thực tế (năm >= 2024) hay chưa.

> [!IMPORTANT]
> **Bài học cốt tử về kiểu dữ liệu: Tại sao Epoch mili-giây UTC bắt buộc phải dùng `int64_t` (64-bit) mà TUYỆT ĐỐI KHÔNG ĐƯỢC dùng `uint32_t` hay `int` (32-bit)?**
> - Epoch UTC tính bằng **mili-giây** là tổng số mili-giây trôi qua kể từ `1970-01-01T00:00:00Z`. Vào năm 2025–2026, con số này vào khoảng **`1,765,950,000,000` ms** (~1.76 nghìn tỷ mili-giây, cần tới **41 bit** nhị phân để biểu diễn!).
> - Trong khi đó, một biến 32-bit không dấu `uint32_t` chỉ chứa được giá trị tối đa là $2^{32} - 1 = 4,294,967,295$ ms:
>   $$\frac{4,294,967,295 \text{ ms}}{1000 \times 60 \times 60 \times 24} \approx 49.71 \text{ ngày!}$$
> - Nếu bạn lỡ tay khai báo `uint32_t now_ms`, con số `1,765,950,000,000` sẽ bị **cắt cụt (tràn số / Integer Overflow)** mất các bit cao, biến thành một số rác hoàn toàn sai lệch và cứ mỗi 49.7 ngày lại quay về 0!
> - Ngược lại, kiểu **`int64_t`** (số nguyên có dấu 64-bit, giá trị tối đa $\approx 9.22 \times 10^{18}$ ms) lưu được thời gian lên tới **292 triệu năm** không bao giờ tràn, lại vừa có dấu (`signed`) để khi lấy `t2 - t1` (phép trừ tính khoảng chênh lệch `s_server_offset_ms`) không bao giờ gặp lỗi tràn số âm!

---

### 2.3. `gateway/components/gw_time/gw_time.c` (Dòng 1–62)

```c
1: #include "gw_time.h"
2: #include <sys/time.h>
3: #include <time.h>
4: #include "esp_log.h"
5: #include "esp_netif_sntp.h"
6: #include "esp_timer.h"
7: 
8: static const char *TAG = "gw_time";
9: #define MIN_VALID_EPOCH_MS 1704067200000LL /* 2024-01-01T00:00:00Z */
10: 
11: static bool s_sntp_started = false;
12: static int64_t s_server_offset_ms = 0;
```

**Giải thích cụm dòng 1–12:**
- **Dòng 2–3 (`<sys/time.h>`, `<time.h>`)**: Thư viện chuẩn POSIX C cung cấp cấu trúc `struct timeval` và cặp hàm đọc/ghi đồng hồ hệ thống `gettimeofday()` / `settimeofday()`.
- **Dòng 5 (`"esp_netif_sntp.h"`)**: API SNTP thế hệ mới của ESP-IDF v5.x tích hợp gọn với ngăn xếp mạng `esp_netif`.
- **Dòng 9 (`#define MIN_VALID_EPOCH_MS 1704067200000LL`)**: Mốc kiểm tra tính hợp lệ của đồng hồ thực: ngày `01/01/2024 00:00:00 UTC` đổi ra mili-giây là `1,704,067,200,000`. Khi ESP32-C6 mới khởi động chưa đồng bộ giờ, đồng hồ POSIX bắt đầu từ `0` (năm 1970) nên nhỏ hơn mốc này rất xa; chỉ khi SNTP hoặc Server cập nhật giờ thật (năm 2025, 2026...), đồng hồ mới vượt qua ngưỡng `MIN_VALID_EPOCH_MS`. Hậu tố `LL` bắt buộc để trình biên dịch hiểu đây là hằng số 64-bit (`long long`).
- **Dòng 11–12 (`static bool s_sntp_started = false;`, `static int64_t s_server_offset_ms = 0;`)**:
  - Quy ước đặt tên chuyên nghiệp trong toàn bộ firmware: **tiền tố `s_`** viết tắt cho **`static` (biến tĩnh nội bộ cấp file)**. Nhìn thấy `s_` ở bất kỳ đâu trong hàm, lập trình viên biết ngay đây là biến trạng thái toàn cục riêng tư của module `gw_time.c` (nằm ở vùng nhớ tĩnh `.bss`, giữ nguyên giá trị giữa các lần gọi hàm), phân biệt hoàn toàn với biến cục bộ trên Stack (như `cfg`, `tv`, `up_ms`) hay tham số truyền vào (`server_epoch_ms`).

```c
14: void gw_time_start_sntp(void)
15: {
16:     if (s_sntp_started) {
17:         return;
18:     }
19:     esp_sntp_config_t cfg = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
20:     if (esp_netif_sntp_init(&cfg) == ESP_OK) {
21:         s_sntp_started = true;
22:         ESP_LOGI(TAG, "SNTP client started");
23:     }
24: }
```

**Giải thích cụm dòng 14–24 (`gw_time_start_sntp`):**
- **Dòng 16–18**: Cờ bảo vệ `s_sntp_started` đảm bảo tính **lũy đẳng (idempotent)** — nếu Wi-Fi bị rớt mạng rồi kết nối lại nhiều lần (mỗi lần đều phát sự kiện `IP_EVENT_STA_GOT_IP`), hàm này sẽ thấy `s_sntp_started == true` và thoát ra ngay, không gọi `esp_netif_sntp_init` lần thứ 2 gây lỗi!
- **Dòng 19–23**: Macro `ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org")` điền cấu hình SNTP mặc định trỏ tới cụm máy chủ thời gian quốc tế `"pool.ntp.org"`. Truyền địa chỉ `&cfg` vào `esp_netif_sntp_init(&cfg)` để khởi chạy dịch vụ nền tự động hỏi giờ UDP cổng 123 và tự động gọi `settimeofday` ngầm bên dưới khi có Internet.

```c
26: void gw_time_sync_from_server(int64_t server_epoch_ms)
27: {
28:     if (server_epoch_ms < MIN_VALID_EPOCH_MS) {
29:         return;
30:     }
31:     int64_t up_ms = esp_timer_get_time() / 1000LL;
32:     s_server_offset_ms = server_epoch_ms - up_ms;
33: 
34:     struct timeval tv = {
35:         .tv_sec  = (time_t)(server_epoch_ms / 1000LL),
36:         .tv_usec = (suseconds_t)((server_epoch_ms % 1000LL) * 1000LL),
37:     };
38:     settimeofday(&tv, NULL);
39: }
```

**Giải thích cụm dòng 26–39 (`gw_time_sync_from_server`):**
- **Dòng 28–30**: Kiểm tra vệ sinh dữ liệu đầu vào (sanity check). Nếu JSON trả về số rác hoặc `0` (nhỏ hơn năm 2024), bỏ qua ngay để không làm hỏng đồng hồ Gateway.
- **Dòng 31–32**: Tính độ lệch giữa giờ thực UTC và thời gian chạy của chip (`up_ms`):
  $$\text{s\_server\_offset\_ms} = \text{server\_epoch\_ms} - \text{up\_ms}$$
  Ví dụ chip vừa chạy được `10,000 ms` (10 giây), còn Server báo `1,765,950,010,000 ms`, thì `s_server_offset_ms = 1,765,950,000,000` (chính là thời điểm chip bật nguồn tính theo UTC!).
- **Dòng 34–38 (Cấu trúc `struct timeval` và `settimeofday`)**:
  - Đồng hồ chuẩn POSIX trong C không lưu thời gian bằng 1 số mili-giây gộp, mà tách thành cấu trúc `struct timeval` gồm 2 phần:
    1. `tv_sec` (kiểu `time_t` — trong ESP-IDF v5.x đã là số nguyên 64-bit an toàn qua năm 2038): phần ** nguyên giây** = `server_epoch_ms / 1000LL`.
    2. `tv_usec` (kiểu `suseconds_t` — phần lẻ micro-giây từ `0` đến `999,999`): lấy phần dư mili-giây `server_epoch_ms % 1000LL` nhân với `1000LL` để đổi từ mili-giây sang micro-giây!
  - `settimeofday(&tv, NULL)`: Ghi đè giá trị trong `tv` (truyền qua con trỏ `&tv`) vào đồng hồ thời gian thực nội bộ của hệ điều hành (tham số thứ 2 là múi giờ `timezone *`, đã lỗi thời trong chuẩn POSIX nên luôn truyền `NULL` vì ta luôn lưu giờ chuẩn quốc tế **UTC**).

```c
41: bool gw_time_is_synced(void)
42: {
43:     struct timeval tv;
44:     gettimeofday(&tv, NULL);
45:     int64_t sys_ms = (int64_t)tv.tv_sec * 1000LL + (int64_t)(tv.tv_usec / 1000LL);
46:     return (sys_ms >= MIN_VALID_EPOCH_MS) || (s_server_offset_ms > 0);
47: }
48: 
49: int64_t gw_time_now_ms(void)
50: {
51:     struct timeval tv;
52:     gettimeofday(&tv, NULL);
53:     int64_t sys_ms = (int64_t)tv.tv_sec * 1000LL + (int64_t)(tv.tv_usec / 1000LL);
54:     if (sys_ms >= MIN_VALID_EPOCH_MS) {
55:         return sys_ms;
56:     }
57:     int64_t up_ms = esp_timer_get_time() / 1000LL;
58:     if (s_server_offset_ms > 0) {
59:         return up_ms + s_server_offset_ms;
60:     }
61:     return up_ms;
62: }
```

**Giải thích cụm dòng 41–62 (`gw_time_is_synced` và `gw_time_now_ms`):**
- **Dòng 43–45 & 51–53**:
  - Khai báo biến cấu trúc chưa khởi tạo `struct timeval tv;` trên Stack, rồi truyền địa chỉ của nó `&tv` vào `gettimeofday(&tv, NULL)` để hàm hệ thống điền giây (`tv.tv_sec`) và micro-giây (`tv.tv_usec`) hiện tại vào ô nhớ của `tv`. Vì `tv` là một **biến struct trực tiếp** (không phải con trỏ), ta dùng **toán tử dấu chấm `.`** (`tv.tv_sec`, `tv.tv_usec`) để truy cập các trường của nó.
  - Hãy chú ý phép ép kiểu cực kỳ cẩn thận ở dòng 45 & 53: `(int64_t)tv.tv_sec * 1000LL`. Tại sao phải ép `(int64_t)` trước khi nhân `1000`? Vì trên một số nền tảng C nhúng cũ nơi `time_t` chỉ là 32-bit, nếu nhân trước rồi mới gán vào biến `int64_t`, phép nhân 32-bit sẽ bị tràn số trước khi kịp mở rộng lên 64-bit! Ép `(int64_t)` ngay trên toán hạng đầu tiên cộng thêm hậu tố `1000LL` buộc bộ xử lý thực hiện phép nhân 64-bit ngay từ đầu.
- **Dòng 46**: Trả về `true` nếu đồng hồ POSIX đã lớn hơn năm 2024 (nhờ SNTP hoặc `settimeofday`), hoặc đã có `s_server_offset_ms > 0`. Hàm này rất hữu ích cho `gw_zb.c` khi quyết định có đính kèm `server_epoch_s` vào gói `TELEMETRY_ACK` gửi trả cho Node cảm biến hay không!
- **Dòng 49–62 (`gw_time_now_ms`)**: Thực thi đúng 3 tầng dự phòng (fallback):
  1. **Dòng 54–56**: Nếu đồng hồ hệ thống `sys_ms` đã đồng bộ chuẩn (>= 2024), trả về ngay `sys_ms`.
  2. **Dòng 57–60**: Nếu vì lý do gì `sys_ms` chưa cập nhật nhưng đã có `s_server_offset_ms > 0`, cộng `up_ms + s_server_offset_ms` để suy ra giờ UTC chính xác.
  3. **Dòng 61**: Trong vài giây đầu tiên vừa cắm điện khi Wi-Fi chưa kịp nối mạng, trả về `up_ms` (số mili-giây tính từ lúc boot, ví dụ `3450 ms`) để các dòng log `[CSV_RAW]` hoặc hàng đợi RAM vẫn có mốc thời gian tăng dần hợp lệ không bị bằng 0!

---

## Phần 3: Giải Thích Từng Dòng Module `gw_wifi` (Wi-Fi STA + Trọng Tài Chia Khe Thời Gian RF Coexistence)

### Tại sao trên `ESP32-C6` bắt buộc phải có RF Coexistence giữa Wi-Fi và Zigbee?
Hãy tưởng tượng trên mạch `ESP32-C6-DevKitC-1` chỉ có **duy nhất 1 ăng-ten PCB 2.4 GHz**, nhưng bên trong chip lại có **2 người dùng chung cái loa/mic đó**:
- **Modem Wi-Fi (802.11b/g/n/ax)** truyền bản tin HTTP POST dài hàng kilobyte với công suất mạnh.
- **Modem IEEE 802.15.4 (Zigbee Coordinator)** phải liên tục lắng nghe các gói tin nhiệt độ 39 byte rất ngắn từ các Node cảm biến gửi về và bắn trả ACK ngay lập tức.

Nếu không bật cơ chế phối hợp (**Coexistence**), khi Wi-Fi giữ chặt công tắc RF (RF Switch), mọi gói tin Zigbee bay tới ăng-ten lúc đó sẽ bị "điếc" hoàn toàn (mất gói, Node phải retry tốn pin). Khi bật `CONFIG_ESP_COEX_SW_COEXIST_ENABLE` kết hợp `WIFI_PS_MIN_MODEM` và `esp_coex_wifi_i154_enable()`, bộ **Trọng tài Coexistence (Coex Arbitrator)** của ESP32-C6 sẽ **chia khe thời gian (Time-Division Multiplexing - TDM)** tính bằng mili-giây: giữa các chu kỳ DTIM Beacon của Wi-Fi, modem Wi-Fi tạm nhường công tắc ăng-ten cho Zigbee thu/phát mượt mà, và khi có giao dịch HTTP hoặc gói Zigbee ưu tiên cao sẽ cấp quyền ăng-ten công bằng cho cả hai!

```mermaid
sequenceDiagram
    participant MAIN as app_main()
    participant WIFI as gw_wifi_start()
    participant COEX as Bộ Trọng Tài RF 2.4GHz\n(Wi-Fi + 802.15.4 TDM)
    participant EV as ESP Event Loop Task
    participant CB as wifi_event_handler()\n(Callback Function)
    participant TIME as gw_time

    MAIN->>WIFI: gw_wifi_start(ssid, password)
    WIFI->>EV: esp_event_handler_instance_register(&wifi_event_handler)
    WIFI->>WIFI: esp_wifi_set_config() + esp_wifi_start()
    WIFI->>COEX: esp_wifi_set_ps(WIFI_PS_MIN_MODEM)\n+ esp_coex_wifi_i154_enable()
    WIFI-->>MAIN: return ESP_OK (Không chặn - Non-blocking!)
    EV->>CB: Phát sự kiện WIFI_EVENT_STA_START
    CB->>WIFI: esp_wifi_connect()
    Note over WIFI,EV: Bắt tay WPA2-PSK & Xin cấp IP qua DHCP...
    EV->>CB: Phát sự kiện IP_EVENT_STA_GOT_IP (void *data)
    CB->>CB: Ép kiểu (ip_event_got_ip_t *)data\ns_has_ip = true (volatile)
    CB->>TIME: gw_time_start_sntp()
```

---

### 3.1. `gateway/components/gw_wifi/CMakeLists.txt` (Dòng 1–5)

```cmake
1: idf_component_register(
2:     SRCS "gw_wifi.c"
3:     INCLUDE_DIRS "include"
4:     REQUIRES esp_wifi esp_netif esp_event esp_coex gw_time freertos
5: )
```
- **Dòng 1–5**: Đăng ký component `gw_wifi` và liệt kê đầy đủ các thư viện phụ thuộc của ESP-IDF:
  - `esp_wifi`: Driver điều khiển phần cứng Wi-Fi.
  - `esp_netif`: Lớp trừu tượng giao diện mạng (kết nối driver Wi-Fi với ngăn xếp TCP/IP LwIP và DHCP client).
  - `esp_event`: Vòng lặp phân phối sự kiện bất đồng bộ (`esp_event_loop`).
  - `esp_coex`: Thư viện trọng tài chia sẻ sóng vô tuyến (`esp_coexist.h`) cho phép gọi `esp_coex_wifi_i154_enable()`.
  - `gw_time` & `freertos`: Để gọi `gw_time_start_sntp()` ngay khi có địa chỉ IP.

---

### 3.2. `gateway/components/gw_wifi/include/gw_wifi.h` (Dòng 1–29)

```c
1: #pragma once
2: 
3: #include <stdbool.h>
4: #include <stdint.h>
5: #include "esp_err.h"
6: 
7: #ifdef __cplusplus
8: extern "C" {
9: #endif
10: 
11: /**
12:  * @brief Start non-blocking Wi-Fi STA connection and enable ESP32-C6
13:  *        Wi-Fi + IEEE 802.15.4 RF Time-Division Coexistence.
14:  */
15: esp_err_t gw_wifi_start(const char *ssid, const char *password);
16: 
17: /**
18:  * @brief Return true when Wi-Fi STA is associated and holds an IPv4 address.
19:  */
20: bool gw_wifi_is_connected(void);
21: 
22: /**
23:  * @brief Return current AP RSSI in dBm (or -127 if disconnected).
24:  */
25: int8_t gw_wifi_get_rssi(void);
26: 
27: #ifdef __cplusplus
28: }
29: #endif
```

**Giải thích từng dòng:**
- **Dòng 1–9 & 27–29**: `#pragma once`, các header kiểu cơ bản (`stdbool.h`, `stdint.h`, `esp_err.h`) và khóa `extern "C"`.
- **Dòng 15 (`esp_err_t gw_wifi_start(const char *ssid, const char *password);`)**: Nhận 2 con trỏ chuỗi ký tự chỉ đọc (`const char *`) chứa tên mạng Wi-Fi và mật khẩu. Thiết kế **Non-blocking (Không chặn)** cực kỳ quan trọng: nếu Router Wi-Fi phòng lab đang tắt điện, `gw_wifi_start` **không đứng chờ** mà trả về `ESP_OK` ngay lập tức để `app_main` khởi động tiếp mạng Zigbee Coordinator thu thập dữ liệu cảm biến và in ra cổng USB CSV bình thường!
- **Dòng 20 (`bool gw_wifi_is_connected(void);`)**: Trả về `true` chỉ khi Gateway đã vừa kết nối sóng Wi-Fi vừa được DHCP cấp địa chỉ IPv4 sẵn sàng gửi HTTP.
- **Dòng 25 (`int8_t gw_wifi_get_rssi(void);`)**: Trả về cường độ sóng Wi-Fi thu được từ Router tính bằng `dBm` (kiểu số nguyên 8-bit **có dấu `int8_t`** từ `-128` đến `+127`, vì RSSI thực tế luôn là số âm như `-55 dBm`, `-72 dBm`; quy ước trả về `-127` khi đang mất kết nối).

---

### 3.3. `gateway/components/gw_wifi/gw_wifi.c` (Dòng 1–86)

#### Cụm dòng 1–12: Header và từ khóa `volatile` trên biến đa luồng

```c
1: #include "gw_wifi.h"
2: #include <string.h>
3: #include "esp_coexist.h"
4: #include "esp_event.h"
5: #include "esp_log.h"
6: #include "esp_netif.h"
7: #include "esp_wifi.h"
8: #include "gw_time.h"
9: 
10: static const char *TAG = "gw_wifi";
11: static volatile bool s_has_ip = false;
12: 
```

**Giải thích điểm ngữ pháp C cực hay ở dòng 11 (`static volatile bool s_has_ip = false;`):**
- `static`: Biến riêng tư (`s_`) chỉ nhìn thấy bên trong `gw_wifi.c`.
- **`volatile`** (nghĩa tiếng Anh: *dễ bay hơi / có thể tự thay đổi bất ngờ từ bên ngoài*):
  - Trong hệ thống đa nhiệm FreeRTOS, biến `s_has_ip` được **ghi** bởi **Event Loop Task** (trong hàm callback `wifi_event_handler`), nhưng lại được **đọc** liên tục mỗi 250 ms bởi **Uplink Worker Task** (thông qua `gw_wifi_is_connected()`).
  - Nếu **không có `volatile`**, trình biên dịch C khi tối ưu hóa tốc độ (`-O2` / `-Os`) có thể nghĩ rằng: *"Trong vòng lặp của task đọc không thấy lệnh nào sửa `s_has_ip`, vậy ta nạp giá trị `false` vào thanh ghi CPU (Register) một lần rồi cứ thế đọc mãi từ thanh ghi cho nhanh, khỏi đọc lại RAM!"* — dẫn đến dù Wi-Fi đã có IP (`s_has_ip = true` trong RAM), task kia vẫn tưởng chưa có mạng!
  - Từ khóa **`volatile`** ra lệnh đanh thép cho trình biên dịch: **"Cấm lưu đệm biến này trong thanh ghi! Mỗi lần đọc hay ghi `s_has_ip` đều phải truy xuất trực tiếp vào đúng ô nhớ vật lý trên RAM!"**

#### Cụm dòng 13–28: Hàm Callback xử lý sự kiện Wi-Fi & IP (`wifi_event_handler`)

```c
13: static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
14: {
15:     (void)arg;
16:     if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
17:         esp_wifi_connect();
18:     } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
19:         s_has_ip = false;
20:         ESP_LOGW(TAG, "Wi-Fi disconnected, reconnecting...");
21:         esp_wifi_connect();
22:     } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
23:         ip_event_got_ip_t *ev = (ip_event_got_ip_t *)data;
24:         s_has_ip = true;
25:         ESP_LOGI(TAG, "Wi-Fi STA Got IP: " IPSTR, IP2STR(&ev->ip_info.ip));
26:         gw_time_start_sntp();
27:     }
28: }
```

**Giải thích cơ chế Con trỏ hàm (Callback) & Con trỏ cấu trúc `->` kết hợp `.`:**
- **Hàm Callback là gì?** Thay vì ta tự viết vòng lặp hỏi driver Wi-Fi liên tục *"Đã kết nối chưa? Có bị đứt mạng không?"*, ta viết sẵn hàm `wifi_event_handler` rồi **đưa địa chỉ của hàm này** cho hệ thống sự kiện của ESP-IDF (ở dòng 40 & 42). Khi có biến cố xảy ra ở phần cứng Wi-Fi hoặc tầng IP, ESP-IDF sẽ **gọi ngược lại (call back)** hàm của ta kèm theo 4 thông tin:
  1. `void *arg`: Ngữ cảnh người dùng tự truyền lúc đăng ký (ở đây là `NULL` nên dòng 15 viết `(void)arg;`).
  2. `esp_event_base_t base`: Nhóm sự kiện (ví dụ nhóm `WIFI_EVENT` ở tầng liên kết không dây, hay nhóm `IP_EVENT` ở tầng mạng TCP/IP).
  3. `int32_t id`: Mã sự kiện cụ thể trong nhóm đó.
  4. `void *data`: Con trỏ trỏ tới dữ liệu chi tiết đi kèm sự kiện (mỗi loại sự kiện có kiểu `struct` dữ liệu khác nhau nên tham số chung dùng `void *`).
- **Dòng 16–17 (`WIFI_EVENT_STA_START`)**: Ngay khi bộ phát Wi-Fi khởi động xong chế độ Station, gọi `esp_wifi_connect()` để bắt đầu quét và bắt tay kết nối vào Access Point.
- **Dòng 18–21 (`WIFI_EVENT_STA_DISCONNECTED`)**: Nếu Router Wi-Fi bị rút điện, khởi động lại, hoặc nhiễu sóng làm đứt kết nối:
  - Lập tức hạ cờ `s_has_ip = false;` để `gw_uplink` tạm ngừng bắn HTTP (giữ toàn bộ dữ liệu cảm biến an toàn trong hàng đợi RAM!).
  - In cảnh báo và tự động gọi lại `esp_wifi_connect()` để **tự phục hồi kết nối (Auto-Reconnect)** vô hạn cho tới khi Router có điện trở lại!
- **Dòng 22–27 (`IP_EVENT_STA_GOT_IP`)**: Chỉ khi kết nối Wi-Fi thành công VÀ máy chủ DHCP của Router đã cấp xong địa chỉ IPv4 cho Gateway:
  - **Dòng 23 (`ip_event_got_ip_t *ev = (ip_event_got_ip_t *)data;`)**: Vì ta biết chắc với sự kiện `IP_EVENT_STA_GOT_IP`, vùng nhớ mà `void *data` trỏ tới chính là một biến cấu trúc `ip_event_got_ip_t`, nên ta **ép kiểu con trỏ** từ `void *` sang `ip_event_got_ip_t *ev`.
  - **Dòng 24 (`s_has_ip = true;`)**: Bật cờ báo cho module HTTP Uplink biết đường truyền mạng đã thông suốt!
  - **Dòng 25 (`ESP_LOGI(TAG, "Wi-Fi STA Got IP: " IPSTR, IP2STR(&ev->ip_info.ip));`)**: Hãy phân tích biểu thức cực kỳ kinh điển trong C này:
    - Tại sao lúc dùng `->`, lúc lại dùng `.` trong **`&ev->ip_info.ip`**?
      - `ev` là một **con trỏ trỏ tới struct** (`ip_event_got_ip_t *`), nên để đi từ con trỏ `ev` vào trường bên trong nó, ta phải dùng **toán tử mũi tên `->`**: `ev->ip_info` (tương đương với `(*ev).ip_info`).
      - Bản thân trường `ip_info` nằm bên trong `*ev` lại là một **biến struct trực tiếp** (kiểu `esp_netif_ip_info_t`, không phải con trỏ!), nên để đi tiếp từ `ip_info` vào trường `ip` bên trong nó, ta dùng **toán tử dấu chấm `.`**: `ev->ip_info.ip`.
      - Cuối cùng, toán tử `&` ở đầu có độ ưu tiên thấp hơn `->` và `.`, nên `&ev->ip_info.ip` được hiểu là `&(ev->ip_info.ip)` — lấy địa chỉ của trường `ip` truyền vào macro `IP2STR(...)` để tách địa chỉ IPv4 32-bit thành 4 byte số thập phân khớp với chuỗi định dạng `IPSTR` (`"%d.%d.%d.%d"`). Trong C, hai chuỗi đặt cạnh nhau `"Wi-Fi STA Got IP: " IPSTR` được trình biên dịch tự động nối liền thành `"Wi-Fi STA Got IP: %d.%d.%d.%d"`.
  - **Dòng 26 (`gw_time_start_sntp();`)**: Ngay khi có IP, kích hoạt SNTP đồng bộ giờ Internet.

#### Cụm dòng 30–69: Hàm khởi động Wi-Fi & Coexistence `gw_wifi_start`

```c
30: esp_err_t gw_wifi_start(const char *ssid, const char *password)
31: {
32:     ESP_ERROR_CHECK(esp_netif_init());
33:     ESP_ERROR_CHECK(esp_event_loop_create_default());
34:     esp_netif_create_default_wifi_sta();
35: 
36:     wifi_init_config_t init_cfg = WIFI_INIT_CONFIG_DEFAULT();
37:     ESP_ERROR_CHECK(esp_wifi_init(&init_cfg));
38: 
39:     ESP_ERROR_CHECK(esp_event_handler_instance_register(
40:         WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL, NULL));
41:     ESP_ERROR_CHECK(esp_event_handler_instance_register(
42:         IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL, NULL));
43: 
44:     ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
45: 
46:     if (ssid && strlen(ssid) > 0) {
47:         wifi_config_t wcfg = {0};
48:         strncpy((char *)wcfg.sta.ssid, ssid, sizeof(wcfg.sta.ssid) - 1);
49:         if (password) {
50:             strncpy((char *)wcfg.sta.password, password, sizeof(wcfg.sta.password) - 1);
51:         }
52:         wcfg.sta.threshold.authmode = (password && strlen(password) > 0)
53:                                           ? WIFI_AUTH_WPA2_PSK
54:                                           : WIFI_AUTH_OPEN;
55:         ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wcfg));
56:         ESP_ERROR_CHECK(esp_wifi_start());
57: 
58: #if CONFIG_ESP_COEX_SW_COEXIST_ENABLE
59:         /* Critical on single-antenna ESP32-C6: time-slice 2.4 GHz radio between Wi-Fi & 802.15.4 */
60:         ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_MIN_MODEM));
61:         esp_coex_wifi_i154_enable();
62:         ESP_LOGI(TAG, "ESP32-C6 Wi-Fi + IEEE 802.15.4 software RF coexistence enabled");
63: #endif
64:         ESP_LOGI(TAG, "Connecting to Wi-Fi SSID '%s'...", ssid);
65:     } else {
66:         ESP_LOGW(TAG, "Wi-Fi SSID empty -> running in offline USB-CSV Zigbee Coordinator mode");
67:     }
68:     return ESP_OK;
69: }
```

**Giải thích từng dòng cực chi tiết:**
- **Dòng 32–34 (Bộ ba khởi tạo nền tảng mạng bắt buộc của ESP-IDF)**:
  1. `esp_netif_init()`: Khởi động ngăn xếp TCP/IP LwIP (Lightweight IP).
  2. `esp_event_loop_create_default()`: Tạo Task vòng lặp sự kiện mặc định của hệ thống.
  3. `esp_netif_create_default_wifi_sta()`: Tạo cầu nối mạng ảo gắn driver Wi-Fi Station với DHCP Client của LwIP.
- **Dòng 36–37**: Khởi tạo cấu trúc tham số cấp thấp của driver Wi-Fi bằng macro chuẩn của hãng `WIFI_INIT_CONFIG_DEFAULT()` (số lượng bộ đệm TX/RX, NVS, task priority...) và truyền `&init_cfg` vào `esp_wifi_init(&init_cfg)`.
- **Dòng 39–42 (Đăng ký Con trỏ hàm Callback `&wifi_event_handler`)**:
  - Dòng 39–40: Bất kỳ sự kiện nào (`ESP_EVENT_ANY_ID`) thuộc nhóm `WIFI_EVENT` xảy ra -> hãy gọi hàm `&wifi_event_handler`.
  - Dòng 41–42: Sự kiện `IP_EVENT_STA_GOT_IP` thuộc nhóm `IP_EVENT` xảy ra -> cũng gọi hàm `&wifi_event_handler`.
  - Hai tham số `NULL, NULL` cuối cùng lần lượt là `event_handler_arg` (dữ liệu truyền vào tham số `void *arg` của callback) và con trỏ nhận `esp_event_handler_instance_t` (chỉ cần nếu sau này muốn hủy đăng ký callback).
- **Dòng 44 (`esp_wifi_set_mode(WIFI_MODE_STA)`)**: Đặt Wi-Fi ở chế độ Trạm thu (`STA` - giống điện thoại/laptop nối vào cục phát Wi-Fi), không phát sóng điểm truy cập (`AP`).
- **Dòng 46 (`if (ssid && strlen(ssid) > 0)`)**: Kiểm tra an toàn kép: con trỏ `ssid` phải khác `NULL` **TRƯỚC** rồi mới được gọi `strlen(ssid)`. Nhờ tính chất **đoản mạch (short-circuit evaluation)** của toán tử `&&` trong C, nếu `ssid == NULL`, vế trái sai nên C dừng ngay không gọi `strlen(NULL)` (gọi `strlen(NULL)` sẽ gây crash ngay lập tức!).
- **Dòng 47–51 (Sao chép chuỗi an toàn chống tràn bộ đệm - Buffer Overflow Prevention)**:
  - `wifi_config_t wcfg = {0};` điền **toàn bộ mọi byte** của `wcfg` bằng `0` (`'\0'`).
  - Trong ESP-IDF, `wcfg.sta.ssid` là mảng `uint8_t ssid[32]` và `wcfg.sta.password` là `uint8_t password[64]`. Vì `strncpy` nhận `char *`, ta ép kiểu `(char *)wcfg.sta.ssid`.
  - Tại sao chỉ copy tối đa `sizeof(wcfg.sta.ssid) - 1` (tức 31 ký tự)? Vì trong C, mọi chuỗi ký tự bắt buộc phải kết thúc bằng ký tự rỗng `'\0'` (byte `0x00`). Nhờ dòng 47 đã xóa toàn bộ mảng về `0`, việc giới hạn `sizeof(...) - 1` đảm bảo byte cuối cùng **luôn luôn là `'\0'`**, không bao giờ bị tràn mảng dù người dùng nhập SSID dài 100 ký tự!
- **Dòng 52–54 (Toán tử 3 ngôi `? :`)**: Nếu có mật khẩu không rỗng -> đặt ngưỡng bảo mật tối thiểu `WIFI_AUTH_WPA2_PSK` (chấp nhận cả WPA2 lẫn WPA3 trên Wi-Fi 6); ngược lại nếu không đặt mật khẩu -> cho phép nối vào mạng Wi-Fi mở `WIFI_AUTH_OPEN`.
- **Dòng 55–56**: Nạp cấu hình `&wcfg` xuống driver (`esp_wifi_set_config`) và bật phần cứng Wi-Fi (`esp_wifi_start()`). Ngay sau lệnh này, sự kiện `WIFI_EVENT_STA_START` sẽ được bắn sang Event Loop.
- **Dòng 58–63 (Khối tiền xử lý `#if CONFIG_ESP_COEX_SW_COEXIST_ENABLE`)**:
  - **Dòng 60 (`esp_wifi_set_ps(WIFI_PS_MIN_MODEM)`)**: Bật chế độ tiết kiệm điện modem tối thiểu (`MIN_MODEM` Power Save). Đây là **điều kiện bắt buộc trên ESP32-C6 khi dùng chung Wi-Fi và Zigbee**: nếu tắt Power Save (`WIFI_PS_NONE`), modem Wi-Fi sẽ chiếm giữ độc quyền bộ thu RF 100% thời gian khiến Zigbee bị tê liệt! Với `WIFI_PS_MIN_MODEM`, Wi-Fi thức dậy đúng nhịp Beacon của Router để nhận gói tin không sót byte nào, còn khoảng trống giữa các Beacon sẽ giải phóng ăng-ten cho Zigbee 802.15.4 hoạt động!
  - **Dòng 61 (`esp_coex_wifi_i154_enable()`)**: Kích hoạt chính thức thuật toán trọng tài chia sẻ ăng-ten giữa Wi-Fi (`wifi`) và IEEE 802.15.4 (`i154` = Zigbee/Thread) trong phần cứng/firmware RF của `ESP32-C6`.
- **Dòng 65–67 (Chế độ Offline thông minh)**: Nếu người dùng cố tình để trống `CONFIG_WSN_WIFI_SSID = ""`, Gateway không bật Wi-Fi mà chạy hoàn toàn ở chế độ **Offline USB-CSV Zigbee Coordinator** (thu dữ liệu từ mạng Mesh Zigbee và xuất bảng CSV trực tiếp qua dây cáp USB vào máy tính phục vụ đo kiểm phòng Lab!).

#### Cụm dòng 71–86: Kiểm tra kết nối và đo cường độ sóng Wi-Fi RSSI

```c
71: bool gw_wifi_is_connected(void)
72: {
73:     return s_has_ip;
74: }
75: 
76: int8_t gw_wifi_get_rssi(void)
77: {
78:     if (!s_has_ip) {
79:         return -127;
80:     }
81:     wifi_ap_record_t ap;
82:     if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
83:         return ap.rssi;
84:     }
85:     return -127;
86: }
```

**Giải thích từng dòng:**
- **Dòng 71–74 (`gw_wifi_is_connected`)**: Hàm đóng gói (getter/encapsulation) đọc giá trị biến `s_has_ip`. Tại sao không mở biến toàn cục `extern volatile bool g_has_ip` cho file khác đọc thẳng mà lại làm biến `static` rồi bọc qua hàm `gw_wifi_is_connected()`? Vì nếu mở biến toàn cục, bất kỳ module nào khác cũng có thể vô tình gán nhầm `g_has_ip = true` làm hỏng trạng thái hệ thống! Bọc qua hàm getter đảm bảo chỉ `gw_wifi.c` có quyền ghi, còn các module khác chỉ có quyền đọc!
- **Dòng 76–86 (`gw_wifi_get_rssi`)**:
  - Nếu chưa có IP (`!s_has_ip`), trả về ngay giá trị báo hiệu không hợp lệ `-127` dBm.
  - Nếu đang kết nối, khai báo biến cấu trúc `wifi_ap_record_t ap;` trên Stack, truyền địa chỉ `&ap` vào `esp_wifi_sta_get_ap_info(&ap)` để driver Wi-Fi điền thông tin Access Point hiện tại vào `ap`. Nếu thành công (`== ESP_OK`), trả về trường `ap.rssi` (ví dụ `-58` dBm) để `gw_uplink` gửi lên Web Dashboard hiển thị vạch sóng Wi-Fi của Gateway!

---

## Tổng Kết Kiến Thức Lập Trình C Rút Ra Từ Bài 01

| Khái niệm C / ESP-IDF | Ví dụ thực tế trong code | Ý nghĩa cốt lõi cần nhớ |
| :--- | :--- | :--- |
| **`static` cấp file & tiền tố `s_`** | `static bool s_sntp_started`, `static volatile bool s_has_ip` | Giấu biến riêng tư trong nội bộ 1 file `.c`, tránh xung đột tên toàn cục và ngăn module khác sửa bậy. |
| **`volatile`** | `static volatile bool s_has_ip` | Bắt buộc CPU đọc/ghi trực tiếp trên RAM mỗi lần truy cập vì biến được chia sẻ giữa các Task khác nhau. |
| **`int64_t` và hậu tố `LL` / `ULL`** | `1704067200000LL`, `(1ULL << btn_io)` | Bảo vệ khỏi lỗi tràn số 32-bit khi tính mili-giây UTC (~1.76 nghìn tỷ ms) và dịch bit 64-bit. |
| **Truy cập `.` vs `->`** | `tv.tv_sec` vs `&ev->ip_info.ip` | Biến struct trực tiếp dùng dấu chấm `.`; con trỏ trỏ tới struct dùng mũi tên `->`. |
| **Con trỏ hàm (Callback)** | `&wifi_event_handler`, `gw_button_monitor_task` | Truyền địa chỉ hàm vào ESP Event Loop hoặc FreeRTOS để hệ thống tự gọi khi có sự kiện / lập lịch. |

Ở **Bài 02** tiếp theo, chúng ta sẽ tiến vào "bộ não lưu trữ RAM" của Gateway: **`gw_registry`** — nơi quản lý bảng 16 Node đa chặng, thuật toán tự động suy luận cây định tuyến `parent_node_id`, bộ lọc chống trùng lặp gói tin LRU, và tuyệt kỹ dùng **Macro tiền xử lý `##` sinh tự động 8 hàm hàng đợi vòng (Circular Queue)**!
