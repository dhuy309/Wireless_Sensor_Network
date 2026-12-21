# Bài 01: Điểm Khởi Đầu `main.c` & Lưu Trữ Bất Khả Biến `node_store` (NVS Flash)

> **Mục tiêu bài học:** Hiểu trọn vẹn **100% từng dòng code** từ lúc vi điều khiển **`ESP32-H2-MINI-1-H4S`** vừa được cấp nguồn 3.3V, chạy vào hàm `app_main()`, đọc cấu hình biên dịch (`Kconfig` / `profiles`) để tự nhận diện mình là **Relay Router (Node 1, 2)** hay **Leaf Sleepy End Device (Node 3, 4, 5)**, cho tới cách module `node_store` mở bộ nhớ Flash **NVS (Non-Volatile Storage)** để tăng bộ đếm khởi động `boot_id` và khôi phục các tham số chu kỳ đo, chu kỳ báo cáo, ngưỡng cảnh báo nhiệt độ sau khi mất điện.

---

## 1. Bức Tranh Tổng Quan Kiến Trúc Khởi Động & NVS

Trước khi đọc từng dòng lệnh C, bạn hãy hình dung điều gì xảy ra bên trong con chip **ESP32-H2** khi cắm điện:

1. **ROM Bootloader (cố định trong silicon)** kiểm tra chân `GPIO9` (`BOOT`): nếu không bị kéo xuống `GND`, chip nhảy vào **2nd-Stage Bootloader** trong Flash.
2. **2nd-Stage Bootloader** đọc bảng phân vùng `partitions.csv` (gồm phân vùng `nvs` 24 KB tại địa chỉ `0x9000`, `factory` chứa code ứng dụng tại `0x10000`, và `zb_storage` 16 KB lưu khóa mạng Zigbee).
3. Hệ điều hành thời gian thực **FreeRTOS** khởi động, tự tạo một tác vụ nền tên là `main_task`, rồi gọi hàm **`void app_main(void)`** trong file `main/main.c` của chúng ta!

```mermaid
flowchart TD
    PWR["Cấp nguồn 3.3V cho ESP32-H2-MINI-1-H4S"] --> BOOT["ROM & 2nd-Stage Bootloader đọc partitions.csv"]
    BOOT --> RTOS["FreeRTOS khởi tạo Scheduler & tạo main_task"]
    RTOS --> APPMAIN["app_main() trong node/main/main.c"]
    APPMAIN --> NVSINIT["nvs_flash_init(): Khởi tạo phân vùng Flash NVS"]
    NVSINIT -->|"Lỗi đầy trang hoặc đổi version"| ERASE["nvs_flash_erase() rồi nvs_flash_init() lại"]
    NVSINIT -->|"ESP_OK"| ROLE["Kiểm tra #ifdef CONFIG_ZB_ZED để xác định is_relay"]
    ERASE --> ROLE
    ROLE --> CFG["Đóng gói struct node_app_init_t app_cfg trên Stack"]
    CFG --> START["node_app_start(&app_cfg)"]
    START --> STORE["node_store_init_and_load(&s_cfg): Mở namespace 'wsn_node'"]
    STORE --> BOOTID["Đọc boot_id cũ -> Tăng +1 -> Lưu lại vào NVS"]
    BOOTID --> PARAMS["Đọc rep_s, smp_s, hi_c100, lo_c100 (nếu có thì ghi đè mặc định)"]
    PARAMS --> COMMIT["nvs_commit(h) & nvs_close(h) -> Bắt đầu chạy cảm biến + Zigbee"]
```

### Tại sao cùng 1 bộ mã nguồn lại nạp được cho cả 5 Node (2 Relay + 3 Leaf)?
Trong thư mục `firmware/node/`, dự án sử dụng hệ thống **Build Profiles** (`profiles/relay1.defaults`, `relay2.defaults`, `leaf3.defaults`, `leaf4.defaults`, `leaf5.defaults`) kết hợp với menu cấu hình `main/Kconfig.projbuild`:
- Khi build cho **Node 1, 2 (Relay Router)**: file `relay1.defaults` bật `CONFIG_ZB_ZCZR=y` (không định nghĩa `CONFIG_ZB_ZED`), tắt ngủ `CONFIG_PM_ENABLE=n` để bộ thu RF luôn thức chuyển tiếp gói tin multi-hop.
- Khi build cho **Node 3, 4, 5 (Leaf Sleepy End Device)**: file `leaf3.defaults` bật `CONFIG_ZB_ZED=y` và bật `CONFIG_PM_ENABLE=y` để ngủ Light Sleep tiết kiệm pin.
- Nhờ các chỉ thị tiền xử lý `#ifdef CONFIG_ZB_ZED`, trình biên dịch GCC sẽ tự chọn đúng nhánh code cho từng vai trò ngay lúc biên dịch!

---

## 2. Giải Thích Hệ Thống Build CMake Của Dự Án (`CMakeLists.txt`)

Người mới học ESP-IDF thường thắc mắc: *"Làm sao trình biên dịch biết dự án gồm những file `.c` và thư viện nào?"*. Câu trả lời nằm ở các file `CMakeLists.txt`.

### 2.1. File gốc `firmware/node/CMakeLists.txt` (Dòng 1–9)

```cmake
cmake_minimum_required(VERSION 3.16)

set(EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../components"
    "${CMAKE_CURRENT_LIST_DIR}/components"
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(wsn_zigbee_node)
```

- **Dòng 1 (`cmake_minimum_required(VERSION 3.16)`):** Yêu cầu công cụ CMake phiên bản tối thiểu `3.16` (chuẩn của ESP-IDF v5.x).
- **Dòng 3–6 (`set(EXTRA_COMPONENT_DIRS ...)`):** Báo cho ESP-IDF tìm các module (component) tự viết ở **2 nơi**:
  1. `"${CMAKE_CURRENT_LIST_DIR}/../components"`: thư mục `firmware/components` dùng chung giữa cả **Node** và **Gateway** (chứa `wsn_proto` đóng gói bản tin + CRC8 và `wsn_backoff` thuật toán chống va chạm BEB).
  2. `"${CMAKE_CURRENT_LIST_DIR}/components"`: thư mục `firmware/node/components` riêng của Node cảm biến (chứa `node_store`, `board`, `mcp9808`, `node_zb`, `node_app`).
- **Dòng 8 (`include($ENV{IDF_PATH}/tools/cmake/project.cmake)`):** Nạp bộ khung biên dịch chuẩn của ESP-IDF từ biến môi trường `IDF_PATH`.
- **Dòng 9 (`project(wsn_zigbee_node)`):** Đặt tên file nhị phân đầu ra là `wsn_zigbee_node.bin` / `wsn_zigbee_node.elf`.

### 2.2. File `firmware/node/main/CMakeLists.txt` (Dòng 1–5)

```cmake
idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES nvs_flash node_app
)
```

- **Dòng 1–5 (`idf_component_register(...)`):** Đăng ký component chính `main` với ESP-IDF:
  - `SRCS "main.c"`: Danh sách file mã nguồn C cần biên dịch.
  - `INCLUDE_DIRS "."`: Thư mục chứa file header `.h` của riêng `main` (ở đây là thư mục hiện tại `.`).
  - `REQUIRES nvs_flash node_app`: Khai báo phụ thuộc. Nhờ dòng này, `main.c` mới được phép `#include "nvs_flash.h"` (thư viện NVS của ESP-IDF) và `#include "node_app.h"` (component máy trạng thái ứng dụng của chúng ta).

---

## 3. Giải Thích Từng Dòng File `node/main/main.c` (Dòng 1–48)

File `main.c` dài đúng **48 dòng** (gồm cả dòng trống), đóng vai trò **"nhạc trưởng khởi động"**. Chúng ta sẽ mổ xẻ không sót một dòng nào!

### 3.1. Cụm Dòng 1–7: Khai báo thư viện (`#include`) và nhãn Log (`TAG`)

```c
// Dòng 1–7 của node/main/main.c
#include "esp_err.h"
#include "esp_log.h"
#include "nvs_flash.h"
#include "node_app.h"

static const char *TAG = "wsn_node_main";
```

#### Giải thích từng dòng:
- **Dòng 1 (`#include "esp_err.h"`):** Nạp định nghĩa kiểu mã lỗi chuẩn `esp_err_t` (bản chất là `int32_t`, trong đó `ESP_OK = 0` là thành công, các số khác `0` là mã lỗi) và macro kiểm tra lỗi `ESP_ERROR_CHECK(...)`.
- **Dòng 2 (`#include "esp_log.h"`):** Nạp các macro in nhật ký ra cổng USB Serial/UART như `ESP_LOGI` (Info - màu xanh lá), `ESP_LOGW` (Warning - màu vàng), `ESP_LOGE` (Error - màu đỏ).
- **Dòng 3 (`#include "nvs_flash.h"`):** Nạp các hàm quản lý phân vùng Flash NVS ở mức vật lý (`nvs_flash_init`, `nvs_flash_erase`).
- **Dòng 4 (`#include "node_app.h"`):** Nạp cấu trúc `node_app_init_t` và hàm `node_app_start()` để bàn giao quyền điều khiển cho tầng ứng dụng WSN.
- **Dòng 5:** Dòng trống phân tách vùng `#include` và vùng biến mức file cho dễ đọc.
- **Dòng 6 (`static const char *TAG = "wsn_node_main";`):** Đây là mẫu khai báo kinh điển xuất hiện ở dòng đầu của **mọi file `.c` trong ESP-IDF**. Hãy bóc tách từng từ khóa cho người mới học:
  - **`"wsn_node_main"`**: Là một chuỗi ký tự cố định (string literal) kết thúc bằng byte `'\0'`, được trình biên dịch đặt trong vùng nhớ **Flash Read-Only (`.rodata`)**, không tốn RAM cho nội dung chuỗi.
  - **`char *TAG`**: `TAG` là một **biến con trỏ kiểu ký tự**, lưu địa chỉ ô nhớ của chữ cái đầu tiên `'w'` của chuỗi `"wsn_node_main"`.
  - **`const`** (viết trước `char *`): Đọc là *"pointer to constant char"* — nghĩa là dữ liệu mà `TAG` trỏ tới là **hằng số không được phép sửa** (nếu bạn vô tình gõ `TAG[0] = 'X';`, trình biên dịch sẽ báo lỗi ngay để bảo vệ vùng nhớ Flash).
  - **`static`** (ở ngoài mọi hàm — cấp độ file): Giới hạn **phạm vi hiển thị (internal linkage)** của biến `TAG` chỉ nằm gọn bên trong file `main.c` này! Vì cả `board.c`, `mcp9808.c`, `node_zb.c`, `node_app.c` đều đặt tên biến là `TAG`, nếu **không có `static`**, trình liên kết (Linker) sẽ báo lỗi *"multiple definition of `TAG`"*. Trong lập trình C nhúng, `static` ở đầu file chính là cách tạo thuộc tính **`private`** giống như lập trình hướng đối tượng (OOP)!
  - **Quy ước đặt tên `TAG`:** Viết hoa toàn bộ vì đây là hằng nhãn định danh module khi in log, ví dụ `I (325) wsn_node_main: ...`.
- **Dòng 7:** Dòng trống trước khi vào hàm `app_main`.

---

### 3.2. Cụm Dòng 8–16: Hàm `app_main` và Khởi tạo Phân vùng Flash NVS

```c
// Dòng 8–16 của node/main/main.c
void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);
```

#### Giải thích từng dòng & kiến thức nền tảng:
- **Dòng 8–9 (`void app_main(void) {`):**
  - Trong C chuẩn trên máy tính (PC), chương trình bắt đầu ở `int main(int argc, char *argv[])`. Nhưng trên **ESP-IDF**, hàm `main()` đã do framework viết sẵn để khởi tạo xung nhịp CPU, bộ nhớ, Watchdog và hệ điều hành FreeRTOS, sau đó FreeRTOS mới gọi `app_main(void)`.
  - Từ khóa `void` đầu tiên: hàm không trả về giá trị nào. Từ khóa `(void)` trong ngoặc: hàm không nhận bất kỳ tham số nào (trong C, viết `(void)` chặt chẽ hơn `()`, vì `()` trong C cũ có nghĩa là "chấp nhận tham số bất kỳ").
  - Một đặc điểm cực hay của `app_main`: khi `app_main()` chạy đến dấu `}` cuối cùng và kết thúc, FreeRTOS sẽ tự động xóa `main_task` để **giải phóng RAM stack của `main_task`**, trong khi các task con do ta tạo ra (`zb_main`, `wsn_node_app`) vẫn tiếp tục sống và chạy mãi mãi!
- **Dòng 10 (`esp_err_t ret = nvs_flash_init();`):**
  - Gọi hàm thư viện ESP-IDF `nvs_flash_init()` để khởi tạo phân vùng mặc định có tên `"nvs"` (được khai báo ở dòng 2 của `partitions.csv`: địa chỉ `0x9000`, kích thước `0x6000` = 24 KB).
  - **Tại sao phải khởi tạo NVS đầu tiên?** Vì trên ESP32-H2, không chỉ module `node_store` của ta cần NVS, mà cả phần cứng **RF PHY Calibration** (hiệu chuẩn tần số vô tuyến 2.4 GHz IEEE 802.15.4) và **Zigbee Stack** cũng cần NVS đã sẵn sàng.
  - Kết quả trả về được lưu vào biến cục bộ `ret` có kiểu `esp_err_t` (`int32_t`).
- **Dòng 11 (`if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {`):**
  - Kiểm tra 2 tình huống đặc biệt bằng toán tử `||` (HOẶC logic):
    1. `ESP_ERR_NVS_NO_FREE_PAGES`: Phân vùng NVS bị cắt cụt hoặc toàn bộ các trang 4 KB trong NVS bị kẹt trạng thái cũ không còn trang trống để gom rác (wear-leveling).
    2. `ESP_ERR_NVS_NEW_VERSION_FOUND`: Trước đó chip từng nạp firmware dùng định dạng NVS phiên bản cũ không tương thích.
- **Dòng 12 (`ESP_ERROR_CHECK(nvs_flash_erase());`):**
  - Nếu rơi vào 1 trong 2 lỗi trên, ta gọi `nvs_flash_erase()` để xóa sạch phân vùng `"nvs"` về toàn bit `1` (`0xFF` — trạng thái trắng của bộ nhớ NOR Flash).
  - **Macro `ESP_ERROR_CHECK(x)` hoạt động thế nào?** Nó đánh giá biểu thức `x`:
    - Nếu `x == ESP_OK` (`0`): chương trình chạy tiếp bình thường.
    - Nếu `x != ESP_OK`: nó in ra tên lỗi, số dòng code, tên file, rồi gọi `abort()` để **khởi động lại vi điều khiển** thay vì để hệ thống chạy tiếp trong trạng thái hỏng ngầm!
- **Dòng 13–14 (`ret = nvs_flash_init(); }`):** Sau khi xóa trắng xong, gọi lại `nvs_flash_init()` một lần nữa để format phân vùng NVS sạch sẽ và gán mã trả về mới vào `ret`.
- **Dòng 15 (`ESP_ERROR_CHECK(ret);`):** Xác nhận chắc chắn `ret == ESP_OK`. Nếu chip hỏng Flash phần cứng khiến lần init thứ 2 vẫn lỗi, chip sẽ dừng và báo lỗi rõ ràng qua UART.
- **Dòng 16:** Dòng trống ngăn cách bước khởi tạo NVS với bước đọc cấu hình Node.

---

### 3.3. Cụm Dòng 17–40: Rẽ Nhánh Tiền Xử Lý `#ifdef` và Khởi Tạo Struct `app_cfg`

```c
// Dòng 17–40 của node/main/main.c
#ifdef CONFIG_ZB_ZED
    const bool is_relay = false;
#else
    const bool is_relay = true;
#endif

    node_app_init_t app_cfg = {
        .node_id = (uint8_t)CONFIG_WSN_NODE_ID,
        .is_relay = is_relay,
        .zb_channel = (uint8_t)CONFIG_WSN_ZB_CHANNEL,
        .zb_tx_power_dbm = (int8_t)CONFIG_WSN_ZB_TX_POWER_DBM,
        .default_report_s = (uint16_t)CONFIG_WSN_DEFAULT_REPORT_PERIOD_S,
        .default_sample_s = (uint16_t)CONFIG_WSN_DEFAULT_SAMPLE_PERIOD_S,
        .default_high_c100 = (int16_t)CONFIG_WSN_DEFAULT_ALERT_HIGH_C100,
        .default_low_c100 = (int16_t)CONFIG_WSN_DEFAULT_ALERT_LOW_C100,
        .max_app_retries = (uint8_t)CONFIG_WSN_MAX_APP_RETRIES,
        .ack_timeout_ms = (uint32_t)CONFIG_WSN_ACK_TIMEOUT_MS,
#ifdef CONFIG_WSN_ALLOW_MOCK_SENSOR
        .allow_mock_sensor = true,
#else
        .allow_mock_sensor = false,
#endif
    };
```

#### Giải thích chi tiết từng dòng:
- **Dòng 17–21 (`#ifdef CONFIG_ZB_ZED ... #else ... #endif`):**
  - Dấu `#` mở đầu một **chỉ thị tiền xử lý (Preprocessor Directive)** — nó chạy **trước khi** code C được dịch sang mã máy!
  - Nếu file cấu hình (`sdkconfig`, sinh ra từ `profiles/leaf3.defaults`) có bật `CONFIG_ZB_ZED=y` (Zigbee End Device), trình biên dịch chỉ giữ lại dòng 18: `const bool is_relay = false;`.
  - Ngược lại, khi build với `profiles/relay1.defaults` (`CONFIG_ZB_ZCZR=y`), `CONFIG_ZB_ZED` không tồn tại, nên trình biên dịch chỉ giữ lại dòng 20: `const bool is_relay = true;`.
  - Từ khóa `const` trước `bool`: đảm bảo biến `is_relay` không bao giờ bị sửa nhầm trong suốt hàm `app_main`.
- **Dòng 23 (`node_app_init_t app_cfg = {`):**
  - Tạo một biến cấu trúc tên `app_cfg` có kiểu `node_app_init_t` (được định nghĩa trong `node_app.h`) nằm trên vùng nhớ **Stack** của `main_task`.
  - Cú pháp `.ten_truong = gia_tri` gọi là **Designated Initializer** (chuẩn C99): gán đích danh từng trường theo tên thay vì theo thứ tự mù quáng, giúp code cực kỳ an toàn và tự giải thích! Any trường nào không liệt kê (nếu có) sẽ tự động được gán `0`.
- **Dòng 24–33 (Ép kiểu tường minh `(type)CONFIG_...` từ `Kconfig.projbuild`):**
  - Trong `Kconfig.projbuild`, mọi hằng số `CONFIG_WSN_*` được sinh ra trong file `sdkconfig.h` dưới dạng số nguyên kiểu `int` mặc định (ví dụ `#define CONFIG_WSN_NODE_ID 1`). Việc ép kiểu tường minh giúp tránh mọi cảnh báo thu hẹp kiểu dữ liệu (narrowing conversion warning) và thể hiện rõ kích thước bit:
    - **Dòng 24 (`.node_id = (uint8_t)CONFIG_WSN_NODE_ID`):** Mã định danh logic của Node (`1..5`), vừa đủ 1 byte không dấu (`0..255`).
    - **Dòng 25 (`.is_relay = is_relay`):** `true` cho Node 1, 2 (Router); `false` cho Node 3, 4, 5 (Leaf).
    - **Dòng 26 (`.zb_channel = (uint8_t)CONFIG_WSN_ZB_CHANNEL`):** Kênh tần số IEEE 802.15.4 (mặc định kênh `25` = `2475 MHz`, nằm tách biệt khỏi kênh Wi-Fi 1, 6, 11 để giảm nhiễu giao thoa 2.4 GHz).
    - **Dòng 27 (`.zb_tx_power_dbm = (int8_t)CONFIG_WSN_ZB_TX_POWER_DBM`):** Công suất phát vô tuyến tính bằng `dBm`. **Tại sao phải dùng `int8_t` (có dấu `-128..+127`) mà không phải `uint8_t`?** Vì công suất phát dBm có thể mang **giá trị âm**! Ví dụ `-12 dBm` hoặc `-6 dBm` khi giảm công suất trên bàn thí nghiệm để ép Node Leaf phải đi vòng 2-hop qua Relay (bài test T3/T6).
    - **Dòng 28 (`.default_report_s = (uint16_t)CONFIG_WSN_DEFAULT_REPORT_PERIOD_S`):** Chu kỳ gửi bản tin Zigbee mặc định (mặc định `30` giây; kiểu `uint16_t` chứa được tới `65535` giây > `3600` giây tối đa).
    - **Dòng 29 (`.default_sample_s = (uint16_t)CONFIG_WSN_DEFAULT_SAMPLE_PERIOD_S`):** Chu kỳ đọc cảm biến MCP9808 mặc định (mặc định `10` giây — đọc 3 mẫu rồi lấy trung bình gửi 1 lần ở giây thứ 30!).
    - **Dòng 30–31 (`.default_high_c100`, `.default_low_c100` kiểu `int16_t`):** Ngưỡng cảnh báo nhiệt độ cao (`3500` = `35.00 °C`) và thấp (`1500` = `15.00 °C`). **Tại sao dùng `int16_t` đơn vị `0.01 °C` (centi-degree) thay vì `float`?**
      1. Nhiệt độ có thể âm (MCP9808 đo từ `-40.00 °C` = `-4000` đến `+125.00 °C` = `+12500`), nằm gọn hoàn hảo trong dải `int16_t` (`-32768 .. +32767`).
      2. Chỉ tốn **2 byte** thay vì **4 byte** của `float` — cực kỳ quý giá trong khung tin IEEE 802.15.4 tối đa 127 byte và trong bộ nhớ NVS!
      3. Không bị sai số biểu diễn dấu chấm động nhị phân IEEE-754.
    - **Dòng 32 (`.max_app_retries = (uint8_t)CONFIG_WSN_MAX_APP_RETRIES`):** Số lần phát lại tối đa ở tầng ứng dụng theo thuật toán Truncated BEB khi chưa nhận được ACK từ Gateway (mặc định `3` lần).
    - **Dòng 33 (`.ack_timeout_ms = (uint32_t)CONFIG_WSN_ACK_TIMEOUT_MS`):** Thời gian chờ ACK tối đa cho mỗi lần phát (mặc định `1800 ms`).
- **Dòng 34–39 (`#ifdef CONFIG_WSN_ALLOW_MOCK_SENSOR ...`):**
  - Trong `Kconfig`, tùy chọn kiểu `bool` khi bằng `n` sẽ **không được `#define`** (chứ không phải `#define ... 0`). Do đó bắt buộc phải kiểm tra bằng `#ifdef` để gán `.allow_mock_sensor = true` hoặc `false`. Trên mạch PCB thật đã hàn cảm biến `MCP9808-E/MS`, cờ này mặc định là `false` để nếu đứt dây I2C thì hệ thống báo cờ lỗi `WSN_FLAG_SENSOR_ERR` trung thực.

---

### 3.4. Cụm Dòng 41–48: In Banner Khởi Động và Khởi Chạy `node_app_start(&app_cfg)`

```c
// Dòng 41–48 của node/main/main.c
    ESP_LOGI(TAG, "==========================================================");
    ESP_LOGI(TAG, " EE4552 WSN Node #%u | Role: %s | MCU: ESP32-H2-MINI-1-H4S",
             app_cfg.node_id, is_relay ? "RELAY (Zigbee Router)" : "LEAF (Sleepy End Device)");
    ESP_LOGI(TAG, " Sensor: MCP9808-E/MS (I2C 0x18, SDA=IO10, SCL=IO11, ALERT=IO12)");
    ESP_LOGI(TAG, "==========================================================");

    ESP_ERROR_CHECK(node_app_start(&app_cfg));
}
```

#### Giải thích chi tiết từng dòng, toán tử `.` và toán tử lấy địa chỉ `&`:
- **Dòng 41–45 (`ESP_LOGI(TAG, ...)`):** In thông tin định danh rõ ràng ngay khi mở Serial Monitor:
  - **`app_cfg.node_id`** (Dòng 43): Ở đây `app_cfg` là **bản thân biến struct** (không phải con trỏ), nên ta dùng **dấu chấm (`.`)** để lấy giá trị trường `node_id` truyền vào đặc tả định dạng `%u` (unsigned integer).
  - **`is_relay ? "RELAY (Zigbee Router)" : "LEAF (Sleepy End Device)"`**: Toán tử điều kiện 3 ngôi (`điều_kiện ? giá_trị_nếu_đúng : giá_trị_nếu_sai`), trả về địa chỉ chuỗi tương ứng cho `%s`.
- **Dòng 47 (`ESP_ERROR_CHECK(node_app_start(&app_cfg));`):**
  - **Tại sao lại truyền `&app_cfg` (có dấu `&`) thay vì `app_cfg`?**
    - Dấu **`&`** là **toán tử lấy địa chỉ (Address-of Operator)**.
    - Nếu truyền `app_cfg` theo giá trị (pass-by-value), CPU phải chép toàn bộ các byte của cả struct sang vùng tham số của hàm `node_app_start`.
    - Khi truyền `&app_cfg`, CPU chỉ cần truyền **1 địa chỉ ô nhớ 32-bit (4 byte trên kiến trúc RISC-V 32-bit của ESP32-H2)** trỏ tới `app_cfg`. Bên trong `node_app_start(const node_app_init_t *init)`, từ khóa `const` cam kết hàm chỉ đọc cấu hình rồi sao chép vào biến tĩnh `s_init` của riêng nó (nên dù lát nữa `app_main` kết thúc ở dòng 48 làm vùng nhớ Stack của `app_cfg` bị thu hồi, `node_app` vẫn giữ bản sao an toàn trong `s_init`!).
- **Dòng 48 (`}`):** Kết thúc hàm `app_main()`. Lúc này `node_app_start` đã tạo xong các task FreeRTOS chạy ngầm (`zb_main` và `wsn_node_app`), nên `app_main` hoàn thành sứ mệnh và rút lui êm ái!

---

## 4. Giải Thích Module `node_store` — Lưu Trữ Cấu Hình & `boot_id` Trong NVS

Khi người dùng trên Web Dashboard đổi chu kỳ báo cáo từ `30s` xuống `15s` hoặc đổi ngưỡng cảnh báo lên `40.00 °C`, nếu Node bị rút nguồn rồi cắm lại mà quay về `30s` thì hệ thống WSN thực tế sẽ rất bất tiện. Hơn nữa, Gateway cần biết Node có vừa bị mất điện khởi động lại hay không thông qua số hiệu phiên khởi động **`boot_id`**. Module `node_store` giải quyết trọn vẹn bài toán đó!

### 4.1. File `node/components/node_store/CMakeLists.txt` (Dòng 1–5)

```cmake
// Dòng 1–5 của node/components/node_store/CMakeLists.txt
idf_component_register(
    SRCS "node_store.c"
    INCLUDE_DIRS "include"
    REQUIRES nvs_flash wsn_proto
)
```

- **`SRCS "node_store.c"`**: Biên dịch file nguồn `node_store.c`.
- **`INCLUDE_DIRS "include"`**: Mở công khai thư mục `include/` để các module khác (như `node_app`) chỉ cần viết `#include "node_store.h"`.
- **`REQUIRES nvs_flash wsn_proto`**: Cần `nvs_flash` để gọi API `nvs_open`, `nvs_get_*`, `nvs_set_*`, và cần `wsn_proto` để lấy hằng số giới hạn hợp lệ `WSN_REPORT_PERIOD_MIN_S` (`5s`), `WSN_REPORT_PERIOD_MAX_S` (`3600s`), `WSN_SAMPLE_PERIOD_MIN_S` (`2s`), `WSN_SAMPLE_PERIOD_MAX_S` (`600s`).

---

### 4.2. File Header `node/components/node_store/include/node_store.h` (Dòng 1–31)

```c
// Dòng 1–31 của node/components/node_store/include/node_store.h
#pragma once

#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint16_t boot_id;           /* Incremented on every power cycle */
    uint16_t report_period_s;   /* Periodic Zigbee report interval (s) */
    uint16_t sample_period_s;   /* Periodic MCP9808 sampling interval (s) */
    int16_t  alert_high_c100;   /* High temperature alert threshold (0.01 C) */
    int16_t  alert_low_c100;    /* Low temperature alert threshold (0.01 C) */
} node_runtime_cfg_t;

/**
 * @brief Initialize NVS namespace "wsn_node", increment boot_id, and load persisted config
 *        (falling back to defaults passed in *inout_cfg if keys are not yet present).
 */
esp_err_t node_store_init_and_load(node_runtime_cfg_t *inout_cfg);

/**
 * @brief Persist updated configuration parameters to NVS.
 */
esp_err_t node_store_save_cfg(const node_runtime_cfg_t *cfg);

#ifdef __cplusplus
}
#endif
```

#### Giải thích từng dòng cho người mới:
- **Dòng 1 (`#pragma once`):** Là "lính gác header" (Header Guard). Nếu một file `.c` vô tình `#include "node_store.h"` trực tiếp lẫn gián tiếp qua file khác 2 lần, `#pragma once` chặn không cho chép nội dung lần thứ 2, tránh lỗi khai báo trùng kiểu `node_runtime_cfg_t`.
- **Dòng 3–4:** `#include <stdint.h>` để dùng các kiểu số nguyên chuẩn kích thước cố định (`uint16_t`, `int16_t`), và `#include "esp_err.h"` để dùng kiểu trả về `esp_err_t`.
- **Dòng 6–8 & Dòng 29–31 (`#ifdef __cplusplus extern "C" { #endif`):** Nếu sau này có file C++ (`.cpp`) nào gọi thư viện C này, `extern "C"` tắt cơ chế *Name Mangling* (đổi tên hàm) của trình biên dịch C++, giúp C và C++ liên kết (link) với nhau trơn tru.
- **Dòng 10–16 (`typedef struct { ... } node_runtime_cfg_t;`):**
  - Định nghĩa kiểu dữ liệu mới tên là `node_runtime_cfg_t` (hậu tố **`_t`** là quy ước chuẩn POSIX/ESP-IDF báo hiệu đây là một *Type* được định nghĩa bằng `typedef`).
  - Gồm đúng 5 trường cấu hình động (có thể thay đổi trong lúc chạy, khác với `node_app_init_t` là cấu hình tĩnh lúc khởi tạo):
    - `uint16_t boot_id`: Số thứ tự lần khởi động (`1, 2, 3...`). Kết hợp cặp `(boot_id, seq)` giúp Gateway/Backend phát hiện chính xác gói tin trùng lặp (duplicate) ngay cả khi Node vừa reset làm `seq` quay lại từ `1`!
    - `uint16_t report_period_s`: Chu kỳ gửi báo cáo Zigbee (giây).
    - `uint16_t sample_period_s`: Chu kỳ lấy mẫu MCP9808 (giây).
    - `int16_t alert_high_c100`: Ngưỡng nhiệt độ cao (`0.01 °C`).
    - `int16_t alert_low_c100`: Ngưỡng nhiệt độ thấp (`0.01 °C`).
- **Dòng 22 vs Dòng 27 — Hãy chú ý sự khác biệt cực kỳ tinh tế giữa 2 con trỏ tham số:**
  - `esp_err_t node_store_init_and_load(node_runtime_cfg_t *inout_cfg);` -> **KHÔNG có `const`!** Tên biến đặt là `inout_cfg` (viết tắt của **In-Out Configuration**): trước khi gọi hàm, bên gọi (`node_app.c`) nạp sẵn các giá trị mặc định vào struct rồi đưa địa chỉ cho hàm; hàm vừa **đọc (In)**, vừa **ghi đè giá trị từ NVS và `boot_id` mới vào chính vùng nhớ đó (Out)**.
  - `esp_err_t node_store_save_cfg(const node_runtime_cfg_t *cfg);` -> **CÓ `const`!** Vì hàm lưu NVS chỉ cần **đọc** dữ liệu từ struct để ghi xuống Flash chứ tuyệt đối không được phép làm thay đổi struct của bên gọi.

---

### 4.3. File Thực Thi `node/components/node_store/node_store.c` (Dòng 1–78)

Chúng ta chia file `node_store.c` (78 dòng) thành 3 cụm logic liên tiếp.

#### Cụm 1: Dòng 1–22 — `#include`, Namespace NVS và Mở Phiên Làm Việc `nvs_open`

```c
// Dòng 1–22 của node/components/node_store/node_store.c
#include "node_store.h"
#include "esp_log.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "wsn_proto.h"

static const char *TAG = "node_store";
#define NVS_NS "wsn_node"

esp_err_t node_store_init_and_load(node_runtime_cfg_t *inout_cfg)
{
    if (!inout_cfg) {
        return ESP_ERR_INVALID_ARG;
    }

    nvs_handle_t h;
    esp_err_t err = nvs_open(NVS_NS, NVS_READWRITE, &h);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open failed: %s", esp_err_to_name(err));
        return err;
    }
```

- **Dòng 1–5:** Nạp header của chính module (`node_store.h`), log (`esp_log.h`), API đọc/ghi cặp Key-Value của NVS (`nvs.h`), quản lý Flash NVS (`nvs_flash.h`) và hằng số giao thức (`wsn_proto.h`).
- **Dòng 7 (`static const char *TAG = "node_store";`):** Biến tĩnh nội bộ file dùng làm nhãn log `[node_store]`.
- **Dòng 8 (`#define NVS_NS "wsn_node"`):** Đặt tên **Namespace (Không gian tên)** trong NVS là `"wsn_node"` (tối đa 15 ký tự trong ESP-IDF NVS). Namespace giống như một "thư mục riêng" trong NVS để các khóa `"boot_id"`, `"rep_s"` của ta không bao giờ đụng độ với các khóa nội bộ của Wi-Fi/PHY/Zigbee!
- **Dòng 10–14 (`if (!inout_cfg) { return ESP_ERR_INVALID_ARG; }`):**
  - **Phòng vệ con trỏ `NULL` (Defensive Programming):** Trong C, `!inout_cfg` tương đương `inout_cfg == NULL` (địa chỉ `0x00000000`). Nếu ai đó truyền nhầm `NULL` mà ta cố tình truy cập `inout_cfg->boot_id`, chip sẽ gặp lỗi **Load/Store Access Fault (Guru Meditation Panic)** và treo/reset ngay lập tức. Kiểm tra và trả về `ESP_ERR_INVALID_ARG` giúp hàm an toàn tuyệt đối.
- **Dòng 16–21 (`nvs_handle_t h; esp_err_t err = nvs_open(NVS_NS, NVS_READWRITE, &h);`):**
  - **`nvs_handle_t h`**: Là một **Opaque Handle** (tay cầm ẩn — bên dưới là số nguyên `uint32_t` đại diện cho phiên mở NVS trong bảng quản lý của ESP-IDF). Bạn không cần biết cấu trúc nội bộ của NVS, chỉ cần cầm chiếc "chìa khóa" `h` này để đọc/ghi.
  - **Tại sao phải truyền `&h` vào `nvs_open`?** Vì trong C mọi tham số đều truyền theo giá trị! Hàm `nvs_open` đã dùng giá trị trả về (`return`) cho mã lỗi `esp_err_t`, nên muốn trả chiếc chìa khóa mới tạo ra ngoài biến `h` của ta, ta phải đưa **địa chỉ `&h`** để `nvs_open` ghi mã tay cầm vào đúng ô nhớ của `h`!
  - `NVS_READWRITE`: Mở ở chế độ vừa đọc vừa ghi (nếu namespace `"wsn_node"` chưa từng tồn tại ở lần nạp code đầu tiên, `NVS_READWRITE` sẽ tự động tạo mới namespace đó; còn `NVS_READONLY` sẽ báo lỗi `ESP_ERR_NVS_NOT_FOUND`).
  - `esp_err_to_name(err)`: Đổi mã số lỗi (ví dụ `0x1101`) thành chuỗi chữ dễ hiểu (ví dụ `"ESP_ERR_NVS_NOT_INITIALIZED"`).

---

#### Cụm 2: Dòng 23–59 — Tăng `boot_id`, Đọc Cấu Hình Key-Value và `nvs_commit`

```c
// Dòng 23–59 của node/components/node_store/node_store.c
    uint16_t boot_id = 0;
    if (nvs_get_u16(h, "boot_id", &boot_id) != ESP_OK) {
        boot_id = 0;
    }
    boot_id++;
    if (boot_id == 0) {
        boot_id = 1;
    }
    ESP_ERROR_CHECK(nvs_set_u16(h, "boot_id", boot_id));
    inout_cfg->boot_id = boot_id;

    uint16_t u16_val = 0;
    int16_t i16_val = 0;

    if (nvs_get_u16(h, "rep_s", &u16_val) == ESP_OK &&
        u16_val >= WSN_REPORT_PERIOD_MIN_S && u16_val <= WSN_REPORT_PERIOD_MAX_S) {
        inout_cfg->report_period_s = u16_val;
    }
    if (nvs_get_u16(h, "smp_s", &u16_val) == ESP_OK &&
        u16_val >= WSN_SAMPLE_PERIOD_MIN_S && u16_val <= WSN_SAMPLE_PERIOD_MAX_S) {
        inout_cfg->sample_period_s = u16_val;
    }
    if (nvs_get_i16(h, "hi_c100", &i16_val) == ESP_OK) {
        inout_cfg->alert_high_c100 = i16_val;
    }
    if (nvs_get_i16(h, "lo_c100", &i16_val) == ESP_OK) {
        inout_cfg->alert_low_c100 = i16_val;
    }

    ESP_ERROR_CHECK(nvs_commit(h));
    nvs_close(h);

    ESP_LOGI(TAG, "Loaded NVS: boot_id=%u, report=%us, sample=%us, high=%.2fC, low=%.2fC",
             inout_cfg->boot_id, inout_cfg->report_period_s, inout_cfg->sample_period_s,
             inout_cfg->alert_high_c100 / 100.0f, inout_cfg->alert_low_c100 / 100.0f);
    return ESP_OK;
}
```

#### Giải thích cực kỳ chi tiết từng đoạn:
- **Dòng 23–30 (Cơ chế tăng đơn điệu `boot_id` và chống tràn số 16-bit):**
  - `nvs_get_u16(h, "boot_id", &boot_id)`: Tìm khóa `"boot_id"` kiểu `uint16_t` trong namespace `"wsn_node"` và ghi kết quả vào địa chỉ `&boot_id`.
  - Ở lần bật nguồn đầu tiên trong đời sau khi nạp chip, khóa `"boot_id"` chưa tồn tại -> hàm trả về `ESP_ERR_NVS_NOT_FOUND` (`!= ESP_OK`) -> ta giữ `boot_id = 0`.
  - `boot_id++;`: Tăng lên `1` (lần đầu), `2` (lần thứ hai), `3` (lần thứ ba)...
  - **Tại sao có dòng 28–30 (`if (boot_id == 0) { boot_id = 1; }`)?** Vì `boot_id` là số không dấu 16-bit (`0 .. 65535`). Giả sử Node khởi động lại tới lần thứ `65535` (`0xFFFF`), khi `boot_id++` lần kế tiếp nó sẽ tràn vòng về `0`! Mà giá trị `0` thường dùng làm trạng thái "chưa khởi tạo", nên ta nhảy thẳng qua `1` để đảm bảo `boot_id` hợp lệ luôn `>= 1`.
- **Dòng 31–32 (`nvs_set_u16` và toán tử mũi tên `->`):**
  - `nvs_set_u16(h, "boot_id", boot_id)`: Ở đây ta chỉ cần đưa **giá trị** `boot_id` (không cần `&boot_id`) vì hàm `set` chỉ đọc giá trị để chuẩn bị ghi xuống NVS.
  - **`inout_cfg->boot_id = boot_id;`**: Vì `inout_cfg` là **con trỏ trỏ tới struct** (`node_runtime_cfg_t *`), ta dùng toán tử **mũi tên `->`** (viết tắt của `(*inout_cfg).boot_id`) để đi theo địa chỉ con trỏ tới vùng nhớ struct `s_cfg` gốc của `node_app` và cập nhật trường `boot_id`!
- **Dòng 34–50 (Đọc có kiểm chứng phạm vi & cơ chế Fallback thông minh):**
  - Hãy nhìn cách đọc `"rep_s"` (Dòng 37–40):
    1. Đọc vào biến tạm `u16_val` trước (`&u16_val`), **chưa ghi thẳng vào `inout_cfg->report_period_s` ngay**!
    2. Toán tử `&&` có tính chất **đánh giá ngắn mạch (short-circuit evaluation)**: Chỉ khi `nvs_get_u16(...) == ESP_OK` (tức là trong Flash đã từng lưu cấu hình từ xa) VÀ giá trị nằm trong khoảng an toàn `[5 .. 3600]` giây thì mới gán `inout_cfg->report_period_s = u16_val;`.
    3. Nếu khóa `"rep_s"` chưa có trong NVS (Node mới xuất xưởng), lệnh `if` sai -> `inout_cfg->report_period_s` **giữ nguyên giá trị mặc định** (`30s`) mà `node_app_start` đã nạp sẵn trước khi gọi hàm!
  - Tương tự cho `"smp_s"` (`[2 .. 600]` giây), `"hi_c100"` và `"lo_c100"` (dùng `nvs_get_i16` vì ngưỡng nhiệt độ là số **có dấu `int16_t`**, có thể âm như `-1000` = `-10.00 °C`).
  - **Tại sao tên khóa NVS lại viết ngắn gọn là `"rep_s"`, `"smp_s"`, `"hi_c100"`, `"lo_c100"`?** Vì kiến trúc NVS của ESP-IDF quy định mỗi entry cố định 32 byte, trong đó **tên khóa (Key) tối đa chỉ được 15 ký tự ASCII** (kèm 1 byte `'\0'` là 16 byte)! Đặt tên ngắn dưới 15 ký tự là quy tắc bắt buộc khi lập trình NVS trên ESP32.
- **Dòng 52–53 (`nvs_commit(h)` và `nvs_close(h)`):**
  - Các lệnh `nvs_set_*` ở trên có thể mới chỉ nằm ở bộ đệm RAM. **`nvs_commit(h)`** ép hệ thống ghi thật sự xuống chip Flash vật lý ngay lập tức.
  - **`nvs_close(h)`** đóng phiên làm việc, giải phóng bộ nhớ quản lý handle `h` (tránh rò rỉ bộ nhớ — memory leak).
- **Dòng 55–57 (Chia `100.0f` khi in Log):**
  - `inout_cfg->alert_high_c100 / 100.0f`: Hậu tố **`f`** biến `100.0f` thành số thực `float` 32-bit. Nếu bạn chia nguyên `3550 / 100`, C sẽ cắt bỏ phần thập phân thành số nguyên `35`! Chia cho `100.0f` ép C thực hiện phép chia số thực ra `35.50`, hiển thị đẹp với `%.2fC` (`35.50C`).

```mermaid
sequenceDiagram
    participant App as node_app_start() (s_cfg trên RAM)
    participant Store as node_store_init_and_load(inout_cfg)
    participant NVS as Phân vùng Flash NVS ("wsn_node")

    Note over App: Nạp sẵn mặc định vào s_cfg:<br/>rep=30s, smp=10s, hi=3500, lo=1500
    App->>Store: Truyền địa chỉ &s_cfg vào con trỏ inout_cfg
    Store->>NVS: nvs_open("wsn_node", NVS_READWRITE, &h)
    Store->>NVS: nvs_get_u16(h, "boot_id", &boot_id)
    Note over Store: boot_id++ (nếu tràn về 0 thì gán 1)
    Store->>NVS: nvs_set_u16(h, "boot_id", boot_id)
    Store->>App: inout_cfg->boot_id = boot_id
    Store->>NVS: nvs_get_u16/i16 ("rep_s", "smp_s", "hi_c100", "lo_c100")
    Note over Store,App: Khóa nào tồn tại & hợp lệ -> ghi đè vào *inout_cfg<br/>Khóa nào chưa có -> giữ nguyên mặc định ban đầu!
    Store->>NVS: nvs_commit(h) + nvs_close(h)
```

---

#### Cụm 3: Dòng 61–78 — Hàm Lưu Cấu Hình Mới `node_store_save_cfg`

```c
// Dòng 61–78 của node/components/node_store/node_store.c
esp_err_t node_store_save_cfg(const node_runtime_cfg_t *cfg)
{
    if (!cfg) {
        return ESP_ERR_INVALID_ARG;
    }
    nvs_handle_t h;
    esp_err_t err = nvs_open(NVS_NS, NVS_READWRITE, &h);
    if (err != ESP_OK) {
        return err;
    }
    nvs_set_u16(h, "rep_s", cfg->report_period_s);
    nvs_set_u16(h, "smp_s", cfg->sample_period_s);
    nvs_set_i16(h, "hi_c100", cfg->alert_high_c100);
    nvs_set_i16(h, "lo_c100", cfg->alert_low_c100);
    err = nvs_commit(h);
    nvs_close(h);
    return err;
}
```

- **Dòng 61–65:** Nhận con trỏ chỉ-đọc `const node_runtime_cfg_t *cfg` (khi Node nhận được gói lệnh `WSN_CMD_SET_CONFIG` qua sóng Zigbee từ Gateway) và kiểm tra chống `NULL`.
- **Dòng 66–70:** Mở lại namespace `"wsn_node"` ở chế độ `NVS_READWRITE`. Nếu lỗi thì trả về mã lỗi mềm (`return err;`) thay vì `ESP_ERROR_CHECK` làm reset chip, để Node vẫn tiếp tục chạy với cấu hình mới trên RAM.
- **Dòng 71–74:** Ghi cả 4 tham số `cfg->report_period_s`, `cfg->sample_period_s`, `cfg->alert_high_c100`, `cfg->alert_low_c100` vào NVS.
  - *Mẹo hay của thư viện ESP-IDF NVS:* Bên dưới hàm `nvs_set_u16` / `nvs_set_i16`, ESP-IDF tự động so sánh giá trị mới với giá trị đang nằm trong Flash. Nếu trường nào **không thay đổi**, NVS **bỏ qua không ghi lại vào Flash**, giúp kéo dài tuổi thọ chu kỳ xóa/ghi (~100.000 lần) của bộ nhớ NOR Flash!
  - Lưu ý ta **không chạm vào `"boot_id"`** ở hàm này, vì `boot_id` chỉ được tăng khi khởi động lại nguồn.
- **Dòng 75–77:** Gọi `nvs_commit(h)` để chốt dữ liệu xuống Flash, đóng handle bằng `nvs_close(h)` (dù `commit` thành công hay thất bại vẫn luôn phải `close`!), rồi trả kết quả `err` về cho tầng ứng dụng.

---

## 5. Tổng Kết Kiến Thức C Nhúng Rút Ra Từ Bài 01

| Khái niệm trong code | Ý nghĩa cốt lõi cho người mới học |
| :--- | :--- |
| `static const char *TAG` | Con trỏ hằng chuỗi có phạm vi nội bộ file (`private`), tránh đụng tên giữa các file `.c` khi Linker ghép chương trình. |
| `#ifdef CONFIG_...` | Nhánh biên dịch có điều kiện: cho phép dùng chung 1 source code cho cả Relay Router và Leaf Sleepy End Device. |
| `app_cfg.node_id` vs `cfg->report_period_s` | Dùng dấu chấm **`.`** khi biến là bản thân `struct`; dùng mũi tên **`->`** khi biến là **con trỏ** trỏ tới `struct`. |
| Truyền `&app_cfg`, `&s_cfg`, `&h` | Toán tử **`&`** lấy địa chỉ vùng nhớ: vừa tránh copy cả struct tốn Stack, vừa cho phép hàm con ghi kết quả đầu ra vào biến của hàm cha. |
| `int16_t` đơn vị `0.01 °C` (`c100`) | Kỹ thuật số thực dấu phẩy tĩnh (Fixed-Point): tiết kiệm 50% dung lượng so với `float` và không có sai số làm tròn nhị phân. |
| `nvs_set_*` + `nvs_commit` + `nvs_close` | Quy trình 3 bước chuẩn mực với bộ nhớ Flash NVS: ghi đệm -> chốt xuống Flash vật lý -> giải phóng handle. |
