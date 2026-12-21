# 02.3 – Module `wsn_backoff`: Tránh xung đột bằng Jitter & Lùi mũ nhị phân (BEB)

Files: `firmware/components/wsn_backoff/CMakeLists.txt`, `include/wsn_backoff.h`, `wsn_backoff.c`.

## 0. Vấn đề module này giải quyết
Giả sử 5 node cùng chu kỳ báo cáo 30 s. Sau vài chu kỳ, đồng hồ của chúng dễ "khóa pha" và **cùng phát tại một mili-giây** → va chạm ở Relay/Gateway (bài T4). Có hai công cụ:

| Công cụ | Hàm | Dùng khi nào |
|---|---|---|
| **Jitter** (nhiễu ngẫu nhiên ±x%) | `wsn_jitter_period_ms` | Đặt lịch lần gửi *kế tiếp* → phá đồng bộ |
| **Truncated Binary Exponential Backoff** | `wsn_backoff_next_delay` | Gửi mà **không nhận ACK** → chờ ngẫu nhiên, mỗi lần chờ lâu gấp đôi |

(Lớp MAC IEEE 802.15.4 đã có CSMA/CA phần cứng; module này là lớp bảo vệ thứ hai ở tầng ứng dụng.)

## 1. `CMakeLists.txt`
```cmake
idf_component_register(
    SRCS "wsn_backoff.c"
    INCLUDE_DIRS "include"
    REQUIRES esp_hw_support
)
```
- `idf_component_register`: lệnh của ESP-IDF khai báo "thư mục này là một component".
- `SRCS`: danh sách file `.c` cần biên dịch.
- `INCLUDE_DIRS "include"`: thư mục chứa header công khai; component khác `#include "wsn_backoff.h"` được nhờ dòng này.
- `REQUIRES esp_hw_support`: phụ thuộc component chứa `esp_random()` (bộ sinh số ngẫu nhiên phần cứng).

## 2. `wsn_backoff.h`
```c
#pragma once
```
Chống include trùng: nếu hai file cùng include header này, trình biên dịch chỉ đọc một lần (tránh lỗi "redefinition").

```c
#include <stdbool.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
```
- `stdbool.h` cho kiểu `bool`; `stdint.h` cho `uint8_t`, `uint32_t`.
- `extern "C"` chỉ có tác dụng khi file được biên dịch bằng C++: bảo trình biên dịch C++ đừng "xáo tên hàm" (name mangling) để C và C++ liên kết được với nhau.

```c
typedef struct {
    uint32_t min_backoff_ms;
    uint32_t max_backoff_ms;
    uint8_t  max_retries;
    uint8_t  attempt;
} wsn_backoff_t;
```
- `typedef struct {...} wsn_backoff_t;` tạo **kiểu mới** tên `wsn_backoff_t` (hậu tố `_t` = type).
- `uint32_t ..._ms`: thời gian mili-giây, 32-bit đủ chứa ~49 ngày; hậu tố `_ms` ghi rõ đơn vị.
- `uint8_t max_retries, attempt`: số lần thử rất nhỏ (0..255) nên 1 byte là đủ.
- Struct này là "bộ nhớ của máy trạng thái": gọi lần nào cũng phải truyền cùng một biến `wsn_backoff_t` để nó nhớ đã thử mấy lần.

Các nguyên mẫu hàm (chỉ khai báo, phần ruột ở `.c`):
```c
void wsn_backoff_init(wsn_backoff_t *bo, uint32_t min_ms, uint32_t max_ms, uint8_t max_retries);
void wsn_backoff_reset(wsn_backoff_t *bo);
bool wsn_backoff_next_delay(wsn_backoff_t *bo, uint32_t *out_delay_ms);
uint32_t wsn_jitter_period_ms(uint32_t base_ms, uint8_t jitter_pct);
```
- `wsn_backoff_t *bo` là **con trỏ tới struct**: hàm cần *sửa* biến của người gọi (tăng `attempt`), nên phải nhận địa chỉ chứ không nhận bản sao.
- `uint32_t *out_delay_ms` là **tham số đầu ra**: hàm đã dùng giá trị `return` để báo "còn được thử nữa không" (`bool`), nên kết quả thứ hai (thời gian chờ) trả về qua con trỏ.

## 3. `wsn_backoff.c`
### 3.1 `wsn_backoff_init`
```c
void wsn_backoff_init(wsn_backoff_t *bo, uint32_t min_ms, uint32_t max_ms, uint8_t max_retries)
{
    if (!bo) { return; }
    bo->min_backoff_ms = (min_ms > 0) ? min_ms : 200U;
    bo->max_backoff_ms = (max_ms >= bo->min_backoff_ms) ? max_ms : bo->min_backoff_ms;
    bo->max_retries = max_retries;
    bo->attempt = 0;
}
```
- `if (!bo) return;` – `!bo` đúng khi `bo == NULL`. Truy cập qua con trỏ NULL làm chip reset, nên luôn kiểm tra trước.
- `bo->min_backoff_ms`: mũi tên `->` = "đi theo địa chỉ `bo` rồi lấy trường"; tương đương `(*bo).min_backoff_ms`.
- Toán tử 3 ngôi `điều_kiện ? a : b`: nếu `min_ms` bằng 0 thì ép về 200 ms (tránh cửa sổ chờ bằng 0, vô nghĩa). Hậu tố `U` = unsigned.
- Dòng 3 đảm bảo `max >= min` (cấu hình sai thì lấy max = min).

### 3.2 `wsn_backoff_reset`
Chỉ đặt `bo->attempt = 0;` – gọi sau khi gửi thành công hoặc trước gói mới.

### 3.3 `wsn_backoff_next_delay` – trái tim thuật toán BEB
```c
if (!bo || bo->attempt >= bo->max_retries) { return false; }
bo->attempt++;
uint8_t shift = (bo->attempt > 10) ? 10 : bo->attempt;
uint64_t window = (uint64_t)bo->min_backoff_ms << shift;
if (window > bo->max_backoff_ms) { window = bo->max_backoff_ms; }
uint32_t half = (uint32_t)(window / 2U);
uint32_t span = (uint32_t)window - half;
uint32_t delay = half + ((span > 0) ? (esp_random() % (span + 1U)) : 0U);
if (out_delay_ms) { *out_delay_ms = (delay > 20U) ? delay : 20U; }
return true;
```
- Hết số lần thử → `return false` (người gọi bỏ cuộc).
- **Cửa sổ lùi**: $W_k=\min(B_{max},\, B_{min}\cdot 2^k)$. Dịch trái `x << k` = nhân `x` với $2^k$. Ví dụ `min=280`, `k=2`: `280 << 2 = 1120`. Nhị phân: 280 = `100011000`; dịch 2 bit → `10001100000` = 1120.
- `(uint64_t)` ép kiểu **trước** khi dịch: nếu dịch trên `uint32_t` thì `min << 10` có thể tràn 32-bit. `shift` bị chặn ≤ 10 để cũng không dịch quá lớn.
- Cắt ngọn (truncated): không để cửa sổ vượt `max_backoff_ms`.
- Chọn thời gian chờ ngẫu nhiên trong `[W/2, W]`: `half` là cận dưới; `span` là độ rộng; `esp_random() % (span+1)` cho số ngẫu nhiên `0..span`. (Giữ cận dưới `W/2` để không chờ quá ngắn, mà vẫn ngẫu nhiên để hai node không retry trùng nhau.)
- `if (out_delay_ms)`: chỉ ghi nếu người gọi thực sự cung cấp con trỏ; `*out_delay_ms = ...` ghi vào biến của người gọi. `(delay>20U)?delay:20U` đảm bảo tối thiểu 20 ms.

Ví dụ với `min=280, max=3200, retries=3`: lần 1 chờ ∈ [280, 560]; lần 2 ∈ [560, 1120]; lần 3 ∈ [1120, 2240].

```mermaid
flowchart TD
    A[Gửi gói] --> B{Nhận ACK trong timeout?}
    B -- Có --> C[Xong, reset attempt]
    B -- Không --> D{wsn_backoff_next_delay trả true?}
    D -- Không --> E[Bỏ cuộc - giữ gói trong Ring Buffer]
    D -- Có --> F[vTaskDelay delay_ms ngẫu nhiên] --> A
```

### 3.4 `wsn_jitter_period_ms`
```c
if (jitter_pct == 0 || base_ms < 200U) { return (base_ms < 200U) ? 200U : base_ms; }
if (jitter_pct > 40U) { jitter_pct = 40U; }
uint32_t delta = (uint32_t)(((uint64_t)base_ms * jitter_pct) / 100ULL);
if (delta == 0) { return base_ms; }
uint32_t r = esp_random() % (2U * delta + 1U);
int64_t val = (int64_t)base_ms - (int64_t)delta + (int64_t)r;
return (val < 200) ? 200U : (uint32_t)val;
```
- Chặn jitter tối đa 40% để chu kỳ không lệch quá nhiều.
- `delta = base * pct / 100`, nhân bằng `uint64_t` để không tràn (30000×40 vẫn nhỏ nhưng 3.600.000 ms ×40 = 144.000.000 đã gần giới hạn của an toàn; dùng 64-bit cho chắc).
- `r ∈ [0, 2·delta]`; kết quả `base − delta + r ∈ [base−delta, base+delta]` → đúng ±pct%.
- Dùng `int64_t` có dấu để phép trừ không "quấn vòng" thành số khổng lồ nếu `delta > base`.
- Ví dụ `base = 30000`, `pct = 10` → `delta = 3000` → kết quả ∈ [27000, 33000] ms.
