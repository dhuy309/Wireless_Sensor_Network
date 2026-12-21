# Bài 03: Viết Driver Cảm Biến Nhiệt Độ Số `MCP9808-E/MS` Qua Giao Tiếp I2C (`mcp9808`)

> **Mục tiêu bài học:** Hiểu thấu đáo **100% từng dòng code** của driver cảm biến `mcp9808` (`CMakeLists.txt`, `include/mcp9808.h` dài 73 dòng, và `mcp9808.c` dài 231 dòng). Sau bài này, một sinh viên mới học C sẽ tự tay đọc được Datasheet cảm biến thực tế, hiểu rõ khung truyền **I2C Big-Endian** (`rx[0] << 8 | rx[1]`), cách mã hóa thanh ghi ngưỡng `0.25 °C/LSB`, phép **mở rộng dấu số bù hai 13-bit sang 16-bit (`raw13 |= 0xE000`)**, công thức số nguyên chính xác $\times \frac{25}{4}$ đổi sang đơn vị `0.01 °C`, và chu trình **Đánh thức -> Chuyển đổi ADC -> Đọc -> Ngủ Shutdown `0.1 µA`** cho Node chạy pin.

---

## 1. Kiến Thức Phần Cứng Cốt Lõi Về IC `MCP9808-E/MS` Trên Mạch PCB

Trên Trang 3 của sơ đồ nguyên lý Altium, mỗi Node cảm biến được gắn một IC cảm biến nhiệt độ độ chính xác cao **Microchip `MCP9808-E/MS`** (kiểu chân MSOP-8):
- **Địa chỉ I2C 7-bit = `0x18`:** Ba chân chọn địa chỉ `A2`, `A1`, `A0` đều nối xuống `GND` -> mã địa chỉ 7-bit là `0b0011000` (`0x18`).
- **Độ chính xác & Độ phân giải:** Sai số điển hình $\pm 0.25\ ^\circ\text{C}$ trên dải rộng $-40\ ^\circ\text{C} \dots +125\ ^\circ\text{C}$; độ phân giải cao nhất đạt **$0.0625\ ^\circ\text{C}$** ($\frac{1}{16}\ ^\circ\text{C}$, tức 12 bit độ lớn + 1 bit dấu = **13 bit số bù hai**).
- **Siêu tiết kiệm năng lượng:** Khi đang đo liên tục (Continuous Conversion), IC tiêu thụ khoảng `200 µA`. Nhưng khi bật bit **`SHDN = 1`** (bit 8 của thanh ghi `CONFIG`), dòng tiêu thụ giảm **2.000 lần** xuống chỉ còn **`0.1 µA`**!
- **Bộ so sánh ngưỡng phần cứng (`ALERT` - Chân 3):** Ngõ ra cực máng hở (Open-Drain) nối về `GPIO12` kèm trở kéo lên `R4 = 10 kΩ`. Khi nhiệt độ môi trường vượt ngưỡng `T_UPPER` / `T_LOWER` / `T_CRIT`, IC tự kéo `GPIO12` xuống `0V`.

```mermaid
flowchart LR
    subgraph MCU["ESP32-H2-MINI-1-H4S (I2C Master)"]
        SDA["GPIO10 (SDA)"]
        SCL["GPIO11 (SCL)"]
        ALT["GPIO12 (Wakeup Input)"]
    end

    subgraph PULLUP["Trở Kéo Lên 3.3V (PCB Page 3)"]
        R1["R1 = 10kΩ"]
        R2["R2 = 10kΩ"]
        R4["R4 = 10kΩ"]
    end

    subgraph IC["MCP9808-E/MS (I2C Slave 0x18)"]
        REG1["0x01 CONFIG (16-bit: HYST, SHDN, ALERT...)"]
        REG234["0x02 T_UPPER | 0x03 T_LOWER | 0x04 T_CRIT"]
        REG5["0x05 T_A (16-bit: 3 cờ ngưỡng + 13-bit bù hai)"]
        REG67["0x06 MANUF_ID (0x0054) | 0x07 DEV_ID (0x04xx)"]
        REG8["0x08 RESOLUTION (8-bit: 0x00..0x03)"]
    end

    SDA --- R1 --- IC
    SCL --- R2 --- IC
    ALT --- R4 --- IC
```

---

## 2. Giải Thích File `node/components/mcp9808/CMakeLists.txt` (Dòng 1–5)

```cmake
// Dòng 1–5 của node/components/mcp9808/CMakeLists.txt
idf_component_register(
    SRCS "mcp9808.c"
    INCLUDE_DIRS "include"
    REQUIRES esp_driver_i2c esp_driver_gpio freertos
)
```

- **`SRCS "mcp9808.c"`** & **`INCLUDE_DIRS "include"`**: Biên dịch `mcp9808.c` và mở công khai `include/mcp9808.h`.
- **`REQUIRES esp_driver_i2c esp_driver_gpio freertos`**:
  - `esp_driver_i2c`: Sử dụng kiến trúc driver I2C thế hệ mới của ESP-IDF v5.x (`driver/i2c_master.h`) hỗ trợ quản lý đa thiết bị trên cùng 1 bus và lưu giữ thanh ghi khi ngủ Light Sleep (`allow_pd`).
  - `esp_driver_gpio`: Cần cho kiểu dữ liệu `gpio_num_t` trong `mcp9808.h`.
  - `freertos`: Cần hàm `vTaskDelay(pdMS_TO_TICKS(...))` để nhường CPU (cho phép ESP32-H2 tự vào Tickless Light Sleep) trong lúc chờ ADC bên trong MCP9808 chuyển đổi nhiệt độ (`260 ms`).

---

## 3. Giải Thích Từng Dòng File `node/components/mcp9808/include/mcp9808.h` (Dòng 1–73)

### 3.1. Cụm Dòng 1–38: Header, Độ Phân Giải `mcp9808_resolution_t` & Cấu Hình `mcp9808_config_t`

```c
// Dòng 1–38 của node/components/mcp9808/include/mcp9808.h
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "driver/gpio.h"
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @file mcp9808.h
 * @brief Microchip MCP9808-E/MS Digital Temperature Sensor Driver (ESP-IDF i2c_master)
 *
 * Key Datasheet Specs (DS25095A):
 *  - Accuracy: +/-0.25 C (typical) from -40 C to +125 C, +/-0.5 C (max)
 *  - Resolution: programmable 0.5 C, 0.25 C, 0.125 C, 0.0625 C (12-bit + sign)
 *  - Operating current: 200 uA (typical active), 0.1 uA (typical shutdown SHDN=1)
 *  - I2C address: 0x18 when A2=A1=A0=GND (as wired on custom PCB Page 3)
 */

typedef enum {
    MCP9808_RES_0_5C    = 0x00, /* t_conv = 30 ms  */
    MCP9808_RES_0_25C   = 0x01, /* t_conv = 65 ms  */
    MCP9808_RES_0_125C  = 0x02, /* t_conv = 130 ms */
    MCP9808_RES_0_0625C = 0x03, /* t_conv = 250 ms */
} mcp9808_resolution_t;

typedef struct {
    gpio_num_t sda_io;
    gpio_num_t scl_io;
    uint8_t    i2c_addr;        /* 0x18 on schematic */
    uint32_t   scl_speed_hz;    /* e.g. 100000 (100 kHz) */
    mcp9808_resolution_t resolution;
    bool       low_power_shutdown_between_reads; /* Set SHDN=1 (0.1 uA) when idle */
} mcp9808_config_t;
```

- **Dòng 1–21:** `#pragma once`, các `#include` cơ sở, `extern "C"` và khối chú thích Doxygen tóm tắt thông số cốt lõi từ tài liệu gốc **Microchip DS25095A**.
- **Dòng 23–28 (`mcp9808_resolution_t`):** Giá trị của 4 hằng `enum` (`0x00`, `0x01`, `0x02`, `0x03`) được đặt **trùng khớp 100% với mã nhị phân của thanh ghi `RESOLUTION` (`0x08`) trong Datasheet**! Nhờ vậy khi ghi xuống cảm biến, ta chỉ cần ép kiểu `(uint8_t)cfg->resolution` mà không tốn bảng tra cứu phụ. Độ phân giải càng mịn thì thời gian ADC tích phân chuyển đổi `t_conv` càng dài (`30 ms` -> `250 ms`).
- **Dòng 30–37 (`mcp9808_config_t`):** Gom toàn bộ tham số khởi tạo vào 1 struct:
  - `sda_io`, `scl_io`: Chân GPIO cho bus I2C (`GPIO10`, `GPIO11`).
  - `i2c_addr`: Địa chỉ 7-bit (`0x18`).
  - `scl_speed_hz`: Tốc độ xung nhịp I2C (`100000` Hz = 100 kHz Standard Mode, rất miễn nhiễu trên đường mạch PCB).
  - `resolution`: Chế độ độ phân giải (dự án chọn `MCP9808_RES_0_0625C` = $0.0625\ ^\circ\text{C}$).
  - `low_power_shutdown_between_reads`: Chiến lược nguồn thông minh!
    - Với **Node Leaf (Node 3, 4, 5)**: đặt `true` -> chỉ đánh thức MCP9808 dậy `260 ms` mỗi `10 giây` để đo, còn `9.74 giây` còn lại đưa IC vào `SHDN = 1` (`0.1 µA`), kéo dòng trung bình của cảm biến từ `200 µA` xuống chỉ còn **~`5.3 µA`**!
    - Với **Node Relay (Node 1, 2)**: luôn cắm nguồn liên tục để chuyển tiếp gói tin Zigbee nên đặt `false` -> MCP9808 đo nền liên tục, gọi `mcp9808_read` trả kết quả tức thì dưới `1 ms`!

---

### 3.2. Cụm Dòng 39–73: Cấu Trúc Mẫu Đo `mcp9808_sample_t` & Nguyên Mẫu 4 Hàm Công Khai

```c
// Dòng 39–73 của node/components/mcp9808/include/mcp9808.h
typedef struct {
    int16_t temp_c100;          /* Ambient temperature in 0.01 degC */
    float   temp_c;             /* Ambient temperature in degC */
    bool    flag_t_crit;        /* T_A >= T_CRIT */
    bool    flag_t_upper;       /* T_A >  T_UPPER */
    bool    flag_t_lower;       /* T_A <  T_LOWER */
} mcp9808_sample_t;

/**
 * @brief Initialize I2C master bus (with sleep allow_pd support), verify
 *        Manufacturer ID (0x0054) & Device ID (0x04xx), and configure resolution.
 */
esp_err_t mcp9808_init(const mcp9808_config_t *cfg);

/**
 * @brief Program hardware comparator thresholds T_UPPER, T_LOWER, T_CRIT
 *        and enable active-low open-drain ALERT output (connected to GPIO12).
 */
esp_err_t mcp9808_set_alert_window(int16_t high_c100, int16_t low_c100, bool enable_alert_pin);

/**
 * @brief Perform temperature reading. If low_power_shutdown_between_reads is true,
 *        wakes sensor from SHDN, waits conversion period (allowing FreeRTOS tickless
 *        light sleep), reads T_A, and puts sensor back to 0.1 uA shutdown.
 */
esp_err_t mcp9808_read(mcp9808_sample_t *out);

/**
 * @brief Explicitly enter or exit MCP9808 0.1 uA shutdown mode.
 */
esp_err_t mcp9808_set_shutdown(bool shutdown);

#ifdef __cplusplus
}
#endif
```

- **Dòng 39–45 (`mcp9808_sample_t`):** Trả ra cả nhiệt độ nguyên `temp_c100` (`0.01 °C` để đóng gói bản tin Zigbee), số thực `temp_c` (`°C` tiện hiển thị/log), và 3 cờ so sánh phần cứng trích trực tiếp từ 3 bit cao nhất (`15..13`) của thanh ghi nhiệt độ `T_A`!
- **Dòng 51, 57, 64, 69:** Lưu ý cách dùng `const`:
  - `mcp9808_init(const mcp9808_config_t *cfg)` nhận con trỏ **chỉ đọc** (`const`).
  - `mcp9808_read(mcp9808_sample_t *out)` nhận con trỏ **ghi kết quả đầu ra** (không có `const`, bên gọi truyền `&smp` vào để hàm điền 5 trường của `mcp9808_sample_t`).

---

## 4. Giải Thích Từng Dòng File `node/components/mcp9808/mcp9808.c` (Dòng 1–231)

### 4.1. Cụm Dòng 1–37: Bản Đồ Thanh Ghi, Cờ Cấu Hình & Biến Trạng Thái `static` (`s_bus`, `s_dev`)

```c
// Dòng 1–37 của node/components/mcp9808/mcp9808.c
#include "mcp9808.h"
#include "driver/i2c_master.h"
#include "esp_check.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "mcp9808";

/* MCP9808 Register Pointers */
#define MCP9808_REG_CONFIG      0x01U
#define MCP9808_REG_T_UPPER     0x02U
#define MCP9808_REG_T_LOWER     0x03U
#define MCP9808_REG_T_CRIT      0x04U
#define MCP9808_REG_T_A         0x05U
#define MCP9808_REG_MANUF_ID    0x06U
#define MCP9808_REG_DEVICE_ID   0x07U
#define MCP9808_REG_RESOLUTION  0x08U

/* CONFIG register bits */
#define MCP9808_CFG_HYST_1_5C   (0x01U << 9)
#define MCP9808_CFG_SHDN        (1U << 8)
#define MCP9808_CFG_ALERT_STAT  (1U << 4)
#define MCP9808_CFG_ALERT_CNT   (1U << 3) /* Enable Alert output */
#define MCP9808_CFG_ALERT_SEL   (1U << 2) /* 0 = Upper/Lower/Crit */
#define MCP9808_CFG_ALERT_POL   (1U << 1) /* 0 = Active-Low (matches R4 pull-up) */
#define MCP9808_CFG_ALERT_MOD   (1U << 0) /* 0 = Comparator output */

#define MCP9808_EXPECTED_MANUF  0x0054U
#define MCP9808_EXPECTED_DEVID  0x04U

static i2c_master_bus_handle_t s_bus = NULL;
static i2c_master_dev_handle_t s_dev = NULL;
static mcp9808_config_t s_cfg;
static uint16_t s_cached_cfg_reg = MCP9808_CFG_HYST_1_5C;
static bool s_inited = false;
```

#### Giải thích từng chi tiết:
- **Dòng 3 (`#include "esp_check.h"`):** Thư viện cực hay của ESP-IDF cung cấp 2 macro kiểm tra lỗi mềm `ESP_RETURN_ON_FALSE` và `ESP_RETURN_ON_ERROR` (chúng chỉ in log cảnh báo rồi `return err;` ra ngoài hàm chứ **không làm sập/reset chip** như `ESP_ERROR_CHECK`!).
- **Dòng 11–18 (Địa chỉ con trỏ thanh ghi bên trong MCP9808):**
  - Mỗi IC I2C giống như một tủ hồ sơ đánh số ngăn từ `0x01` đến `0x08`. Hầu hết các thanh ghi (`0x01..0x07`) rộng **16-bit (2 byte)**, riêng thanh ghi `MCP9808_REG_RESOLUTION` (`0x08`) rộng **8-bit (1 byte)**.
- **Dòng 21–27 (Các bit của thanh ghi 16-bit `CONFIG = 0x01`):**
  - `MCP9808_CFG_HYST_1_5C = (0x01U << 9)`: Bật trễ từ trễ (**Hysteresis $1.5\ ^\circ\text{C}$** ở bit `10:9 = 01`). Nhờ độ trễ $1.5\ ^\circ\text{C}$, nếu ngưỡng cao là $35.0\ ^\circ\text{C}$ mà nhiệt độ thực tế dao động mấp mé $34.99 \leftrightarrow 35.01\ ^\circ\text{C}$, chân `ALERT` sẽ không bị nhấp nháy liên hồi mà giữ ổn định cho tới khi nhiệt độ hạ hẳn xuống dưới $33.5\ ^\circ\text{C}$!
  - `MCP9808_CFG_SHDN = (1U << 8)`: Bit số 8 điều khiển ngủ Shutdown (`1` = ngủ `0.1 µA`, `0` = thức đo liên tục).
  - `MCP9808_CFG_ALERT_CNT = (1U << 3)`: Cho phép xuất tín hiệu ra chân vật lý Pin 3 (`ALERT`).
  - `ALERT_SEL` (bit 2 = `0`: báo động cả 3 ngưỡng Upper/Lower/Crit), `ALERT_POL` (bit 1 = `0`: cực tính **Active-LOW**, khớp với trở kéo lên `R4 = 10 kΩ`), `ALERT_MOD` (bit 0 = `0`: chế độ **Comparator** tự nhả khi nhiệt độ về vùng an toàn mà không cần MCU xóa cờ ngắt).
- **Dòng 29–30:** Theo Datasheet, thanh ghi `0x06` của mọi chip MCP9808 chính hãng Microchip luôn chứa mã nhà sản xuất **`0x0054`**, và byte cao của thanh ghi `0x07` chứa Device ID **`0x04`** (byte thấp là mã Revision silicon).
- **Dòng 32–36 (Các biến `static` nội bộ `s_*`):**
  - `i2c_master_bus_handle_t s_bus` & `i2c_master_dev_handle_t s_dev`: Hai **con trỏ ẩn (Opaque Handles)**. `s_bus` đại diện cho bộ điều khiển phần cứng `I2C_NUM_0` của ESP32-H2; `s_dev` đại diện cho thiết bị con địa chỉ `0x18` gắn trên bus đó.
  - `uint16_t s_cached_cfg_reg = MCP9808_CFG_HYST_1_5C;`: **Bản sao bộ đệm (Shadow/Cache Register)** của thanh ghi `CONFIG` lưu trên RAM. Mỗi lần bật/tắt `SHDN` trước và sau phép đo, thay vì phải tốn 1 giao dịch I2C đọc thanh ghi `CONFIG` về rồi mới sửa bit 8 rồi lại ghi xuống, ta chỉ cần bật/tắt bit 8 trên `s_cached_cfg_reg` và tốn đúng **1 lần ghi I2C duy nhất** — giảm 50% thời gian bus I2C hoạt động!

---

### 4.2. Cụm Dòng 38–62: Ba Hàm Giao Tiếp I2C Cấp Thấp & Giải Mã Thứ Tự Byte **Big-Endian**

```c
// Dòng 38–62 của node/components/mcp9808/mcp9808.c
static esp_err_t write_reg16(uint8_t reg, uint16_t val)
{
    uint8_t buf[3] = {
        reg,
        (uint8_t)((val >> 8) & 0xFFU),
        (uint8_t)(val & 0xFFU),
    };
    return i2c_master_transmit(s_dev, buf, sizeof(buf), 100);
}

static esp_err_t write_reg8(uint8_t reg, uint8_t val)
{
    uint8_t buf[2] = { reg, val };
    return i2c_master_transmit(s_dev, buf, sizeof(buf), 100);
}

static esp_err_t read_reg16(uint8_t reg, uint16_t *out)
{
    uint8_t rx[2] = {0};
    esp_err_t err = i2c_master_transmit_receive(s_dev, &reg, 1, rx, 2, 100);
    if (err == ESP_OK && out) {
        *out = (uint16_t)(((uint16_t)rx[0] << 8) | rx[1]);
    }
    return err;
}
```

#### Giải thích cực kỳ chi tiết về Mảng, Con trỏ và Big-Endian vs Little-Endian:
- **Tại sao không được truyền thẳng địa chỉ `&val` của biến `uint16_t val` vào hàm gửi I2C?**
  - CPU RISC-V của ESP32-H2 lưu số 16-bit theo chuẩn **Little-Endian** (byte thấp nằm ở địa chỉ nhỏ trước, byte cao nằm sau). Ví dụ `val = 0x0300` nằm trên RAM là `[0x00, 0x03]`.
  - Ngược lại, cảm biến **MCP9808 truyền dữ liệu trên dây I2C theo chuẩn Big-Endian (MSB First — Byte cao đi trước, Byte thấp đi sau)**: `[0x03, 0x00]`!
- **Trong `write_reg16(uint8_t reg, uint16_t val)` (Dòng 38–46):**
  - Mảng `uint8_t buf[3]` xếp đúng 3 byte theo thứ tự khung truyền I2C Write:
    1. `buf[0] = reg`: Địa chỉ thanh ghi muốn ghi (ví dụ `0x01`).
    2. `buf[1] = (uint8_t)((val >> 8) & 0xFFU)`: Dịch phải 8 bit để kéo **Byte cao (MSB)** xuống 8 bit thấp rồi cắt lấy 1 byte.
    3. `buf[2] = (uint8_t)(val & 0xFFU)`: Che mặt nạ `0xFF` lấy **Byte thấp (LSB)**.
  - Gọi `i2c_master_transmit(s_dev, buf, sizeof(buf), 100)`:
    - Trong C, khi truyền tên mảng `buf` vào hàm, nó tự động phân rã (decay) thành con trỏ `&buf[0]` (`const uint8_t *`).
    - `sizeof(buf)` bằng `3` byte.
    - Tham số cuối `100`: Thời gian chờ tối đa (timeout) `100 ms` nếu bus I2C bị treo/kẹt.
- **Trong `write_reg8(uint8_t reg, uint8_t val)` (Dòng 48–52):** Giống hệt `write_reg16` nhưng chỉ gửi 2 byte `[reg, val]`, dành riêng cho thanh ghi 8-bit `MCP9808_REG_RESOLUTION` (`0x08`).
- **Trong `read_reg16(uint8_t reg, uint16_t *out)` (Dòng 54–62):**
  - Giao thức I2C để đọc một thanh ghi cụ thể gồm 2 pha nối liền nhau không nhả bus:
    **`[START] -> [Addr 0x18 + W] -> [Gửi 1 byte reg] -> [REPEATED START] -> [Addr 0x18 + R] -> [Nhận rx[0] MSB + ACK] -> [Nhận rx[1] LSB + NACK] -> [STOP]`**.
  - Hàm `i2c_master_transmit_receive(s_dev, &reg, 1, rx, 2, 100)` thực hiện trọn gói giao dịch kết hợp này:
    - Hãy chú ý sự khác biệt giữa **`&reg`** và **`rx`**: `reg` là một biến đơn `uint8_t` nên phải có dấu **`&`** lấy địa chỉ (`&reg`, độ dài `1`); còn `rx` là mảng `uint8_t rx[2]` nên bản thân tên `rx` đã là địa chỉ `&rx[0]` (độ dài `2`)!
  - **Dòng 59 (`*out = (uint16_t)(((uint16_t)rx[0] << 8) | rx[1]);`):**
    - Ép `rx[0]` (byte cao MSB) lên `uint16_t` rồi dịch trái 8 bit `<< 8`, sau đó ghép OR `|` với `rx[1]` (byte thấp LSB).
    - Dùng toán tử giải tham chiếu **`*out = ...`** để ghi số 16-bit hoàn chỉnh vào biến của hàm gọi (ví dụ `manuf`, `devid`, `raw`).

```mermaid
sequenceDiagram
    participant MCU as ESP32-H2 (I2C Master)
    participant Bus as Đường dây SDA/SCL (100 kHz)
    participant Sensor as MCP9808 (Slave 0x18)

    Note over MCU,Sensor: read_reg16(0x05, &raw) — Giao dịch Combined Write + Repeated-START + Read
    MCU->>Bus: START + [0x18 << 1 | W (0x30)]
    Sensor-->>Bus: ACK
    MCU->>Bus: Byte con trỏ thanh ghi: 0x05 (REG_T_A)
    Sensor-->>Bus: ACK
    MCU->>Bus: REPEATED START + [0x18 << 1 | R (0x31)]
    Sensor-->>Bus: ACK
    Sensor->>Bus: rx[0] = Upper Byte (MSB: Cờ ngưỡng + Dấu + Bits 11..8)
    MCU-->>Bus: ACK
    Sensor->>Bus: rx[1] = Lower Byte (LSB: Bits 7..0)
    MCU-->>Bus: NACK + STOP
    Note over MCU: *out = (rx[0] << 8) | rx[1]
```

---

### 4.3. Cụm Dòng 64–88: Mã Hóa Thanh Ghi Ngưỡng `encode_limit_reg` & Bảng Thời Gian Chuyển Đổi `conv_time_ms`

```c
// Dòng 64–88 của node/components/mcp9808/mcp9808.c
/* Encode 0.01 C integer into MCP9808 limit register format (bits 12..2, 0.25 C step) */
static uint16_t encode_limit_reg(int16_t c100)
{
    /* Round to nearest 0.25 C (25 centi-degrees) */
    int32_t q = (c100 >= 0) ? ((c100 + 12) / 25) : ((c100 - 12) / 25);
    if (q > 500) {
        q = 500;   /* +125.0 C */
    } else if (q < -160) {
        q = -160;  /* -40.0 C */
    }
    uint16_t raw11 = (uint16_t)(q & 0x07FF);
    return (uint16_t)(raw11 << 2);
}

static uint32_t conv_time_ms(mcp9808_resolution_t res)
{
    switch (res) {
    case MCP9808_RES_0_5C:    return 35U;
    case MCP9808_RES_0_25C:   return 70U;
    case MCP9808_RES_0_125C:  return 140U;
    case MCP9808_RES_0_0625C:
    default:                  return 260U;
    }
}
```

#### Giải mã toán học bit của `encode_limit_reg(int16_t c100)` (Dòng 65–76):
Theo Datasheet MCP9808 (Section 5.1.2), 3 thanh ghi ngưỡng `T_UPPER` (`0x02`), `T_LOWER` (`0x03`), `T_CRIT` (`0x04`) có cấu trúc 16-bit hơi khác thanh ghi `T_A`:
- **Bit 15..13:** Không dùng (luôn bằng `000`).
- **Bit 12:** Bit dấu (`0` = dương, `1` = âm).
- **Bit 11..2:** 10 bit giá trị với bước nhảy **$0.25\ ^\circ\text{C}$** (`25` đơn vị `0.01 °C`). Tức là ghép bit `12..2` ta có một **số nguyên bù hai 11-bit** tính theo đơn vị $\frac{1}{4}\ ^\circ\text{C}$!
- **Bit 1..0:** Không dùng (luôn bằng `00`).

Hãy chạy thử từng dòng code với **2 ví dụ thực tế**:
1. **Ví dụ số dương: `c100 = 3500` ($+35.00\ ^\circ\text{C}$):**
   - **Dòng 68 (Chia nguyên có làm tròn tới bội gần nhất của 25):** Trong C, phép chia nguyên `/` cắt cụt phần dư (`3513 / 25 = 140` nhưng `3512 / 25 = 140`). Cộng thêm nửa số chia (`+12` cho số dương, `-12` cho số âm) trước khi chia `25` chính là mẹo làm tròn toán học chuẩn xác mà không cần số thực `float`! Với `3500`: `q = (3500 + 12) / 25 = 140` (vì $140 \times 0.25\ ^\circ\text{C} = 35.00\ ^\circ\text{C}$).
   - **Dòng 69–73 (Kẹp biên an toàn Clamping):** Giữ `q` trong dải vật lý của cảm biến `[-160 .. +500]` (tương ứng $-40.0\ ^\circ\text{C} \dots +125.0\ ^\circ\text{C}$).
   - **Dòng 74 (`raw11 = (uint16_t)(q & 0x07FF)`):** Mặt nạ `0x07FF` = `0b0000_0111_1111_1111` giữ lại đúng **11 bit thấp** (`140` = `0x008C`).
   - **Dòng 75 (`return (uint16_t)(raw11 << 2)`):** Dịch trái 2 bit để đặt 11 bit đó vào đúng vị trí **bit `12..2`** (chừa bit `1..0 = 00` và bit `15..13 = 000`) -> `0x0230`!
2. **Ví dụ số âm: `c100 = -1000` ($-10.00\ ^\circ\text{C}$):**
   - `q = (-1000 - 12) / 25 = -40` (vì $-40 \times 0.25\ ^\circ\text{C} = -10.00\ ^\circ\text{C}$).
   - Biểu diễn bù hai 32-bit của `-40` là `0xFFFFFFD8` (`...1111_1101_1000`).
   - Khi che mặt nạ 11 bit `q & 0x07FF`: xóa sạch các bit `1` thừa từ bit 11 trở lên, giữ lại đúng 11 bit bù hai `0b111_1101_1000` (`0x07D8`, bit số 10 là bit dấu `1`).
   - Dịch trái 2 bit `raw11 << 2`: bit dấu nhảy đúng lên **bit 12**, tạo thành `0b0001_1111_0110_0000` = `0x1F60` — khớp từng bit với bảng ví dụ trong Datasheet Microchip!

- **Hàm `conv_time_ms` (Dòng 78–87):** Theo Datasheet, thời gian chuyển đổi điển hình là `30 / 65 / 130 / 250 ms`. Hàm cộng thêm biên dự phòng an toàn `+5..10 ms` (`35 / 70 / 140 / 260 ms`) để đảm bảo ngay cả khi dao động nội RC của cảm biến trôi theo nhiệt độ, thanh ghi `T_A` chắc chắn đã chốt xong mẫu mới trước khi ESP32-H2 đọc về!

---

### 4.4. Cụm Dòng 89–151: Khởi Tạo Bus I2C, Kiểm Tra Định Danh Chip & Cấu Hình Ban Đầu (`mcp9808_init`)

```c
// Dòng 89–151 của node/components/mcp9808/mcp9808.c
esp_err_t mcp9808_init(const mcp9808_config_t *cfg)
{
    ESP_RETURN_ON_FALSE(cfg != NULL, ESP_ERR_INVALID_ARG, TAG, "null cfg");
    s_cfg = *cfg;

    if (!s_bus) {
        i2c_master_bus_config_t bus_cfg = {
            .i2c_port = I2C_NUM_0,
            .sda_io_num = cfg->sda_io,
            .scl_io_num = cfg->scl_io,
            .clk_source = I2C_CLK_SRC_DEFAULT,
            .glitch_ignore_cnt = 7,
            .flags = {
                /* Schematic already provides external R1=R2=10k pull-ups; internal pull-up adds safety */
                .enable_internal_pullup = 1,
#if SOC_I2C_SUPPORT_SLEEP_RETENTION
                .allow_pd = 1,
#endif
            },
        };
        ESP_RETURN_ON_ERROR(i2c_new_master_bus(&bus_cfg, &s_bus), TAG, "i2c bus init failed");
    }

    if (!s_dev) {
        i2c_device_config_t dev_cfg = {
            .dev_addr_length = I2C_ADDR_BIT_LEN_7,
            .device_address = cfg->i2c_addr,
            .scl_speed_hz = (cfg->scl_speed_hz > 0) ? cfg->scl_speed_hz : 100000U,
        };
        ESP_RETURN_ON_ERROR(i2c_master_bus_add_device(s_bus, &dev_cfg, &s_dev), TAG, "i2c add dev failed");
    }

    uint16_t manuf = 0, devid = 0;
    esp_err_t err = read_reg16(MCP9808_REG_MANUF_ID, &manuf);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "MCP9808 not responding at I2C 0x%02X (SDA=IO%d, SCL=IO%d): %s",
                 cfg->i2c_addr, cfg->sda_io, cfg->scl_io, esp_err_to_name(err));
        return err;
    }
    ESP_RETURN_ON_ERROR(read_reg16(MCP9808_REG_DEVICE_ID, &devid), TAG, "read devid failed");

    if (manuf != MCP9808_EXPECTED_MANUF || ((devid >> 8) & 0xFFU) != MCP9808_EXPECTED_DEVID) {
        ESP_LOGW(TAG, "Unexpected IDs: manuf=0x%04X dev=0x%04X (expected 0x0054 / 0x04xx)", manuf, devid);
    }

    /* Wake first so configuration registers are writable */
    s_cached_cfg_reg = MCP9808_CFG_HYST_1_5C;
    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_CONFIG, s_cached_cfg_reg), TAG, "write cfg failed");
    ESP_RETURN_ON_ERROR(write_reg8(MCP9808_REG_RESOLUTION, (uint8_t)cfg->resolution), TAG, "write res failed");

    /* Wait one initial conversion before optional shutdown */
    vTaskDelay(pdMS_TO_TICKS(conv_time_ms(cfg->resolution)));

    if (cfg->low_power_shutdown_between_reads) {
        ESP_RETURN_ON_ERROR(mcp9808_set_shutdown(true), TAG, "enter shdn failed");
    }

    s_inited = true;
    ESP_LOGI(TAG, "MCP9808 ready at 0x%02X (manuf=0x%04X, rev=0x%02X, res=%d, shdn_cycle=%d)",
             cfg->i2c_addr, manuf, (unsigned)(devid & 0xFFU),
             (int)cfg->resolution, (int)cfg->low_power_shutdown_between_reads);
    return ESP_OK;
}
```

#### Giải thích từng bước khởi tạo:
- **Dòng 91 (`ESP_RETURN_ON_FALSE(cfg != NULL, ESP_ERR_INVALID_ARG, TAG, "null cfg");`):** Nếu điều kiện `cfg != NULL` bị **sai (`false`)**, macro lập tức in dòng lỗi `"null cfg"` kèm nhãn `TAG` và `return ESP_ERR_INVALID_ARG;`.
- **Dòng 92 (`s_cfg = *cfg;`):** Toán tử giải tham chiếu **`*cfg`** lấy toàn bộ nội dung struct mà `cfg` trỏ tới và **sao chép giá trị (struct copy)** vào biến tĩnh `s_cfg` của module.
- **Dòng 94–110 (`if (!s_bus)` -> `i2c_new_master_bus(&bus_cfg, &s_bus)`):**
  - Kiểm tra `!s_bus` để nếu `mcp9808_init` được gọi lại lần 2 cũng không khởi tạo trùng phần cứng `I2C_NUM_0`.
  - `.glitch_ignore_cnt = 7`: Bộ lọc số phần cứng của ESP32-H2 tự động nuốt bỏ các gai nhiễu ngắn hơn 7 chu kỳ xung nhịp nguồn trên dây SDA/SCL.
  - **`#if SOC_I2C_SUPPORT_SLEEP_RETENTION` -> `.allow_pd = 1` (Dòng 104–106):** Cực kỳ quan trọng cho Node Leaf! Trên ESP32-H2, phần cứng hỗ trợ **Sleep Retention** (DMA tự sao lưu toàn bộ thanh ghi ngoại vi I2C vào vùng RAM giữ nguồn trước khi tắt hẳn miền nguồn ngoại vi trong giấc ngủ Light Sleep, rồi tự nạp lại khi thức dậy). Bật `.allow_pd = 1` (Allow Power Down) giúp dòng ngủ Light Sleep giảm sâu tối đa mà không cần khởi tạo lại I2C sau mỗi giấc ngủ!
  - `ESP_RETURN_ON_ERROR(expr, TAG, msg)`: Gọi hàm `expr`; nếu kết quả khác `ESP_OK` thì in log lỗi và `return` ngay mã lỗi đó.
- **Dòng 112–119 (`if (!s_dev)` -> `i2c_master_bus_add_device`):** Đăng ký thiết bị Slave địa chỉ 7-bit `cfg->i2c_addr` (`0x18`), tốc độ `100 kHz` lên bus `s_bus`, nhận về tay cầm `s_dev`.
- **Dòng 121–132 (Xác thực phần cứng qua I2C — "Who Am I"):**
  - Đọc thanh ghi `0x06` (`MANUF_ID`) và `0x07` (`DEVICE_ID`). Nếu lỏng dây SDA/SCL hoặc chưa hàn IC, cảm biến không kéo ACK -> `read_reg16` trả lỗi `ESP_ERR_TIMEOUT` / `ESP_FAIL` -> in rõ chân `SDA=IO10, SCL=IO11` để kỹ sư gỡ lỗi phần cứng ngay lập tức và trả lỗi về cho `node_app` (để `node_app` bật cờ `WSN_FLAG_SENSOR_ERR` chứ không treo chip!).
  - Kiểm tra `manuf == 0x0054` và byte cao `(devid >> 8) & 0xFF == 0x04`.
- **Dòng 135–145:**
  - Đánh thức cảm biến (`SHDN = 0`) với `MCP9808_CFG_HYST_1_5C`, nạp độ phân giải vào thanh ghi `0x08`.
  - Chờ 1 chu kỳ chuyển đổi đầu tiên `vTaskDelay(pdMS_TO_TICKS(conv_time_ms(cfg->resolution)))` để thanh ghi `T_A` có sẵn giá trị nhiệt độ thực ngay từ giây đầu tiên (`pdMS_TO_TICKS` đổi mili-giây sang số nhịp Tick của FreeRTOS).
  - Nếu là Node Leaf (`cfg->low_power_shutdown_between_reads == true`), đưa ngay cảm biến về chế độ ngủ `0.1 µA` (`mcp9808_set_shutdown(true)`).
- **Dòng 146–150:** Đặt cờ `s_inited = true`, in thông tin Revision silicon `devid & 0xFFU` và trả về `ESP_OK`.

---

### 4.5. Cụm Dòng 153–194: Quản Lý Ngủ Shutdown `0.1 µA` & Cài Cửa Sổ Ngưỡng Phần Cứng `ALERT`

```c
// Dòng 153–194 của node/components/mcp9808/mcp9808.c
esp_err_t mcp9808_set_shutdown(bool shutdown)
{
    if (!s_dev) {
        return ESP_ERR_INVALID_STATE;
    }
    if (shutdown) {
        s_cached_cfg_reg |= MCP9808_CFG_SHDN;
    } else {
        s_cached_cfg_reg &= (uint16_t)(~MCP9808_CFG_SHDN);
    }
    return write_reg16(MCP9808_REG_CONFIG, s_cached_cfg_reg);
}

esp_err_t mcp9808_set_alert_window(int16_t high_c100, int16_t low_c100, bool enable_alert_pin)
{
    if (!s_dev) {
        return ESP_ERR_INVALID_STATE;
    }
    bool was_shdn = (s_cached_cfg_reg & MCP9808_CFG_SHDN) != 0;
    if (was_shdn) {
        /* Datasheet: limit/config registers cannot be modified while SHDN=1 */
        ESP_RETURN_ON_ERROR(mcp9808_set_shutdown(false), TAG, "wake for threshold write failed");
    }

    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_T_UPPER, encode_limit_reg(high_c100)), TAG, "write T_UPPER");
    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_T_LOWER, encode_limit_reg(low_c100)), TAG, "write T_LOWER");
    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_T_CRIT, encode_limit_reg((int16_t)(high_c100 + 500))), TAG, "write T_CRIT");

    if (enable_alert_pin) {
        /* Comparator mode, Active-Low open-drain (matches R4 10k pull-up on GPIO12) */
        s_cached_cfg_reg |= MCP9808_CFG_ALERT_CNT;
        s_cached_cfg_reg &= (uint16_t)(~(MCP9808_CFG_ALERT_POL | MCP9808_CFG_ALERT_MOD | MCP9808_CFG_ALERT_SEL));
    } else {
        s_cached_cfg_reg &= (uint16_t)(~MCP9808_CFG_ALERT_CNT);
    }
    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_CONFIG, s_cached_cfg_reg), TAG, "write alert cfg");

    if (was_shdn) {
        ESP_RETURN_ON_ERROR(mcp9808_set_shutdown(true), TAG, "restore shdn");
    }
    return ESP_OK;
}
```

#### Giải thích phép thao tác bit (Bitwise Set / Clear) & Quy tắc Datasheet:
- **Trong `mcp9808_set_shutdown` (Dòng 153–164):**
  - **Bật 1 bit (`|=`):** `s_cached_cfg_reg |= MCP9808_CFG_SHDN;` bật bit 8 lên `1`, giữ nguyên tất cả 15 bit còn lại.
  - **Xóa 1 bit (`&= ~`):** `~MCP9808_CFG_SHDN` đảo bit 8 thành `0` và tất cả các bit khác thành `1` (`0xFEFF`). Khi `AND` (`&=`) với `s_cached_cfg_reg`, riêng bit 8 bị ép về `0` còn 15 bit kia giữ nguyên!
- **Trong `mcp9808_set_alert_window` (Dòng 166–194):**
  - **Cạm bẫy phần cứng trong Datasheet (Dòng 171–175):** Microchip quy định rõ khi cảm biến đang ở trạng thái `SHDN = 1`, các thanh ghi ngưỡng `T_UPPER`, `T_LOWER`, `T_CRIT` và các bit cấu hình `CONFIG` bị khóa không cho ghi! Vì vậy hàm kiểm tra `was_shdn`: nếu đang ngủ thì phải đánh thức tạm thời (`mcp9808_set_shutdown(false)`), nạp xong xuôi rồi ở dòng 190–192 mới đưa về ngủ lại như cũ (`mcp9808_set_shutdown(true)`).
  - **Dòng 177–179:** Mã hóa và ghi 3 ngưỡng: `T_UPPER = high_c100`, `T_LOWER = low_c100`, và ngưỡng tới hạn khẩn cấp `T_CRIT = high_c100 + 500` (cao hơn ngưỡng trên đúng $+5.00\ ^\circ\text{C}$).
  - **Dòng 181–188:** Nếu `enable_alert_pin == true`, bật bit `ALERT_CNT = 1` và xóa bộ 3 bit `ALERT_POL = 0` (Active-LOW), `ALERT_MOD = 0` (Comparator), `ALERT_SEL = 0` (theo dõi toàn bộ cửa sổ ngưỡng), rồi ghi xuống thanh ghi `CONFIG`.

---

### 4.6. Cụm Dòng 196–231: Đọc Thanh Ghi `T_A = 0x05`, Mở Rộng Dấu Bù Hai 13-Bit & Đổi Sang `0.01 °C` (`mcp9808_read`)

```c
// Dòng 196–231 của node/components/mcp9808/mcp9808.c
esp_err_t mcp9808_read(mcp9808_sample_t *out)
{
    ESP_RETURN_ON_FALSE(out != NULL, ESP_ERR_INVALID_ARG, TAG, "null out");
    if (!s_inited || !s_dev) {
        return ESP_ERR_INVALID_STATE;
    }

    if (s_cfg.low_power_shutdown_between_reads) {
        ESP_RETURN_ON_ERROR(mcp9808_set_shutdown(false), TAG, "wake failed");
        vTaskDelay(pdMS_TO_TICKS(conv_time_ms(s_cfg.resolution)));
    }

    uint16_t raw = 0;
    esp_err_t err = read_reg16(MCP9808_REG_T_A, &raw);

    if (s_cfg.low_power_shutdown_between_reads) {
        (void)mcp9808_set_shutdown(true);
    }
    ESP_RETURN_ON_ERROR(err, TAG, "read T_A failed");

    out->flag_t_crit  = (raw & 0x8000U) != 0;
    out->flag_t_upper = (raw & 0x4000U) != 0;
    out->flag_t_lower = (raw & 0x2000U) != 0;

    /* Sign-extend 13-bit two's complement value (bit 12 = sign, LSB = 0.0625 C = 1/16 C) */
    int16_t raw13 = (int16_t)(raw & 0x1FFFU);
    if (raw13 & 0x1000) {
        raw13 |= (int16_t)0xE000;
    }

    out->temp_c = (float)raw13 * 0.0625f;
    /* Exact integer centi-degrees: raw13 * 100 / 16 = raw13 * 25 / 4 with rounding */
    int32_t num = (int32_t)raw13 * 25;
    out->temp_c100 = (int16_t)((num >= 0) ? ((num + 2) / 4) : ((num - 2) / 4));
    return ESP_OK;
}
```

Đây là hàm tinh hoa nhất của toàn bộ driver cảm biến! Hãy phân tích kỹ **3 cơ chế vàng** bên trong hàm này:

#### Cơ chế 1: Chu trình Đánh thức -> Ngủ Light Sleep chờ ADC -> Đọc -> Đưa về Shutdown `0.1 µA` (Dòng 203–214)

```mermaid
sequenceDiagram
    participant Task as wsn_node_app (ESP32-H2)
    participant PM as FreeRTOS Tickless Light Sleep
    participant IC as MCP9808-E/MS

    Note over IC: Đang ngủ SHDN=1 (0.1 µA) suốt 9.74 giây
    Task->>IC: I2C write CONFIG: SHDN=0 (Thức dậy ~200 µA, bắt đầu ADC)
    Task->>PM: vTaskDelay(260 ms)
    Note over Task,PM: CPU + Radio ESP32-H2 ngủ Light Sleep trong 260 ms!<br/>Trong lúc đó ADC bên trong MCP9808 tự đo nhiệt độ.
    PM-->>Task: Hết 260 ms -> CPU thức dậy
    Task->>IC: I2C read REG_T_A (0x05) -> lấy 16-bit raw
    Task->>IC: I2C write CONFIG: SHDN=1 (Quay về ngủ 0.1 µA ngay!)
    Note over Task: Ngay cả khi read_reg16 bị lỗi, dòng 212 vẫn cố đưa IC về ngủ<br/>trước khi kiểm tra ESP_RETURN_ON_ERROR(err) ở dòng 214!
```

#### Cơ chế 2: Cấu trúc bit thanh ghi `T_A (0x05)` và Phép Mở Rộng Dấu Bù Hai 13-bit (`Sign Extension`) (Dòng 216–224)

Sơ đồ 16 bit của biến `uint16_t raw` vừa đọc từ thanh ghi `0x05`:

| Bit 15 (`0x8000`) | Bit 14 (`0x4000`) | Bit 13 (`0x2000`) | Bit 12 (`0x1000`) | Bit 11 .. Bit 4 | Bit 3 .. Bit 0 |
| :---: | :---: | :---: | :---: | :---: | :---: |
| `T_A >= T_CRIT` | `T_A > T_UPPER` | `T_A < T_LOWER` | **SIGN (`0`=`+`, `1`=`-`)** | Phần nguyên ($2^7 \dots 2^0\ ^\circ\text{C}$) | Phần lẻ ($2^{-1} \dots 2^{-4}\ ^\circ\text{C}$) |

- **Dòng 216–218:** Dùng mặt nạ `0x8000U` (bit 15), `0x4000U` (bit 14), `0x2000U` (bit 13) để tách 3 cờ ngưỡng phần cứng lưu vào `out->flag_t_crit`, `out->flag_t_upper`, `out->flag_t_lower`.
- **Dòng 221 (`int16_t raw13 = (int16_t)(raw & 0x1FFFU);`):**
  - Mặt nạ `0x1FFFU` = `0b0001_1111_1111_1111` cắt bỏ 3 bit cờ ở bit `15..13` (biến chúng thành `000`), giữ lại đúng **13 bit nhiệt độ** ở bit `12..0`.
- **Tại sao bắt buộc phải có Dòng 222–224 (`if (raw13 & 0x1000) { raw13 |= (int16_t)0xE000; }`)?**
  - Trong C, kiểu `int16_t` là số bù hai **16-bit** (lấy **bit 15** làm bit dấu!), trong khi con số của MCP9808 chỉ rộng **13-bit** (lấy **bit 12** làm bit dấu!).
  - **Thử với nhiệt độ dương $+25.25\ ^\circ\text{C}$** ($25.25 / 0.0625 = +404 = \text{0x0194}$):
    - Sau `& 0x1FFFU`: `raw13 = 0b0000_0001_1001_0100`. Bit 12 (`0x1000`) bằng `0` -> lệnh `if` không chạy -> `raw13 = +404` (Đúng!).
  - **Thử với nhiệt độ âm $-10.25\ ^\circ\text{C}$** ($-10.25 / 0.0625 = -164$):
    - Ở dạng bù hai 13-bit, `-164` là `0b1_1111_0101_1100` (`0x1F5C`), giả sử kèm cờ `T_A < T_LOWER` (bit 13 = `1`) nên `raw = 0x3F5C`.
    - Sau `raw & 0x1FFFU`: `raw13` có dạng 16-bit là `0b0001_1111_0101_1100` (`0x1F5C`). **Nguy hiểm!** Vì 3 bit đầu `15..13` đang là `000`, nếu đem dùng ngay thì CPU 16-bit sẽ tưởng đây là số **DƯƠNG `+8028`** ($+501.75\ ^\circ\text{C}$) chứ không phải `-164`!
    - Quy tắc **Mở rộng dấu (Sign Extension)** của số học bù hai nói rằng: *Muốn nâng một số bù hai từ 13-bit lên 16-bit mà giữ nguyên giá trị, ta phải nhân bản bit dấu (bit 12) lấp đầy toàn bộ các bit cao mới thêm vào (bit 15, 14, 13)*!
    - Khi bit 12 bằng `1` (`raw13 & 0x1000` khác 0), phép `raw13 |= 0xE000` (`0b1110_0000_0000_0000`) lấp 3 số `1` vào bit `15..13`, biến `0x1F5C` thành **`0xFF5C`** (`0b1111_1111_0101_1100`), mà trong hệ bù hai 16-bit `0xFF5C` chính xác tuyệt đối là **`-164`** ($-164 \times 0.0625 = -10.25\ ^\circ\text{C}$)!

#### Cơ chế 3: Đổi sang đơn vị `0.01 °C` (`temp_c100`) thuần số nguyên không sai số (Dòng 226–230)
- **Dòng 226:** `out->temp_c = (float)raw13 * 0.0625f;` tính giá trị `float` bằng độ C.
- **Dòng 228–229:** Mỗi đơn vị `raw13` bằng $\frac{1}{16}\ ^\circ\text{C}$. Muốn đổi sang đơn vị $\frac{1}{100}\ ^\circ\text{C}$ (`c100`):
  $$\text{temp\_c100} = \text{raw13} \times \frac{100}{16} = \frac{\text{raw13} \times 25}{4}$$
  - Bước `0.0625 °C` là `6.25` centi-degree: ta nhân `int32_t num = (int32_t)raw13 * 25;` (dùng `int32_t` để không bao giờ tràn 16-bit), rồi chia `4` kèm làm tròn đối xứng `+2` (nếu `num >= 0`) hoặc `-2` (nếu `num < 0`).
  - Thử kiểm tra: `raw13 = +404` ($25.25\ ^\circ\text{C}$) -> `num = 10100` -> `(10100 + 2) / 4 = 2525` ($25.25\ ^\circ\text{C}$); `raw13 = +405` ($25.3125\ ^\circ\text{C}$) -> `num = 10125` -> `(10125 + 2) / 4 = 2531` ($25.31\ ^\circ\text{C}$). Vừa nhanh gấp nhiều lần phép toán dấu chấm động mềm, vừa chính xác tuyệt đối tới từng `0.01 °C`!

---

## 5. Tổng Kết Kiến Thức C Nhúng Rút Ra Từ Bài 03

| Khái niệm trong code | Ý nghĩa cốt lõi cho người mới học |
| :--- | :--- |
| `(rx[0] << 8) \| rx[1]` | Ghép 2 byte **Big-Endian** từ dây I2C thành số 16-bit độc lập với kiến trúc Little-Endian của CPU. |
| `ESP_RETURN_ON_FALSE` / `ESP_RETURN_ON_ERROR` | Xử lý lỗi mềm (trả mã lỗi thay vì `abort()`), giúp Node vẫn sống và báo cờ `SENSOR_ERR` khi lỏng cáp I2C. |
| `s_cached_cfg_reg` | Kỹ thuật Shadow Register lưu đệm thanh ghi `CONFIG` trên RAM, cắt giảm 50% lưu lượng bus I2C mỗi lần bật/tắt `SHDN`. |
| `if (raw13 & 0x1000) raw13 \|= 0xE000;` | Mở rộng bit dấu (Sign Extension) từ số bù hai 13-bit lên `int16_t` 16-bit để đọc đúng nhiệt độ âm dưới $0\ ^\circ\text{C}$. |
| `(raw13 * 25 +/- 2) / 4` | Đổi bước $\frac{1}{16}\ ^\circ\text{C}$ sang $0.01\ ^\circ\text{C}$ thuần số nguyên có làm tròn đối xứng, không sai số float. |
| `.allow_pd = 1` + `SHDN = 1` (`0.1 µA`) | Phối hợp tắt nguồn ngoại vi I2C khi ESP32-H2 ngủ Light Sleep và đưa MCP9808 về `0.1 µA` giữa các lần lấy mẫu. |
