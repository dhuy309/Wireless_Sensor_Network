# Bài 02: Tầng Trừu Tượng Phần Cứng `board` (HAL) — GPIO, Nút Nhấn Chống Dội & Timer Nháy LED Non-Blocking

> **Mục tiêu bài học:** Hiểu thấu đáo **100% từng dòng code** của component `board` (`CMakeLists.txt`, `include/board.h` dài 83 dòng, và `board.c` dài 155 dòng). Bạn sẽ nắm vững cách ánh xạ từng chân vi điều khiển **`ESP32-H2-MINI-1-H4S`** sang **sơ đồ nguyên lý Altium**, cách dùng mặt nạ bit 64-bit (`1ULL << pin`) cấu hình thanh ghi GPIO, cách hoạt động của **con trỏ hàm callback (`board_btn_cb_t`)**, bộ định thời độ phân giải micro-giây **`esp_timer`** để nháy LED 4 Hz không làm treo CPU (non-blocking), và **máy trạng thái hữu hạn (FSM)** chống dội phím cơ học phân biệt nhấn ngắn (`>= 40 ms`) với nhấn giữ (`>= 3 s`).

---

## 1. Tại Sao Phải Tách Riêng Component `board` (Hardware Abstraction Layer)?

Trong lập trình nhúng chuyên nghiệp, ta **không bao giờ** viết cứng số chân kiểu `gpio_set_level(0, 1)` rải rác khắp code Zigbee hay code ứng dụng. Thay vào đó, toàn bộ sơ đồ chân của bo mạch PCB được gom vào một lớp duy nhất gọi là **HAL (Hardware Abstraction Layer — Tầng trừu tượng phần cứng)**:
- Nếu phiên bản PCB tiếp theo đổi LED đỏ từ `GPIO0` sang `GPIO8`, bạn chỉ cần sửa **đúng 1 dòng** trong `board.h`, toàn bộ các module `node_zb`, `node_app` vẫn chạy nguyên vẹn!
- Mọi chi tiết điện tử phần cứng như **Active-HIGH** (mức cao `1` thì bật) hay **Active-LOW** (mức thấp `0` thì kích hoạt do có trở kéo lên `10 kΩ`) đều được đóng gói kín bên trong `board.c`. Bên ngoài chỉ cần gọi `board_led_set(true)` hay `board_mcp_alert_is_active()` bằng tư duy logic tự nhiên!

```mermaid
flowchart LR
    subgraph PCB["Mạch PCB Thực Tế (Altium Schematic)"]
        LED["IO0 -> J_LED -> R3 (1k) -> D2 (LED Đỏ) -> GND<br/>(Active-HIGH)"]
        BTN["IO9 -> SW2 (BOOT) -> GND + R9 (10k lên 3V3)<br/>(Active-LOW)"]
        I2C["IO10 (SDA + R1 10k) & IO11 (SCL + R2 10k)<br/>-> MCP9808 (A2=A1=A0=GND => 0x18)"]
        ALT["IO12 <- MCP9808 Pin 3 (ALERT Open-Drain) + R4 (10k lên 3V3)<br/>(Active-LOW)"]
        HDR["IO2..IO5 -> Header J4 (Pin 1..4)<br/>IO2 = Xung đánh dấu đo Oscilloscope TX/ACK"]
    end

    subgraph HAL["Component board (board.h / board.c)"]
        BAPI["board_init()<br/>board_led_set() / pulse() / identify()<br/>board_mcp_alert_is_active()<br/>board_tx_marker_set()<br/>board_poll_button()"]
    end

    subgraph APP["Tầng Ứng Dụng & Zigbee"]
        NAPP["node_app.c & node_zb.c"]
    end

    PCB <--> HAL <--> APP
```

---

## 2. Giải Thích File `node/components/board/CMakeLists.txt` (Dòng 1–5)

```cmake
// Dòng 1–5 của node/components/board/CMakeLists.txt
idf_component_register(
    SRCS "board.c"
    INCLUDE_DIRS "include"
    REQUIRES esp_driver_gpio esp_timer esp_hw_support
)
```

- **Dòng 1–5 (`idf_component_register`):**
  - `SRCS "board.c"`: File thực thi duy nhất của module.
  - `INCLUDE_DIRS "include"`: Xuất thư mục chứa `board.h` cho các module khác gọi.
  - `REQUIRES esp_driver_gpio esp_timer esp_hw_support`: Khai báo 3 thư viện hệ thống của ESP-IDF v5.x:
    1. `esp_driver_gpio`: Cung cấp `driver/gpio.h` (`gpio_config`, `gpio_set_level`, `gpio_get_level`, `gpio_wakeup_enable`).
    2. `esp_timer`: Cung cấp bộ đếm thời gian phần cứng 64-bit độ phân giải `1 µs` (`esp_timer_get_time`, `esp_timer_create`, `esp_timer_start_once`, `esp_timer_stop`).
    3. `esp_hw_support`: Cung cấp `esp_sleep.h` (`esp_sleep_enable_gpio_wakeup`) để đánh thức Node Leaf dậy khỏi chế độ ngủ Light Sleep khi có người bấm nút hoặc khi cảm biến MCP9808 kéo chân `ALERT` xuống thấp.

---

## 3. Giải Thích Từng Dòng File `node/components/board/include/board.h` (Dòng 1–83)

### 3.1. Cụm Dòng 1–38: Header Guard, Đối Chiếu Sơ Đồ Nguyên Lý Altium & Định Nghĩa Macro Chân GPIO

```c
// Dòng 1–38 của node/components/board/include/board.h
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "driver/gpio.h"
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* =========================================================================
 * Custom PCB Pinout: ESP32-H2-MINI-1-H4S + MCP9808-E/MS (Altium Schematic)
 * =========================================================================
 * Page 1 & 2: IO0  -> J_LED -> R3 (1k) -> D2 (LedRed) -> GND (Active HIGH)
 * Page 1:     IO9  -> SW2 (BOOT) -> GND with R9 (10k) pull-up (Active LOW)
 * Page 1 & 3: IO10 -> I2C_SDA_IO10 with R1 (10k) pull-up to 3V3
 * Page 1 & 3: IO11 -> I2C_SCL_IO11 with R2 (10k) pull-up to 3V3
 * Page 1 & 3: IO12 -> IO12_Alert <- MCP9808 Pin 3 (ALERT) + R4 (10k) pull-up
 * Page 1 & 4: IO2..IO5 -> J4 Expansion Header (Pin1..Pin4)
 * Page 3:     MCP9808 A2=A1=A0=GND -> 7-bit I2C address 0x18
 * Page 4:     J5 -> Current Measurement Jumper (V_IN_BUS -> LDO_IN RT9080-33G)
 */

#define BOARD_PIN_LED_RED       GPIO_NUM_0
#define BOARD_PIN_BTN_BOOT      GPIO_NUM_9
#define BOARD_PIN_I2C_SDA       GPIO_NUM_10
#define BOARD_PIN_I2C_SCL       GPIO_NUM_11
#define BOARD_PIN_MCP_ALERT     GPIO_NUM_12

/* J4 Expansion Header pins (GPIO2 used as TX timing marker for Test T2/T3/T7) */
#define BOARD_PIN_HDR_P1        GPIO_NUM_2
#define BOARD_PIN_HDR_P2        GPIO_NUM_3
#define BOARD_PIN_HDR_P3        GPIO_NUM_4
#define BOARD_PIN_HDR_P4        GPIO_NUM_5

#define BOARD_MCP9808_I2C_ADDR  0x18U
```

#### Giải thích cặn kẽ từng chi tiết phần cứng & kiểu dữ liệu:
- **Dòng 1–10:** `#pragma once`, nạp `<stdbool.h>` (cho kiểu `bool`, `true`, `false`), `<stdint.h>` (`uint16_t`, `uint32_t`), `"driver/gpio.h"` (cho kiểu liệt kê `gpio_num_t` và các hằng `GPIO_NUM_0`..`GPIO_NUM_27` của ESP32-H2), `"esp_err.h"`, cùng khối `extern "C"`.
- **Dòng 12–23 & Dòng 25–37 (Đối chiếu 1-1 với bản vẽ mạch Altium của nhóm):**
  - **`BOARD_PIN_LED_RED` = `GPIO_NUM_0` (Trang 1 & 2 Altium):**
    - Đường mạch đi từ chân `IO0` của module `ESP32-H2-MINI-1-H4S` -> qua jumper nối tắt `J_LED` -> qua điện trở hạn dòng `R3 = 1 kΩ` -> cực Anode của đèn LED đỏ `D2` -> cực Cathode nối xuống `GND`.
    - Khi `IO0` xuất mức cao (`3.3V`), dòng điện chạy qua LED khoảng $(3.3\text{V} - 1.8\text{V}) / 1\text{k}\Omega \approx 1.5\text{ mA}$ làm đèn sáng (**Active-HIGH**). Khi đo dòng ngủ siêu thấp (chỉ vài $\mu\text{A}$) qua jumper `J5` (trước IC nguồn LDO `RT9080-33G` ở Trang 4), ta có thể rút jumper `J_LED` để triệt tiêu hoàn toàn dòng tiêu thụ của LED.
  - **`BOARD_PIN_BTN_BOOT` = `GPIO_NUM_9` (Trang 1 Altium):**
    - Trên dòng chip RISC-V của Espressif (ESP32-C3/C6/H2), `GPIO9` là chân Strapping BOOT mặc định.
    - Bình thường khi chưa bấm nút `SW2`, điện trở kéo lên ngoài `R9 = 10 kΩ` giữ chân `IO9` ở mức `3.3V` (đọc logic = `1`). Khi ngón tay nhấn `SW2`, chân `IO9` nối thẳng xuống `GND` (`0V`, đọc logic = `0` -> **Active-LOW**).
  - **`BOARD_PIN_I2C_SDA` = `GPIO_NUM_10` và `BOARD_PIN_I2C_SCL` = `GPIO_NUM_11` (Trang 1 & 3 Altium):**
    - Hai đường truyền dữ liệu (`SDA`) và xung nhịp (`SCL`) của bus I2C nối sang cảm biến `MCP9808-E/MS`, đã có sẵn 2 điện trở kéo lên chuẩn `R1 = 10 kΩ` và `R2 = 10 kΩ` lên `3.3V`.
  - **`BOARD_PIN_MCP_ALERT` = `GPIO_NUM_12` (Trang 1 & 3 Altium):**
    - Nối với chân số 3 (`ALERT`) của `MCP9808-E/MS`. Chân `ALERT` của MCP9808 có cấu trúc cực máng hở (**Open-Drain**): bình thường nó thả nổi nên trở kéo lên `R4 = 10 kΩ` kéo `IO12` lên mức `1` (`3.3V`); khi nhiệt độ vượt ngưỡng, transistor bên trong MCP9808 dẫn, kéo `IO12` sập xuống `0V` (mức `0` -> **Active-LOW**).
  - **`BOARD_PIN_HDR_P1..P4` = `GPIO_NUM_2..5` (Trang 1 & 4 Altium):**
    - 4 chân GPIO đưa ra rào cắm mở rộng `J4` (4 pin). Đặc biệt, `GPIO_NUM_2` (`BOARD_PIN_HDR_P1`) được tận dụng làm **chân xuất xung đánh dấu phần cứng (TX Timing Marker)**: kéo lên `1` ngay khoảnh khắc phát gói tin Zigbee và hạ xuống `0` ngay khi nhận được gói `TELEMETRY_ACK`. Cắm que đo máy hiện sóng (Oscilloscope) hoặc Logic Analyzer vào chân 1 của `J4` sẽ đo được chính xác độ rộng xung chính là thời gian khứ hồi **RTT (Round-Trip Time)** thực tế ở mức phần cứng!
  - **`BOARD_MCP9808_I2C_ADDR` = `0x18U` (Trang 3 Altium):**
    - Địa chỉ I2C 7-bit của MCP9808 có dạng nhị phân `0011 A2 A1 A0`. Trên mạch PCB Trang 3, cả 3 chân địa chỉ `A2`, `A1`, `A0` đều nối xuống `GND` (`000`), tạo thành `0011000` ở hệ nhị phân = **`0x18`** ở hệ thập lục phân! Hậu tố `U` khẳng định hằng số nguyên không dấu (`unsigned`).
  - **Kiểu `gpio_num_t` là gì?** Các hằng `GPIO_NUM_0`, `GPIO_NUM_9`... là các phần tử của `typedef enum gpio_num_t` trong ESP-IDF (có giá trị số nguyên `0`, `9`..., kèm giá trị `GPIO_NUM_NC = -1` cho chân không kết nối). Dùng `GPIO_NUM_9` thay vì số `9` trần trụi giúp trình biên dịch kiểm tra kiểu dữ liệu chặt chẽ hơn.

---

### 3.2. Cụm Dòng 39–83: Kiểu Sự Kiện Nút Nhấn, Con Trỏ Hàm Callback & Nguyên Mẫu API

```c
// Dòng 39–83 của node/components/board/include/board.h
typedef enum {
    BOARD_BTN_SHORT_PRESS = 1,
    BOARD_BTN_LONG_PRESS  = 2,
} board_btn_event_t;

typedef void (*board_btn_cb_t)(board_btn_event_t ev, void *ctx);

/**
 * @brief Initialize LED, BOOT button, ALERT input, and TX marker pin.
 */
esp_err_t board_init(board_btn_cb_t btn_cb, void *btn_ctx);

/**
 * @brief Set Red LED state directly (true = ON, false = OFF).
 */
void board_led_set(bool on);

/**
 * @brief Pulse Red LED once for duration_ms (non-blocking).
 */
void board_led_pulse(uint32_t duration_ms);

/**
 * @brief Blink Red LED at 4 Hz for seconds (ZCL Identify / visual locate).
 */
void board_led_identify(uint16_t seconds);

/**
 * @brief Read hardware MCP9808 ALERT pin state (true = active/low asserted).
 */
bool board_mcp_alert_is_active(void);

/**
 * @brief Set J4 Header Pin 1 (GPIO2) level for oscilloscope TX/ACK timing measurement.
 */
void board_tx_marker_set(bool high);

/**
 * @brief Poll button state (safe to call from app loop, including wake from light sleep).
 */
void board_poll_button(void);

#ifdef __cplusplus
}
#endif
```

#### Giải thích siêu chi tiết về `enum` và Con Trỏ Hàm (`board_btn_cb_t`):
- **Dòng 39–42 (`board_btn_event_t`):** Kiểu liệt kê gồm 2 sự kiện rõ nghĩa: `BOARD_BTN_SHORT_PRESS = 1` (nhấn nhả ngắn) và `BOARD_BTN_LONG_PRESS = 2` (nhấn giữ >= 3 giây).
- **Dòng 44 (`typedef void (*board_btn_cb_t)(board_btn_event_t ev, void *ctx);`) — Trọng tâm bắt buộc phải hiểu!**
  - Người mới học C thường sợ cú pháp này nhất. Hãy đọc từ trong ra ngoài:
    1. Trong bộ nhớ vi điều khiển, không chỉ biến mới có địa chỉ mà **mỗi hàm C sau khi biên dịch sang mã máy cũng nằm tại một địa chỉ cụ thể trong Flash**!
    2. Một biến lưu địa chỉ của một hàm được gọi là **Con trỏ hàm (Function Pointer)**.
    3. Tại sao phải có cặp ngoặc tròn bao quanh `(*board_btn_cb_t)`?
       - Nếu viết *không có ngoặc*: `void *board_btn_cb_t(board_btn_event_t ev, void *ctx)` -> C hiểu là một hàm bình thường trả về con trỏ `void *`!
       - Khi viết *có ngoặc*: `void (*board_btn_cb_t)(board_btn_event_t ev, void *ctx)` -> Dấu `*` gắn chặt vào `board_btn_cb_t`, nghĩa là: **`board_btn_cb_t` là kiểu con trỏ trỏ tới bất kỳ hàm nào nhận vào `(board_btn_event_t ev, void *ctx)` và không trả về gì (`void`)**!
  - **Tại sao phải dùng Callback thay vì gọi thẳng hàm của `node_app` bên trong `board.c`?**
    - Để giữ kiến trúc phân tầng sạch sẽ (Decoupling): tầng thấp `board` không cần biết tầng cao `node_app` làm gì khi bấm nút! Lúc khởi tạo `board_init(on_button_event, NULL)`, `node_app` "gửi gắm" số điện thoại (địa chỉ hàm `on_button_event`) cho `board`. Khi nào phát hiện người dùng nhấn nút hợp lệ, `board` chỉ việc "gọi lại" (call back) vào số điện thoại đó!
  - **Tham số `void *ctx` là gì?** `void *` là **con trỏ vô kiểu (generic pointer)** — có thể chứa địa chỉ của bất kỳ biến/struct nào (hoặc `NULL` nếu không cần). Khi người đăng ký truyền `btn_ctx` vào `board_init`, `board` cất giữ nguyên xi và trao trả lại vào tham số thứ 2 `ctx` mỗi khi gọi callback. Đây là mẫu thiết kế chuẩn công nghiệp cho mọi hàm callback trong C!
- **Dòng 49–79:** Khai báo nguyên mẫu (prototype) cho 7 hàm công khai của module `board`. Tất cả sẽ được ta giải thích từng dòng ngay dưới đây trong `board.c`.

---

## 4. Giải Thích Từng Dòng File `node/components/board/board.c` (Dòng 1–155)

### 4.1. Cụm Dòng 1–17: `#include` và Các Biến Trạng Thái Nội Bộ (`static s_*`)

```c
// Dòng 1–17 của node/components/board/board.c
#include "board.h"
#include "esp_log.h"
#include "esp_sleep.h"
#include "esp_timer.h"

static const char *TAG = "board";

static board_btn_cb_t s_btn_cb = NULL;
static void *s_btn_ctx = NULL;
static esp_timer_handle_t s_led_timer = NULL;
static uint32_t s_identify_ticks_left = 0;
static bool s_led_state = false;

static bool s_btn_pressed = false;
static bool s_btn_long_fired = false;
static int64_t s_btn_press_us = 0;
```

#### Tại sao tất cả 8 biến trạng thái này đều có từ khóa `static` và tiền tố `s_`?
- **Tiền tố `s_` (Static module-private variable):** Nhìn vào tên biến có `s_` ở đầu, lập trình viên biết ngay đây là biến trạng thái lưu trong RAM dữ liệu tĩnh (`.bss`/`.data`), sống suốt vòng đời chương trình nhưng **chỉ riêng các hàm bên trong file `board.c` mới nhìn thấy và sửa được** (đóng gói `private`).
- Ý nghĩa và kiểu dữ liệu của từng biến:
  - **Dòng 8 (`s_btn_cb = NULL`):** Lưu địa chỉ hàm callback nhận từ `board_init`. Gán `NULL` để nếu chưa ai đăng ký callback thì không gọi nhầm vào vùng nhớ rác.
  - **Dòng 9 (`s_btn_ctx = NULL`):** Lưu con trỏ ngữ cảnh đi kèm callback.
  - **Dòng 10 (`esp_timer_handle_t s_led_timer = NULL`):** Tay cầm ẩn (opaque pointer `struct esp_timer *`) quản lý bộ hẹn giờ phần cứng mềm điều khiển tắt/chớp LED.
  - **Dòng 11 (`uint32_t s_identify_ticks_left = 0`):** Số nhịp đảo trạng thái LED còn lại trong chế độ nháy định vị (Identify 4 Hz). Khi bằng `0` nghĩa là không đang trong chế độ Identify.
  - **Dòng 12 (`bool s_led_state = false`):** Ghi nhớ trạng thái hiện tại của LED (`true` = sáng, `false` = tắt) để đảo trạng thái `!s_led_state` mỗi nhịp nháy.
  - **Dòng 14 (`bool s_btn_pressed = false`):** Trạng thái máy hữu hạn của nút BOOT: `false` = đang nhả, `true` = đang được nhấn giữ.
  - **Dòng 15 (`bool s_btn_long_fired = false`):** Cờ đánh dấu "sự kiện nhấn giữ 3 giây đã được bắn ra trong lần nhấn này rồi", giúp: (1) không bắn lặp lại sự kiện Long Press ở giây thứ 3.1, 3.2... và (2) khi người dùng buông tay ra sau 4 giây, không bị bắn nhầm thêm một sự kiện Short Press nữa!
  - **Dòng 16 (`int64_t s_btn_press_us = 0`):** Mốc thời gian tính bằng **micro-giây ($\mu\text{s}$)** lúc bắt đầu nhấn nút xuống.
    - **Tại sao bắt buộc dùng `int64_t` (64-bit có dấu) mà không dùng `uint32_t`?** Vì mỗi giây có $1.000.000\ \mu\text{s}$. Một biến 32-bit tối đa chỉ đếm được $2^{32} - 1 \approx 4,29 \times 10^9\ \mu\text{s} \approx 4295\text{ giây} \approx \mathbf{71,5\text{ phút}}$ là bị tràn về 0! Ngược lại, hàm `esp_timer_get_time()` của ESP-IDF trả về `int64_t` đếm tới $9,22 \times 10^{18}\ \mu\text{s} \approx \mathbf{292.471\text{ năm}}$ mới tràn — hoàn toàn miễn nhiễm lỗi tràn bộ đếm thời gian!

---

### 4.2. Cụm Dòng 18–36: Hàm Callback Bộ Định Thời LED `led_timer_cb` (4 Hz & Pulse Dùng Chung 1 Timer!)

```c
// Dòng 18–36 của node/components/board/board.c
static void led_timer_cb(void *arg)
{
    (void)arg;
    if (s_identify_ticks_left > 0) {
        s_identify_ticks_left--;
        s_led_state = !s_led_state;
        gpio_set_level(BOARD_PIN_LED_RED, s_led_state ? 1 : 0);
        if (s_identify_ticks_left > 0) {
            esp_timer_start_once(s_led_timer, 125000); /* 125 ms -> 4 Hz blink */
        } else {
            s_led_state = false;
            gpio_set_level(BOARD_PIN_LED_RED, 0);
        }
    } else {
        s_led_state = false;
        gpio_set_level(BOARD_PIN_LED_RED, 0);
    }
}
```

#### Giải thích cơ chế khéo léo dùng 1 Timer duy nhất cho cả 2 hiệu ứng LED:
- **Dòng 18 (`static void led_timer_cb(void *arg)`):**
  - Từ khóa **`static` trước hàm**: Biến hàm này thành hàm nội bộ của riêng `board.c` (các file `.c` khác không thể gọi trực tiếp `led_timer_cb`).
  - Kiểu hàm `void (*)(void *arg)` khớp chính xác với chữ ký callback mà thư viện `esp_timer` của ESP-IDF yêu cầu! Khi hẹn giờ hết hạn, task ngầm độ ưu tiên cao `esp_timer` của ESP-IDF sẽ tự động gọi hàm này.
- **Dòng 20 (`(void)arg;`):** Ép kiểu biến `arg` sang `void` rồi bỏ đấy — không sinh ra bất kỳ lệnh máy nào, chỉ nhằm báo với trình biên dịch GCC (`-Wunused-parameter`) rằng: *"Tôi cố tình không dùng tới `arg`, đừng báo cảnh báo!"*.
- **Trường hợp 1 — Đang nháy định vị Identify (`if (s_identify_ticks_left > 0)` ở Dòng 21–30):**
  - **Toán học tần số 4 Hz:** Nháy ở tần số $f = 4\text{ Hz}$ nghĩa là trong $1\text{ giây}$ đèn chớp sáng-tắt đủ **4 chu kỳ**. Mỗi chu kỳ dài $T = \frac{1000\text{ ms}}{4} = 250\text{ ms}$, gồm **nửa chu kỳ SÁNG $125\text{ ms}$** + **nửa chu kỳ TẮT $125\text{ ms}$** = **$125.000\ \mu\text{s}$** mỗi lần đảo mức!
  - Mỗi lần `led_timer_cb` nổ (sau mỗi $125.000\ \mu\text{s}$):
    1. Giảm bộ đếm nhịp còn lại `s_identify_ticks_left--;` (Dòng 22).
    2. Đảo trạng thái boolean `s_led_state = !s_led_state;` (Dòng 23: đang `true` thành `false`, đang `false` thành `true`).
    3. Xuất ra chân `GPIO0`: `gpio_set_level(BOARD_PIN_LED_RED, s_led_state ? 1 : 0);` (Dòng 24).
    4. Nếu vẫn còn nhịp (`s_identify_ticks_left > 0`), đặt hẹn giờ chạy một lần tiếp theo sau đúng `125000` $\mu\text{s}$ (`esp_timer_start_once(s_led_timer, 125000)` — Dòng 26).
    5. Khi nhịp cuối cùng vừa về `0` (`else` ở Dòng 27–30), ép chắc chắn `s_led_state = false` và tắt hẳn LED `gpio_set_level(BOARD_PIN_LED_RED, 0)` để đèn không bao giờ bị treo ở trạng thái sáng sau khi kết thúc Identify!
- **Trường hợp 2 — Kết thúc một xung nháy đơn `board_led_pulse` (`else` ở Dòng 31–34):**
  - Khi `board_led_pulse(20)` bật đèn sáng trong `20 ms`, biến `s_identify_ticks_left` đang bằng `0`. Hết `20 ms`, `led_timer_cb` được gọi, nhảy thẳng xuống nhánh `else` (Dòng 31–34) và tắt đèn về `0`! Không hề dùng `vTaskDelay`, nên CPU và Zigbee hoàn toàn không bị chặn dù chỉ 1 micro-giây (**100% Non-blocking**)!

---

### 4.3. Cụm Dòng 37–81: Hàm Khởi Tạo Phần Cứng `board_init` (Mặt Nạ Bit `1ULL`, Light Sleep Wakeup & Tạo Timer)

```c
// Dòng 37–81 của node/components/board/board.c
esp_err_t board_init(board_btn_cb_t btn_cb, void *btn_ctx)
{
    s_btn_cb = btn_cb;
    s_btn_ctx = btn_ctx;

    /* Output pins: LED_RED (GPIO0) and J4 Pin1 TX marker (GPIO2) */
    gpio_config_t out_cfg = {
        .pin_bit_mask = (1ULL << BOARD_PIN_LED_RED) | (1ULL << BOARD_PIN_HDR_P1),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&out_cfg));
    gpio_set_level(BOARD_PIN_LED_RED, 0);
    gpio_set_level(BOARD_PIN_HDR_P1, 0);

    /* Input pins: BOOT button (GPIO9, R9 10k external pull-up) and MCP9808 ALERT (GPIO12, R4 10k pull-up) */
    gpio_config_t in_cfg = {
        .pin_bit_mask = (1ULL << BOARD_PIN_BTN_BOOT) | (1ULL << BOARD_PIN_MCP_ALERT),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&in_cfg));

#ifdef CONFIG_PM_ENABLE
    /* Allow BOOT button or MCP9808 hardware ALERT pin to wake Sleepy End Device from Light Sleep */
    gpio_wakeup_enable(BOARD_PIN_BTN_BOOT, GPIO_INTR_LOW_LEVEL);
    gpio_wakeup_enable(BOARD_PIN_MCP_ALERT, GPIO_INTR_LOW_LEVEL);
    esp_sleep_enable_gpio_wakeup();
#endif

    const esp_timer_create_args_t targs = {
        .callback = led_timer_cb,
        .name = "led_tmr",
    };
    ESP_ERROR_CHECK(esp_timer_create(&targs, &s_led_timer));

    ESP_LOGI(TAG, "PCB init OK (LED=IO%d, BOOT=IO%d, SDA=IO%d, SCL=IO%d, ALERT=IO%d)",
             BOARD_PIN_LED_RED, BOARD_PIN_BTN_BOOT,
             BOARD_PIN_I2C_SDA, BOARD_PIN_I2C_SCL, BOARD_PIN_MCP_ALERT);
    return ESP_OK;
}
```

#### Giải thích cực kỳ chi tiết từng cấu trúc & hàm ESP-IDF:
- **Dòng 39–40:** Cất giữ con trỏ hàm `btn_cb` và con trỏ ngữ cảnh `btn_ctx` vào biến tĩnh nội bộ `s_btn_cb`, `s_btn_ctx`.
- **Dòng 43–52 (Cấu hình 2 chân Ngõ Ra `GPIO0` và `GPIO2` trong một lần gọi `gpio_config` duy nhất):**
  - **Phép dịch bit mặt nạ 64-bit `(1ULL << BOARD_PIN_LED_RED) | (1ULL << BOARD_PIN_HDR_P1)`:**
    - Trường `.pin_bit_mask` trong `gpio_config_t` có kiểu `uint64_t` (64 ô bit đánh số từ bit 0 đến bit 63, mỗi bit đại diện cho 1 chân GPIO).
    - **`1ULL`** là số `1` kiểu `unsigned long long` (64-bit): `0000...0001`.
    - `1ULL << 0` (`GPIO_NUM_0`) giữ số `1` ở bit số 0 (`0b00000101` khi OR `|` với `1ULL << 2` ở bit số 2).
    - *Tại sao phải viết `1ULL` chứ không viết `1 << pin`?* Vì số `1` trơn chỉ là kiểu `int` 32-bit có dấu; trên dòng ESP32 có chân `>= GPIO31`, phép `1 << 32` sẽ gây tràn số (Undefined Behavior trong C)! Viết `1ULL << pin` là thói quen chuẩn mực bắt buộc trong ESP-IDF.
  - `.mode = GPIO_MODE_OUTPUT`: Đặt bộ đệm chân IO ở chế độ xuất áp đẩy-kéo (Push-Pull: mức `1` = 3.3V, mức `0` = 0V), tắt cả trở kéo lên/kéo xuống nội và tắt ngắt.
  - `gpio_config(&out_cfg)`: Truyền địa chỉ `&out_cfg` để driver nạp thẳng vào thanh ghi phần cứng `GPIO_ENABLE_REG` và `IO_MUX`.
  - Dòng 51–52: Đưa cả LED đỏ (`IO0`) và chân đo xung (`IO2`) về mức khởi đầu `0` (tắt).
- **Dòng 55–62 (Cấu hình 2 chân Ngõ Vào `GPIO9` và `GPIO12`):**
  - Ghép bit số 9 và bit số 12: `(1ULL << 9) | (1ULL << 12)`.
  - `.mode = GPIO_MODE_INPUT`: Chế độ đọc mức áp.
  - `.pull_up_en = GPIO_PULLUP_ENABLE`: Trên mạch PCB đã hàn sẵn điện trở kéo lên ngoài `R9 = 10 kΩ` (cho `IO9`) và `R4 = 10 kΩ` (cho `IO12`). Việc bật thêm trở kéo lên nội (~45 kΩ song song) tăng thêm độ an toàn chống thả nổi (floating) ngay cả khi thử nghiệm firmware trên kit phát triển rời chưa gắn trở ngoài!
- **Dòng 64–69 (`#ifdef CONFIG_PM_ENABLE` — Đánh thức Node Leaf dậy từ giấc ngủ Light Sleep):**
  - Khi Node Leaf (Node 3, 4, 5) ngủ **Light Sleep**, lõi CPU RISC-V và xung nhịp nhanh APB bị ngắt điện để giảm dòng xuống mức micro-ampe.
  - **Tại sao phải dùng `GPIO_INTR_LOW_LEVEL` (kích theo MỨC THẤP) mà KHÔNG dùng `GPIO_INTR_NEGEDGE` (kích theo sườn xuống)?**
    - Trong chế độ ngủ Light Sleep của ESP32-H2, bộ phát hiện sườn xung (edge detector) không có xung nhịp tốc độ cao nên **không thể bắt sườn xung để đánh thức chip**! ESP-IDF quy định chức năng `gpio_wakeup_enable()` **chỉ hỗ trợ `GPIO_INTR_LOW_LEVEL` hoặc `GPIO_INTR_HIGH_LEVEL`**.
    - Vì cả nút `BOOT` (`IO9`) lẫn ngõ ra `ALERT` của MCP9808 (`IO12`) đều là **Active-LOW** (bình thường ở mức `1`, khi nhấn nút hoặc khi quá nhiệt sẽ kéo xuống mức `0`), cài `GPIO_INTR_LOW_LEVEL` kết hợp `esp_sleep_enable_gpio_wakeup()` giúp phần cứng PMU đánh thức CPU dậy ngay lập tức khi có báo động nhiệt độ hoặc khi kỹ thuật viên bấm nút!
  - Lưu ý chúng ta **không** cấu hình chân `IO10`/`IO11` (I2C) ở đây, vì hai chân đó sẽ do driver phần cứng `i2c_master` của component `mcp9808` trực tiếp tiếp quản.
- **Dòng 71–75 (Khởi tạo bộ hẹn giờ phần cứng mềm `esp_timer`):**
  - Khai báo struct hằng `esp_timer_create_args_t targs` gắn `.callback = led_timer_cb` (trong C, tên hàm viết không có `()` chính là **địa chỉ hàm** truyền vào con trỏ hàm!) và tên định danh debug `.name = "led_tmr"`.
  - **`esp_timer_create(&targs, &s_led_timer)`**:
    - Tham số 1 (`&targs`): Con trỏ tới cấu hình đầu vào (`const esp_timer_create_args_t *`).
    - Tham số 2 (`&s_led_timer`): **Con trỏ cấp 2 (`esp_timer_handle_t *`)**! Bản thân `s_led_timer` đã là một con trỏ ẩn, nên muốn hàm `esp_timer_create` cấp phát bộ nhớ trên Heap rồi ghi địa chỉ timer mới vào biến `s_led_timer`, ta phải truyền **địa chỉ của biến con trỏ** là `&s_led_timer`!

---

### 4.4. Cụm Dòng 83–128: Các Hàm Điều Khiển LED, Đọc Chân `ALERT` và Xuất Xung Marker `J4`

```c
// Dòng 83–128 của node/components/board/board.c
void board_led_set(bool on)
{
    s_identify_ticks_left = 0;
    if (s_led_timer) {
        esp_timer_stop(s_led_timer);
    }
    s_led_state = on;
    gpio_set_level(BOARD_PIN_LED_RED, on ? 1 : 0);
}

void board_led_pulse(uint32_t duration_ms)
{
    if (s_identify_ticks_left > 0) {
        return; /* Identify blink takes priority */
    }
    if (s_led_timer) {
        esp_timer_stop(s_led_timer);
        s_led_state = true;
        gpio_set_level(BOARD_PIN_LED_RED, 1);
        esp_timer_start_once(s_led_timer, (uint64_t)duration_ms * 1000ULL);
    }
}

void board_led_identify(uint16_t seconds)
{
    if (!s_led_timer || seconds == 0) {
        board_led_set(false);
        return;
    }
    esp_timer_stop(s_led_timer);
    s_identify_ticks_left = (uint32_t)seconds * 8U;
    s_led_state = true;
    gpio_set_level(BOARD_PIN_LED_RED, 1);
    esp_timer_start_once(s_led_timer, 125000);
}

bool board_mcp_alert_is_active(void)
{
    /* MCP9808 ALERT output is active-low open-drain with R4 10k pull-up */
    return gpio_get_level(BOARD_PIN_MCP_ALERT) == 0;
}

void board_tx_marker_set(bool high)
{
    gpio_set_level(BOARD_PIN_HDR_P1, high ? 1 : 0);
}
```

#### Giải thích từng hàm:
1. **`board_led_set(bool on)` (Dòng 83–91):**
   - Đặt trạng thái LED cố định. Hủy ngay chế độ Identify (`s_identify_ticks_left = 0`), dừng timer nếu đang chạy (`esp_timer_stop(s_led_timer)` — lưu ý nếu timer vốn đang dừng rồi thì `esp_timer_stop` chỉ trả về `ESP_ERR_INVALID_STATE` vô hại nên không bọc `ESP_ERROR_CHECK` ở đây!), cập nhật `s_led_state` và xuất mức áp `1` hoặc `0`.
2. **`board_led_pulse(uint32_t duration_ms)` (Dòng 93–104):**
   - Dùng để chớp sáng báo hiệu ngắn (ví dụ `20 ms` mỗi khi gửi Telemetry thành công nhận được ACK, `25 ms` khi trả lời Ping, `250 ms` khi gia nhập mạng Zigbee).
   - **Dòng 95–97 (`if (s_identify_ticks_left > 0) return;`):** Luật ưu tiên cực kỳ tinh tế! Giả sử kỹ thuật viên trên Web Dashboard vừa bấm nút *"Identify Node 3 trong 10 giây"* để tìm xem hộp Node 3 lắp ở góc nào trong kho lạnh; nếu đúng lúc đó Node 3 gửi gói Telemetry và gọi `board_led_pulse(20)` mà không có dòng bảo vệ này, nó sẽ hủy mất chuỗi nháy 10 giây! Nhờ dòng này, chế độ nháy Identify luôn được ưu tiên tuyệt đối.
   - **Dòng 99–102:** Dừng timer cũ (nếu một xung pulse trước đó chưa kịp tắt thì gia hạn lại thời gian mới), bật LED sáng (`1`), và hẹn `esp_timer_start_once(s_led_timer, (uint64_t)duration_ms * 1000ULL)`.
     - *Tại sao phải ép kiểu `(uint64_t)duration_ms * 1000ULL`?* Vì `esp_timer_start_once` nhận thời gian tính bằng **micro-giây (`uint64_t`)**. Nếu nhân `duration_ms * 1000` ở kiểu 32-bit, với `duration_ms > 4.294.967 ms` phép nhân sẽ bị tràn 32-bit trước khi truyền vào hàm! Ép sang `uint64_t` trước khi nhân `1000ULL` triệt tiêu hoàn toàn nguy cơ tràn số.
3. **`board_led_identify(uint16_t seconds)` (Dòng 106–117):**
   - Nếu `seconds == 0` (lệnh yêu cầu dừng nháy định vị) hoặc timer chưa khởi tạo: gọi `board_led_set(false)` tắt đèn ngay.
   - Ngược lại: dừng timer hiện tại, tính tổng số lần đảo trạng thái `s_identify_ticks_left = (uint32_t)seconds * 8U` (vì 1 giây nháy 4 Hz gồm 4 lần bật + 4 lần tắt = **8 nửa chu kỳ 125 ms**), bật LED sáng ngay ở thời điểm $t = 0$ và khởi động nhịp hẹn giờ đầu tiên `125000` $\mu\text{s}$ (`125 ms`).
4. **`board_mcp_alert_is_active(void)` (Dòng 119–123):**
   - Che giấu logic ngược phần cứng Active-LOW: `gpio_get_level(BOARD_PIN_MCP_ALERT)` trả về `0` khi chân `IO12` bị MCP9808 kéo xuống `GND` (đang báo động quá nhiệt) và trả về `1` khi bình thường. Phép so sánh `== 0` biến nó thành `true` khi có cảnh báo và `false` khi an toàn!
5. **`board_tx_marker_set(bool high)` (Dòng 125–128):**
   - Bật/tắt chân 1 của Header `J4` (`GPIO2`) phục vụ đo kiểm thời gian thực bằng máy hiện sóng.

```mermaid
sequenceDiagram
    participant App as node_zb / node_app
    participant Board as board.c
    participant GPIO as Chân GPIO0 (LED Đỏ)
    participant Tmr as esp_timer (1 µs)

    App->>Board: board_led_identify(1) (Nháy 4Hz trong 1 giây)
    Board->>Board: s_identify_ticks_left = 1 * 8 = 8
    Board->>GPIO: gpio_set_level(0, 1) (SÁNG)
    Board->>Tmr: esp_timer_start_once(125000 µs)
    Note over App: CPU hoàn toàn rảnh để chạy Zigbee & Cảm biến!
    Tmr-->>Board: 125ms sau -> gọi led_timer_cb()
    Board->>Board: ticks_left = 7, đảo trạng thái -> TẮT
    Board->>GPIO: gpio_set_level(0, 0) (TẮT)
    Board->>Tmr: esp_timer_start_once(125000 µs)
    Note over Tmr,GPIO: Lặp lại ở 250ms, 375ms, ..., 875ms
    Tmr-->>Board: 1000ms sau -> ticks_left giảm về 0
    Board->>GPIO: gpio_set_level(0, 0) (Đảm bảo TẮT hẳn)
```

---

### 4.5. Cụm Dòng 130–155: Máy Trạng Thái Chống Dội & Phân Biệt Nhấn Ngắn / Nhấn Giữ `board_poll_button`

```c
// Dòng 130–155 của node/components/board/board.c
void board_poll_button(void)
{
    bool down = (gpio_get_level(BOARD_PIN_BTN_BOOT) == 0);
    int64_t now = esp_timer_get_time();

    if (down && !s_btn_pressed) {
        s_btn_pressed = true;
        s_btn_long_fired = false;
        s_btn_press_us = now;
    } else if (down && s_btn_pressed) {
        if (!s_btn_long_fired && (now - s_btn_press_us) >= 3000000LL) {
            s_btn_long_fired = true;
            if (s_btn_cb) {
                s_btn_cb(BOARD_BTN_LONG_PRESS, s_btn_ctx);
            }
        }
    } else if (!down && s_btn_pressed) {
        int64_t held_us = now - s_btn_press_us;
        s_btn_pressed = false;
        if (!s_btn_long_fired && held_us >= 40000LL) {
            if (s_btn_cb) {
                s_btn_cb(BOARD_BTN_SHORT_PRESS, s_btn_ctx);
            }
        }
    }
}
```

#### Tại sao phải chống dội (Debounce) và tại sao dùng Polling kết hợp Wakeup thay vì Ngắt ngoài (GPIO ISR)?
Khi bạn bấm một nút nhấn cơ khí (`SW2`), hai lá đồng bên trong va đập đàn hồi khiến điện áp chân `GPIO9` nảy lên xuống `1-0-1-0-1-0` hàng chục lần trong khoảng `5..20 ms` đầu tiên.
- Nếu gắn ngắt sườn xung (ISR) trực tiếp: CPU sẽ bị dội hàng chục ngắt liên tiếp, hơn nữa như đã phân tích ở mục 4.3, ngắt sườn xung không hoạt động khi chip ngủ Light Sleep!
- Với thiết kế này: khi đang ngủ Light Sleep, nhấn nút kéo `GPIO9 = 0` đánh thức chip dậy ngay lập tức -> vòng lặp `node_app_task` gọi `board_poll_button()` (và khi thấy nút đang được giữ, `node_app_task` tự động giới hạn bước ngủ tối đa `100 ms` để đo thời gian giữ phím cực nhạy!).

#### Phân tích 3 nhánh chuyển trạng thái của FSM nút nhấn:

```mermaid
stateDiagram-v2
    [*] --> IDLE: Khởi động (s_btn_pressed = false)
    IDLE --> PRESSED: down == true<br/>(Ghi lại s_btn_press_us = now,<br/>s_btn_long_fired = false)
    PRESSED --> PRESSED: down == true & held < 3.0s<br/>(Đang giữ phím...)
    PRESSED --> LONG_FIRED: down == true & held >= 3.000.000 µs (3s)<br/>(s_btn_long_fired = true -> Gọi s_btn_cb(LONG_PRESS))
    LONG_FIRED --> LONG_FIRED: down == true<br/>(Vẫn chưa buông tay -> Không bắn lặp)
    LONG_FIRED --> IDLE: down == false (Buông tay)<br/>(s_btn_pressed = false -> KHÔNG bắn Short Press!)
    PRESSED --> IDLE: down == false & held < 40.000 µs (40ms)<br/>(Nhiễu/dội phím -> Bỏ qua!)
    PRESSED --> IDLE: down == false & 40ms <= held < 3s<br/>(Nhấn ngắn hợp lệ -> Gọi s_btn_cb(SHORT_PRESS))
```

1. **Dòng 132–133:**
   - `bool down = (gpio_get_level(BOARD_PIN_BTN_BOOT) == 0);`: Đổi mức điện áp Active-LOW sang biến logic `down` (`true` = nút đang bị đè xuống, `false` = nút đang nhả).
   - `int64_t now = esp_timer_get_time();`: Lấy đồng hồ hệ thống đơn vị $\mu\text{s}$ kể từ lúc boot.
2. **Nhánh 1 — Bắt đầu nhấn xuống (`if (down && !s_btn_pressed)` — Dòng 135–139):**
   - Trước đó nút đang nhả (`!s_btn_pressed`), bây giờ thấy `down == true`.
   - Chuyển sang trạng thái đang nhấn (`s_btn_pressed = true`), xóa cờ `s_btn_long_fired = false`, và bấm giờ bắt đầu `s_btn_press_us = now`.
3. **Nhánh 2 — Đang tiếp tục giữ nút (`else if (down && s_btn_pressed)` — Dòng 139–145):**
   - Kiểm tra xem thời gian giữ `(now - s_btn_press_us)` đã đạt **`3000000LL`** ($3.000.000\ \mu\text{s} = 3,0\text{ giây}$, hậu tố `LL` chỉ hằng số 64-bit `long long`) hay chưa, đồng thời chưa bắn sự kiện lần nào (`!s_btn_long_fired`).
   - Ngay khi chạm mốc **3 giây** (người dùng chưa cần buông tay đã thấy đèn LED nháy phản hồi Factory Reset ngay!), đặt `s_btn_long_fired = true`, kiểm tra `if (s_btn_cb)` khác `NULL` rồi **gọi hàm thông qua con trỏ hàm**:
     ```c
     s_btn_cb(BOARD_BTN_LONG_PRESS, s_btn_ctx);
     ```
     Cú pháp gọi con trỏ hàm trong C giống hệt gọi hàm bình thường! CPU sẽ nhảy thẳng sang hàm `on_button_event(BOARD_BTN_LONG_PRESS, NULL)` bên trong `node_app.c`.
4. **Nhánh 3 — Vừa buông tay ra (`else if (!down && s_btn_pressed)` — Dòng 146–154):**
   - Tính tổng thời gian đã giữ phím `int64_t held_us = now - s_btn_press_us;`.
   - Đưa máy trạng thái về rảnh `s_btn_pressed = false;`.
   - Điều kiện kép `if (!s_btn_long_fired && held_us >= 40000LL)`:
     - `held_us >= 40000LL` ($40.000\ \mu\text{s} = 40\text{ ms}$): Mọi xung nhiễu điện từ hoặc gai dội cơ khí ngắn hơn `40 ms` đều bị lọc bỏ hoàn toàn!
     - `!s_btn_long_fired`: Chỉ khi chưa chạm ngưỡng 3 giây (tức là thời gian nhấn nằm trong cửa sổ **`40 ms <= held < 3000 ms`**) thì mới kích hoạt `s_btn_cb(BOARD_BTN_SHORT_PRESS, s_btn_ctx)` (trên Relay: mở Permit-Join cục bộ 180s + ép gửi báo cáo ngay; trên Leaf: ép đo và gửi báo cáo ngay!).
   - *(Nhánh ngầm thứ 4: `!down && !s_btn_pressed` — bình thường không ai bấm nút -> hàm thoát ngay sau 2 lệnh đọc thanh ghi cực nhẹ!)*

---

## 5. Tổng Kết Kiến Thức C Nhúng Rút Ra Từ Bài 02

| Khái niệm trong code | Ý nghĩa cốt lõi cho người mới học |
| :--- | :--- |
| `(1ULL << pin)` | Tạo mặt nạ bit 64-bit an toàn tuyệt đối cho `gpio_config_t.pin_bit_mask`. |
| Active-HIGH vs Active-LOW | `IO0` nối Anode LED -> mức `1` sáng; `IO9` (nút BOOT) & `IO12` (MCP9808 ALERT) có trở kéo lên `10 kΩ` -> mức `0` là tích cực (`== 0`). |
| `GPIO_INTR_LOW_LEVEL` | Chế độ đánh thức chip khỏi Light Sleep bắt buộc dùng kích theo **mức** (level), không dùng sườn xung (edge). |
| `typedef void (*board_btn_cb_t)(...)` | Định nghĩa kiểu **con trỏ hàm callback** để tầng phần cứng `board` báo sự kiện ngược lên tầng ứng dụng `node_app` mà không phụ thuộc chéo. |
| `esp_timer_start_once` (`125000` µs) | Nháy LED 4 Hz (8 nửa chu kỳ 125 ms/giây) hoàn toàn **Non-blocking**, không tốn `vTaskDelay` chặn tiến trình. |
| `40000LL` µs & `3000000LL` µs + `s_btn_long_fired` | Máy trạng thái 1 biến thời gian `int64_t` vừa lọc nhiễu dội phím `< 40 ms`, vừa tách bạch tuyệt đối Short Press và Long Press 3s. |
