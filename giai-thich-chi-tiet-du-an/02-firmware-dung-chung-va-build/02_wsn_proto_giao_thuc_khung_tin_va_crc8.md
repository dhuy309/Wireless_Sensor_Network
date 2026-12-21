# BÀI 02: GIAO THỨC KHUNG TIN NHỊ PHÂN `wsn_proto` VÀ THUẬT TOÁN KIỂM TRA LỖI CRC-8

> **Đối tượng đọc:** Sinh viên mới bắt đầu học lập trình C nhúng (cần nắm vững kiểu dữ liệu `stdint.h`, phép toán bit, `struct`, thuộc tính `packed`, con trỏ `void *` và thứ tự byte Little-Endian).  
> **Mục tiêu bài học:** Giải thích chi tiết **100% từng dòng code** của component dùng chung `firmware/components/wsn_proto` (gồm `CMakeLists.txt`, toàn bộ 180 dòng `include/wsn_proto.h` và toàn bộ 53 dòng `wsn_proto.c`). Đây chính là **"ngôn ngữ chung"** mà cả 5 nút cảm biến ESP32-H2 và trạm trung tâm Gateway ESP32-C6 sử dụng để trò chuyện qua sóng vô tuyến Zigbee IEEE 802.15.4.

---

## Mục lục

1. [Tại sao mạng Zigbee không gửi chuỗi JSON mà phải dùng khung nhị phân (Binary Packed Struct)?](#1-tại-sao-mạng-zigbee-không-gửi-chuỗi-json-mà-phải-dùng-khung-nhị-phân-binary-packed-struct)
2. [File 1: `firmware/components/wsn_proto/CMakeLists.txt` (Dòng 1–4)](#2-file-1-firmwarecomponentswsn_protocmakeliststxt-dòng-14)
3. [File 2: `firmware/components/wsn_proto/include/wsn_proto.h` (Toàn bộ Dòng 1–180)](#3-file-2-firmwarecomponentswsn_protoincludewsn_protoh-toàn-bộ-dòng-1180)
   - [3.1. Chỉ thị chống đụng độ Header & Tương thích C/C++ (Dòng 1–10 & 178–180)](#31-chỉ-thị-chống-đụng-độ-header--tương-thích-cc-dòng-110--178180)
   - [3.2. Giới hạn 127 byte của khung IEEE 802.15.4 và các hằng định danh Zigbee (Dòng 11–28)](#32-giới-hạn-127-byte-của-khung-ieee-802154-và-các-hằng-định-danh-zigbee-dòng-1128)
   - [3.3. Kiểu liệt kê `wsn_cmd_id_t` — Bảng mã lệnh hai chiều Node ↔ Gateway (Dòng 29–38)](#33-kiểu-liệt-kê-wsn_cmd_id_t--bảng-mã-lệnh-hai-chiều-node--gateway-dòng-2938)
   - [3.4. Phép dịch bit `(1U << n)`, Cờ trạng thái `WSN_FLAG_*`, Mặt nạ `WSN_CFG_MASK_*` và Giới hạn tham số (Dòng 40–60)](#34-phép-dịch-bit-1u--n-cờ-trạng-thái-wsn_flag_-mặt-nạ-wsn_cfg_mask_-và-giới-hạn-tham-số-dòng-4060)
   - [3.5. Kiến thức cốt lõi bắt buộc: Kiểu số nguyên cố định `stdint.h`, Điểm cố định `_c100` và `__attribute__((packed))`](#35-kiến-thức-cốt-lõi-bắt-buộc-kiểu-số-nguyên-cố-định-stdinth-điểm-cố-định-_c100-và-__attribute__packed)
   - [3.6. Giải phẫu từng byte của 7 cấu trúc gói tin (Dòng 61–152)](#36-giải-phẫu-từng-byte-của-7-cấu-trúc-gói-tin-dòng-61152)
   - [3.7. Nguyên mẫu 4 hàm giao thức (Dòng 154–180)](#37-nguyên-mẫu-4-hàm-giao-thức-dòng-154180)
4. [File 3: `firmware/components/wsn_proto/wsn_proto.c` (Toàn bộ Dòng 1–53)](#4-file-3-firmwarecomponentswsn_protowsn_protoc-toàn-bộ-dòng-153)
   - [4.1. Khai báo thư viện `#include` (Dòng 1–3)](#41-khai-báo-thư-viện-include-dòng-13)
   - [4.2. Hàm `wsn_crc8` — Con trỏ `const void *` và Chạy tay từng bit đa thức CRC-8 `0x31` (Dòng 4–19)](#42-hàm-wsn_crc8--con-trỏ-const-void--và-chạy-tay-từng-bit-đa-thức-crc-8-0x31-dòng-419)
   - [4.3. Hàm `wsn_pkt_finalize` — Đóng dấu gói tin qua con trỏ mảng byte `uint8_t *b` (Dòng 21–30)](#43-hàm-wsn_pkt_finalize--đóng-dấu-gói-tin-qua-con-trỏ-mảng-byte-uint8_t-b-dòng-2130)
   - [4.4. Hàm `wsn_pkt_validate` — Ba lớp khiên kiểm duyệt gói tin thu từ sóng radio (Dòng 32–43)](#44-hàm-wsn_pkt_validate--ba-lớp-khiên-kiểm-duyệt-gói-tin-thu-từ-sóng-radio-dòng-3243)
   - [4.5. Hàm `wsn_ieee_to_str` — Đảo ngược Little-Endian sang chuỗi MAC EUI-64 bằng `snprintf` (Dòng 45–53)](#45-hàm-wsn_ieee_to_str--đảo-ngược-little-endian-sang-chuỗi-mac-eui-64-bằng-snprintf-dòng-4553)

---

## 1. Tại sao mạng Zigbee không gửi chuỗi JSON mà phải dùng khung nhị phân (Binary Packed Struct)?

Khi lập trình Web (Wi-Fi / Ethernet), một gói tin MTU dài tới **1500 bytes** và tốc độ mạng hàng trăm Mbps, nên lập trình viên thường gửi văn bản JSON dài dòng như:
```json
{"node_id":3,"ieee":"40:4c:ca:ff:fe:5a:12:34","boot_id":7,"seq":142,"uptime_ms":852000,"temp":25.44,"rssi":-62,"lqi":210}
```
Chuỗi JSON trên dài tới **250–320 bytes**!

Ngược lại, sóng **Zigbee (chuẩn vật lý IEEE 802.15.4)** được thiết kế cho cảm biến chạy pin siêu tiết kiệm điện với tốc độ truyền thô chỉ **250 kbps** và **kích thước khung vật lý tối đa (PHY PSDU) chỉ vẻn vẹn 127 bytes**! Trong 127 bytes đó, các tầng giao thức bên dưới đã lấy mất gần hai phần ba để ghi địa chỉ định tuyến và mã hóa bảo mật:

```mermaid
flowchart LR
    subgraph Frame127["Khung vật lý IEEE 802.15.4 tối đa = 127 Bytes"]
        direction LR
        MAC["MAC Header<br/>(9..23 B)"] --- NWK["Zigbee NWK +<br/>Security AES-CCM*<br/>(22..30 B)"] --- APS["APS + ZCL<br/>Custom Header<br/>(11..13 B)"] --- PAY["Tải ứng dụng<br/>wsn_proto<br/>(Tối đa ~42..50 B!<br/>Thực tế: <= 39 B)"] --- FCS["MAC CRC-16<br/>(2 B)"]
    end
```

Nếu bạn gửi chuỗi JSON 250 bytes qua Zigbee, tầng APS sẽ phải **cắt mảnh gói tin (APS Fragmentation)** thành 5–6 khung nhỏ phát liên tiếp: vừa làm tốn pin gấp 6 lần, vừa khiến xác suất rớt gói trên đường truyền đa chặng tăng vọt!

Nhờ đóng gói nhị phân trực tiếp bằng `struct __attribute__((packed))` trong `wsn_proto`, **toàn bộ 19 thông số đo đạc và chẩn đoán mạng của Node được nén gọn vào đúng 39 bytes** — nằm lọt thỏm bên trong **một khung sóng 802.15.4 duy nhất**! Khi gói 39 bytes này bay về tới Gateway ESP32-C6 (nơi đã có nguồn USB và mạng Wi-Fi băng thông rộng), Gateway mới giải nén 39 bytes nhị phân đó thành văn bản JSON đẹp đẽ gửi lên máy chủ FastAPI.

---

## 2. File 1: `firmware/components/wsn_proto/CMakeLists.txt` (Dòng 1–4)

Nội dung nguyên bản toàn bộ 4 dòng:

```cmake
idf_component_register(
    SRCS "wsn_proto.c"
    INCLUDE_DIRS "include"
)
```

### Giải thích chi tiết từng dòng:

- **Dòng 1 & Dòng 4 (`idf_component_register(...)`):** Đăng ký thư mục `wsn_proto` trở thành một component hợp lệ của ESP-IDF.
- **Dòng 2 (`SRCS "wsn_proto.c"`):** Khai báo file mã nguồn duy nhất cần biên dịch là `wsn_proto.c`.
- **Dòng 3 (`INCLUDE_DIRS "include"`):** Khai báo thư mục con `include/` chứa file tiêu đề công khai `wsn_proto.h`. Bất kỳ component nào khác ở Node hoặc Gateway chỉ cần ghi `REQUIRES wsn_proto` là có thể viết `#include "wsn_proto.h"` ngay lập tức.
- **Điểm đáng chú ý về kiến trúc:** Tại sao file này **KHÔNG có dòng `REQUIRES` nào cả**?
  - Bởi vì `wsn_proto` được thiết kế theo nguyên tắc **Thuần ngôn ngữ C chuẩn (Pure Standard C99)** — chỉ dùng `<stdbool.h>`, `<stddef.h>`, `<stdint.h>`, `<stdio.h>` của trình biên dịch chứ không dính dáng tới bất kỳ phần cứng ngoại vi nào! Nhờ sự độc lập tuyệt đối này, nó biên dịch trơn tru trên cả ESP32-H2, ESP32-C6, hay thậm chí biên dịch chạy thử nghiệm (Unit Test) trực tiếp trên máy tính Windows/Linux!

---

## 3. File 2: `firmware/components/wsn_proto/include/wsn_proto.h` (Toàn bộ Dòng 1–180)

Chúng ta sẽ đi qua lần lượt từng cụm dòng từ **Dòng 1 đến Dòng 180**, không bỏ qua bất kỳ dòng nào.

---

### 3.1. Chỉ thị chống đụng độ Header & Tương thích C/C++ (Dòng 1–10 & 178–180)

```c
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif
```

*(Và 3 dòng đóng tương ứng ở cuối file — **Dòng 178–180**):*

```c
#ifdef __cplusplus
}
#endif
```

#### Giải thích chi tiết cho người mới bắt đầu:

- **Dòng 1 (`#pragma once`):**
  - Trong một dự án lớn, file `A.h` có thể `#include "wsn_proto.h"`, file `B.h` cũng `#include "wsn_proto.h"`, rồi `main.c` lại `#include` cả `A.h` và `B.h`. Vì lệnh `#include` về bản chất là copy-paste toàn bộ nội dung file `.h` vào file `.c`, nếu `wsn_proto.h` bị chèn 2 lần vào cùng một file `.c`, trình biên dịch sẽ báo lỗi đỏ rực: `error: redefinition of typedef 'wsn_telemetry_pkt_t'` (khai báo trùng lặp!).
  - Chỉ thị `#pragma once` dặn trình biên dịch: *"Trong một lượt dịch một file `.c`, chỉ đọc file `.h` này **đúng một lần duy nhất**; lần sau gặp lại thì bỏ qua ngay!"*.
- **Dòng 3 (`#include <stdbool.h>`):**
  - Ngôn ngữ C nguyên thủy (C89) không có từ khóa `bool`, người xưa phải dùng số `int` (`0` là sai, `1` là đúng). Từ chuẩn C99, thư viện chuẩn `<stdbool.h>` cung cấp kiểu dữ liệu logic **`bool`** (kích thước **1 byte**) cùng hai hằng **`true`** (`1`) và **`false`** (`0`).
- **Dòng 4 (`#include <stddef.h>`):**
  - Cung cấp kiểu dữ liệu **`size_t`** (số nguyên không dấu chuyên dùng để đo kích thước bộ nhớ tính bằng byte, kết quả trả về của toán tử `sizeof(...)`) và hằng con trỏ rỗng **`NULL`**. Trên chip RISC-V 32-bit (ESP32-H2/C6), `size_t` rộng 32 bit (`4 bytes`, phạm vi `0 .. 4,294,967,295`).
- **Dòng 5 (`#include <stdint.h>`):**
  - Thư viện quan trọng số 1 trong lập trình nhúng! Cung cấp các kiểu số nguyên có **độ rộng bit cố định tuyệt đối** trên mọi loại vi điều khiển (`uint8_t`, `int8_t`, `uint16_t`, `int16_t`, `uint32_t`, `uint64_t`...).
- **Dòng 7–9 & Dòng 178–180 (`#ifdef __cplusplus extern "C" { #endif ... }`):**
  - Tại sao viết code C mà lại kiểm tra `__cplusplus`? Vì trong dự án nhúng, đôi khi một đồng nghiệp muốn dùng file header này trong một file C++ (`.cpp`).
  - Trình biên dịch C++ có tính năng *Nạp chồng hàm (Function Overloading)* nên nó tự động biến dạng tên hàm trong bảng ký hiệu mã máy (gọi là **Name Mangling**, ví dụ đổi `wsn_crc8` thành `_Z8wsn_crc8PKvj`), trong khi file `wsn_proto.c` dịch bằng C giữ nguyên tên `wsn_crc8` -> dẫn tới lỗi `undefined reference` lúc nối file!
  - Khối `#ifdef __cplusplus` kiểm tra: *"Nếu trình biên dịch hiện tại là C++, hãy bọc toàn bộ khai báo bên trong `extern "C" { ... }` để giữ nguyên quy ước tên hàm chuẩn C; còn nếu đang dịch bằng trình biên dịch C (như dự án này), tiền xử lý tự ẩn 2 dòng đó đi!"*.

---

### 3.2. Giới hạn 127 byte của khung IEEE 802.15.4 và các hằng định danh Zigbee (Dòng 11–28)

```c
/* =========================================================================
 * EE4552 - WSN Zigbee Application Protocol Definitions
 * =========================================================================
 * Endpoints & Custom Cluster (Manufacturer-specific range 0xFC00..0xFFFF)
 * Payload size <= 42 bytes -> fits inside a single 127-byte IEEE 802.15.4
 * frame (with MAC + Zigbee NWK + APS + AES-CCM* security + ZCL headers)
 * without APS fragmentation.
 */

#define WSN_ZB_ENDPOINT             10
#define WSN_ZB_MANUFACTURER_CODE    0x1234
#define WSN_ZB_CLUSTER_ID           0xFF10

#define WSN_PROTO_MAGIC             0x57U   /* 'W' */
#define WSN_PROTO_VERSION           0x01U

#define WSN_FW_VERSION_STR          "1.0.0"
```

#### Giải thích chi tiết từng dòng:

- **Dòng 11–18:** Khối chú thích C (`/* ... */`) ghi rõ triết lý thiết kế giao thức mà ta đã phân tích ở Mục 1: sử dụng Cluster tùy chỉnh của nhà sản xuất trong dải `0xFC00..0xFFFF` và giữ kích thước tải `<= 42 bytes` để vừa khít trong một khung 127-byte IEEE 802.15.4 không bị phân mảnh APS.
- **Bản chất bộ nhớ của `#define` (Dòng 20–27):**
  - Mọi dòng `#define TÊN GIÁ_TRỊ` là **Hằng tiền xử lý (Preprocessor Macro)** — KHÔNG phải là biến trong RAM! Trước khi trình biên dịch C chạy, bộ tiền xử lý quét qua code, chỗ nào có chữ `WSN_PROTO_MAGIC` nó thay thẳng bằng con số `0x57U`. Nhờ vậy bạn đặt tên dễ đọc mà **tốn 0 byte RAM**.
  - **Quy ước đặt tên:** Toàn bộ hằng `#define` viết hoa **`UPPER_SNAKE_CASE`** kèm tiền tố `WSN_` (*Wireless Sensor Network*) để nhìn vào code biết ngay đâu là hằng số không thể bị gán lại giá trị.
- **Dòng 20 (`#define WSN_ZB_ENDPOINT 10`):**
  - Trong mạng Zigbee, một thiết bị vật lý có một địa chỉ mạng 16-bit (giống địa chỉ IP của máy tính), và bên trong thiết bị có thể mở tới 240 **Endpoint** đánh số từ `1` đến `240` (giống như cổng **Port** `80`, `443` trong TCP/UDP; Endpoint `0` dành riêng cho quản trị hệ thống ZDO, `242` cho Green Power). Dự án chọn cổng ứng dụng số **`10`** cho cả Node và Gateway.
- **Dòng 21 (`#define WSN_ZB_MANUFACTURER_CODE 0x1234`):**
  - Mã nhà sản xuất 16-bit (`0x1234`) đính kèm vào tiêu đề ZCL khi gửi lệnh tùy chỉnh (*Manufacturer-specific ZCL command*), đảm bảo thiết bị thương mại hãng khác (như bóng đèn Philips Hue hay cảm biến Xiaomi nếu vô tình cùng mạng) sẽ nhận ra không phải mã hãng của họ và bỏ qua an toàn.
- **Dòng 22 (`#define WSN_ZB_CLUSTER_ID 0xFF10`):**
  - Trong thư viện chuẩn Zigbee Cluster Library (ZCL), mỗi nhóm chức năng gọi là một **Cluster** có mã 16-bit: từ `0x0000` đến `0x7FFF` là các Cluster chuẩn hóa toàn cầu (ví dụ `0x0402` là đo nhiệt độ đơn thuần, không mang được thông tin `parent_rssi`, `hops`, `boot_id`, `seq`...).
  - Chuẩn Zigbee dành riêng dải **`0xFC00` đến `0xFFFF`** cho các nhà phát triển tự định nghĩa giao thức riêng! Mã **`0xFF10`** nằm gọn trong dải hợp lệ này.
- **Dòng 24 (`#define WSN_PROTO_MAGIC 0x57U /* 'W' */`):**
  - **Magic Byte (Byte ma thuật / Chữ ký nhận dạng khung tin):** Số thập lục phân `0x57` đổi sang hệ thập phân là $5 \times 16 + 7 = 87$, chính là mã ASCII của chữ cái in hoa **`'W'`** (chữ cái đầu của **W**SN)!
  - **Hậu tố `U` (`0x57U`):** Báo cho trình biên dịch hằng số này thuộc kiểu **không dấu (`unsigned int`)**, tránh cảnh báo chuyển đổi dấu khi thực hiện các phép toán bit hoặc so sánh với `uint8_t`.
  - Mọi gói tin của dự án luôn mở đầu ở byte số `0` bằng chữ `'W'` (`0x57`). Nếu có gói tin lạ bay lạc vào Endpoint 10 mà byte đầu không phải `0x57`, bộ lọc loại bỏ ngay lập tức!
- **Dòng 25 (`#define WSN_PROTO_VERSION 0x01U`):**
  - Phiên bản giao thức hiện tại là bản số `1` (`0x01`), luôn đặt ở byte số `1` của mọi khung tin. Nếu sau này bạn nâng cấp dự án lên phiên bản `0x02` thêm trường dữ liệu độ ẩm, Gateway nhìn byte số `1` sẽ biết Node nào đang chạy bản cũ `0x01`, Node nào chạy bản mới `0x02` để không giải mã sai lệch byte!
- **Dòng 27 (`#define WSN_FW_VERSION_STR "1.0.0"`):**
  - Chuỗi hằng phiên bản phần mềm `"1.0.0"`. Khi được sử dụng trong code C, trình biên dịch lưu mảng 6 byte `{'1', '.', '0', '.', '0', '\0'}` vào phân vùng chỉ đọc `.rodata` trên Flash (không tốn RAM) để in ra màn hình khởi động và gửi báo cáo trạng thái Gateway lên Server.

---

### 3.3. Kiểu liệt kê `wsn_cmd_id_t` — Bảng mã lệnh hai chiều Node ↔ Gateway (Dòng 29–38)

```c
/* Custom ZCL Command IDs on cluster WSN_ZB_CLUSTER_ID */
typedef enum {
    WSN_CMD_TELEMETRY       = 0x01, /* Node -> Gateway: temperature + route + link metrics */
    WSN_CMD_TELEMETRY_ACK   = 0x02, /* Gateway -> Node: application-level ACK + epoch sync */
    WSN_CMD_SET_CONFIG      = 0x10, /* Gateway -> Node: remote reconfiguration */
    WSN_CMD_CONFIG_ACK      = 0x11, /* Node -> Gateway: command execution ACK */
    WSN_CMD_PING_REQ        = 0x20, /* Gateway -> Node: RTT probe request */
    WSN_CMD_PING_RSP        = 0x21, /* Node -> Gateway: RTT probe response */
    WSN_CMD_IDENTIFY        = 0x30, /* Gateway -> Node: blink LED on GPIO0 */
} wsn_cmd_id_t;
```

#### Giải thích chi tiết từ khóa, quy ước đặt tên và ý nghĩa từng mã lệnh:

- **`enum { ... }` (Enumeration - Kiểu liệt kê):** Gom một nhóm các hằng số nguyên có liên quan logic với nhau vào một tập hợp có tên rõ ràng (thay vì dùng các con số rời rạc khó hiểu).
- **`typedef ... wsn_cmd_id_t;` và quy ước hậu tố `_t`:**
  - Từ khóa `typedef` tạo một tên kiểu dữ liệu mới là `wsn_cmd_id_t` (giúp bạn viết gọn `wsn_cmd_id_t cmd;` thay vì phải gõ dài `enum wsn_cmd_id cmd;`).
  - Trong chuẩn C POSIX và ESP-IDF, **hậu tố `_t`** (viết tắt của *Type*) luôn được gắn ở cuối tên kiểu dữ liệu tự định nghĩa (như `uint8_t`, `size_t`, `wsn_cmd_id_t`), giúp lập trình viên nhìn thoáng qua biết ngay đó là **tên Kiểu dữ liệu** chứ không phải tên biến hay tên hàm!
- **Thiết kế đánh số nhóm Hex cực kỳ khoa học (truyền trong trường 1-byte `cmd_id` của ZCL Header):**
  - **Nhóm `0x0_` (Luồng dữ liệu đo đạc định kỳ - Telemetry):**
    - `WSN_CMD_TELEMETRY = 0x01` *(Chiều lên: Node → Gateway)*: Gửi gói dữ liệu 39 bytes chứa nhiệt độ, tuyến đường, chất lượng sóng.
    - `WSN_CMD_TELEMETRY_ACK = 0x02` *(Chiều xuống: Gateway → Node)*: Gói xác nhận 14 bytes báo Gateway đã nhận an toàn gói `seq` đó, kèm giờ hệ thống `server_epoch_s`.
  - **Nhóm `0x1_` (Luồng cấu hình từ xa - Remote Reconfiguration):**
    - `WSN_CMD_SET_CONFIG = 0x10` *(Chiều xuống: Gateway → Node)*: Gói lệnh 17 bytes đổi chu kỳ gửi, chu kỳ lấy mẫu hoặc ngưỡng nhiệt độ cảnh báo từ giao diện Web Dashboard.
    - `WSN_CMD_CONFIG_ACK = 0x11` *(Chiều lên: Node → Gateway)*: Gói báo cáo 9 bytes xác nhận Node đã áp dụng và lưu cấu hình mới vào Flash NVS thành công (hoặc báo mã lỗi nếu tham số vượt giới hạn).
  - **Nhóm `0x2_` (Luồng thăm dò độ trễ khứ hồi - RTT Ping):**
    - `WSN_CMD_PING_REQ = 0x20` *(Chiều xuống: Gateway → Node)*: Gói 13 bytes mang dấu thời gian micro-giây của Gateway bắn xuống Node.
    - `WSN_CMD_PING_RSP = 0x21` *(Chiều lên: Node → Gateway)*: Gói 19 bytes Node phản hồi tức thì ngược về Gateway để đo thời gian bay khứ hồi RTT (*Round-Trip Time*).
  - **Nhóm `0x3_` (Luồng định danh vật lý tại hiện trường):**
    - `WSN_CMD_IDENTIFY = 0x30` *(Chiều xuống: Gateway → Node)*: Gói 10 bytes ra lệnh cho một Node cụ thể nhấp nháy đèn LED trên mạch trong $N$ giây để kỹ thuật viên tìm nhanh xem bo mạch đó đang đặt ở đâu trên bàn thí nghiệm!

---

### 3.4. Phép dịch bit `(1U << n)`, Cờ trạng thái `WSN_FLAG_*`, Mặt nạ `WSN_CFG_MASK_*` và Giới hạn tham số (Dòng 40–60)

```c
/* Telemetry bit-flags (matches docs/api_contract.md Section 1) */
#define WSN_FLAG_TEMP_HIGH          (1U << 0) /* temp >= alert_high */
#define WSN_FLAG_TEMP_LOW           (1U << 1) /* temp <= alert_low */
#define WSN_FLAG_SENSOR_ERR         (1U << 2) /* MCP9808 I2C read error */
#define WSN_FLAG_HW_ALERT           (1U << 3) /* MCP9808 ALERT comparator / GPIO12 asserted */
#define WSN_FLAG_LATE               (1U << 4) /* Buffered packet sent after link recovery */
#define WSN_FLAG_IS_RELAY           (1U << 5) /* 1 = Zigbee Router (Relay), 0 = Sleepy End Device (Leaf) */

/* Config update bitmask for WSN_CMD_SET_CONFIG */
#define WSN_CFG_MASK_REPORT_PERIOD  (1U << 0)
#define WSN_CFG_MASK_SAMPLE_PERIOD  (1U << 1)
#define WSN_CFG_MASK_ALERT_HIGH     (1U << 2)
#define WSN_CFG_MASK_ALERT_LOW      (1U << 3)

/* Parameter limits */
#define WSN_REPORT_PERIOD_MIN_S     5U
#define WSN_REPORT_PERIOD_MAX_S     3600U
#define WSN_SAMPLE_PERIOD_MIN_S     2U
#define WSN_SAMPLE_PERIOD_MAX_S     600U
#define WSN_TEMP_INVALID_C100       ((int16_t)-32768)
```

#### Giải thích cực kỳ kỹ phép dịch bit `(1U << n)` và kỹ thuật Bitmask cho người mới:

Một biến kiểu `bool` trong C chiếm trọn **1 byte = 8 bits**, trong khi nó chỉ cần lưu `0` hoặc `1` (lãng phí 7 bits!). Nếu gói Telemetry có 6 trạng thái đúng/sai mà khai báo 6 biến `bool`, bạn mất **6 bytes** trên sóng radio.

Thay vào đó, lập trình viên nhúng dùng **1 byte duy nhất (`uint8_t flags`)** như một bảng gồm **8 công tắc độc lập** đánh số từ Bit 0 (bên phải nhất - LSB) đến Bit 7 (bên trái nhất - MSB).

Toán tử **`<<`** là **Phép dịch trái bit (Bitwise Left Shift)**: `1U << n` lấy số `1` (`0000_0001` ở hệ nhị phân) đẩy sang trái `n` ô và chèn số `0` vào chỗ trống bên phải:

| Tên hằng cờ (Dòng 41–46) | Biểu thức C | Biểu diễn Nhị phân (8-bit) | Giá trị Hex / Thập phân | Ý nghĩa khi bit đó bật bằng `1` |
| :--- | :---: | :---: | :---: | :--- |
| `WSN_FLAG_TEMP_HIGH` | `(1U << 0)` | `0000 0001` | `0x01` (`1`) | Cảnh báo quá nhiệt (`temp >= alert_high`) |
| `WSN_FLAG_TEMP_LOW` | `(1U << 1)` | `0000 0010` | `0x02` (`2`) | Cảnh báo dưới ngưỡng lạnh (`temp <= alert_low`) |
| `WSN_FLAG_SENSOR_ERR` | `(1U << 2)` | `0000 0100` | `0x04` (`4`) | Lỗi giao tiếp I2C không đọc được cảm biến MCP9808 |
| `WSN_FLAG_HW_ALERT` | `(1U << 3)` | `0000 1000` | `0x08` (`8`) | Chân ngắt phần cứng `ALERT` của MCP9808 (nối GPIO12) kích hoạt |
| `WSN_FLAG_LATE` | `(1U << 4)` | `0001 0000` | `0x10` (`16`) | Bản tin gửi muộn (được lưu vào bộ đệm khi mất mạng, nay có mạng gửi bù) |
| `WSN_FLAG_IS_RELAY` | `(1U << 5)` | `0010 0000` | `0x20` (`32`) | Vai trò thiết bị: `1` = Zigbee Router (Relay), `0` = Sleepy Leaf |
| *(Bit 6 & Bit 7)* | — | `xx00 0000` | — | *Dự phòng mở rộng tương lai (luôn bằng `0`)* |

**Cách thao tác các công tắc bit này trong code C (bạn sẽ gặp xuyên suốt dự án):**
- **Bật gộp nhiều cờ cùng lúc bằng phép OR bit `|`:**  
  Ví dụ một nút Relay (`0010 0000`) đang bị quá nhiệt (`0000 0001`):  
  `flags = WSN_FLAG_IS_RELAY | WSN_FLAG_TEMP_HIGH;` $\rightarrow$ `0010 0001` (`0x21` = 33). Cả 2 thông tin nằm gọn trong 1 byte!
- **Kiểm tra một cờ có bật không bằng phép AND bit `&`:**  
  `if (pkt.flags & WSN_FLAG_TEMP_HIGH)` $\rightarrow$ `0010 0001 & 0000 0001 = 0000 0001` (khác `0`, tức là `true`!).

#### Giải thích nhóm `WSN_CFG_MASK_*` (Dòng 48–52):

- 4 hằng `WSN_CFG_MASK_REPORT_PERIOD` (`1U << 0` = `0x01`), `WSN_CFG_MASK_SAMPLE_PERIOD` (`1U << 1` = `0x02`), `WSN_CFG_MASK_ALERT_HIGH` (`1U << 2` = `0x04`), `WSN_CFG_MASK_ALERT_LOW` (`1U << 3` = `0x08`) được đặt vào trường `field_mask` của gói lệnh cấu hình `wsn_cfg_pkt_t`.
- **Tại sao cần `field_mask`?** Giả sử người dùng trên Web Dashboard chỉ muốn đổi `report_period_s` sang `15` giây nhưng muốn **giữ nguyên** ngưỡng cảnh báo hiện tại của Node. Khi đó Server chỉ bật bit `WSN_CFG_MASK_REPORT_PERIOD` (`field_mask = 0x01`). Node nhận được gói lệnh thấy bit 1, 2, 3 bằng `0` nên sẽ bỏ qua 3 trường kia và chỉ cập nhật đúng chu kỳ báo cáo!

#### Giải thích các hằng giới hạn và giá trị lính canh `WSN_TEMP_INVALID_C100` (Dòng 54–60):

- **Dòng 55–58:** Giới hạn an toàn mà Node dùng để kiểm duyệt lệnh cấu hình từ xa trước khi chấp nhận:
  - Chu kỳ báo cáo Zigbee `WSN_REPORT_PERIOD_MIN_S` (`5U` giây) .. `WSN_REPORT_PERIOD_MAX_S` (`3600U` giây = 1 giờ). Không cho đặt dưới 5 giây để chống làm nghẽn mạng Zigbee và cạn sạch pin.
  - Chu kỳ đo MCP9808 `WSN_SAMPLE_PERIOD_MIN_S` (`2U` giây) .. `WSN_SAMPLE_PERIOD_MAX_S` (`600U` giây = 10 phút).
- **Dòng 59 (`#define WSN_TEMP_INVALID_C100 ((int16_t)-32768)`):**
  - **Giá trị lính canh (Sentinel Value):** Khi dây cảm biến I2C bị tuột, Node vẫn phải gửi gói Telemetry về báo lỗi `WSN_FLAG_SENSOR_ERR`, vậy điền con số nào vào ô nhiệt độ `temp_c100` để Gateway không hiểu nhầm là $0.00\ ^\circ\text{C}$ (nước đóng băng)?
  - Kiểu `int16_t` (16-bit có dấu bù 2) có dải giá trị chính xác từ **`-32768` đến `+32767`** (tương ứng $-327.68\ ^\circ\text{C}$ đến $+327.67\ ^\circ\text{C}$).
  - Trong vật lý, độ không tuyệt đối ($0\text{ Kelvin}$) là **$-273.15\ ^\circ\text{C}$** (`-27315`) — không một vật chất nào trong vũ trụ có nhiệt độ `-327.68 °C`! Do đó số cực tiểu `-32768` (`0x8000`) được chọn làm mã đặc biệt báo **"Nhiệt độ không hợp lệ / Mất cảm biến"** (Gateway thấy số này kèm cờ lỗi sẽ chuyển thành `temp_c: null` trong JSON!).
  - **Tại sao viết hai lớp ngoặc tròn `((int16_t)-32768)`?** Trong C, hằng `-32768` mặc định mang kiểu `int` (32-bit); ép kiểu `(int16_t)` đảm bảo nó khớp chính xác kiểu 16-bit của trường `temp_c100`, còn cặp ngoặc ngoài cùng là quy tắc an toàn bắt buộc của mọi macro C chứa toán tử một ngôi `-` để không bị sai thứ tự ưu tiên phép tính khi đặt cạnh toán tử khác.

---

### 3.5. Kiến thức cốt lõi bắt buộc: Kiểu số nguyên cố định `stdint.h`, Điểm cố định `_c100` và `__attribute__((packed))`

Trước khi đọc vào 7 cấu trúc gói tin ở dòng 61–152, sinh viên mới bắt đầu cần nắm chắc **3 nguyên lý vàng** của lập trình giao thức nhị phân:

#### Nguyên lý 1: Bảng tra cứu các kiểu dữ liệu `stdint.h` dùng trong các Struct

| Kiểu dữ liệu | Số Byte (Số Bit) | Có dấu? | Dải giá trị chính xác | Dùng cho trường nào trong `wsn_proto.h`? |
| :--- | :---: | :---: | :--- | :--- |
| **`uint8_t`** | **1 byte** (8-bit) | Không dấu (`u`) | `0` .. `255` (`0x00..0xFF`) | `magic`, `version`, `node_id`, `flags`, `ieee[8]`, `retry`, `hops`, `parent_lqi`, `status`, `crc8` |
| **`int8_t`** | **1 byte** (8-bit) | **Có dấu** | `-128` .. `+127` | **`parent_rssi`** — vì cường độ sóng thu RSSI tính bằng **dBm luôn là số âm** (ví dụ `-45 dBm` sóng rất mạnh, `-88 dBm` sóng yếu)! Nếu dùng nhầm `uint8_t`, số `-60` sẽ biến thành `+196` sai hoàn toàn! |
| **`uint16_t`** | **2 bytes** (16-bit) | Không dấu (`u`) | `0` .. `65,535` | `boot_id`, `report_period_s`, `sample_period_s`, `parent_short` (địa chỉ mạng Zigbee 16-bit `0x0000..0xFFFF`), `token`, `seconds` |
| **`int16_t`** | **2 bytes** (16-bit) | **Có dấu** | `-32,768` .. `+32,767` | **`temp_c100`, `alert_high_c100`, `alert_low_c100`** — nhiệt độ có thể âm (kho lạnh `-20.50 °C` = `-2050`) hoặc dương (`+25.44 °C` = `2544`)! |
| **`uint32_t`** | **4 bytes** (32-bit) | Không dấu (`u`) | `0` .. `4,294,967,295` | `seq`, `uptime_ms` (đếm tới ~49.7 ngày liên tục), `server_epoch_s` (đếm tới năm 2106), `cmd_id`, `gw_tx_us_low` |

#### Nguyên lý 2: Tại sao dùng số nguyên `_c100` (`0.01 °C`) thay vì số thực `float`?

Giả sử cảm biến MCP9808 đo được $25.44\ ^\circ\text{C}$. Tại sao không khai báo `float temp;` trong gói tin mà lại khai báo `int16_t temp_c100 = 2544;`?
1. **Tiết kiệm 50% băng thông:** Một biến `float` chiếm **4 bytes**, trong khi `int16_t` chỉ chiếm **2 bytes** (mà vẫn biểu diễn dư sức từ $-327.68\ ^\circ\text{C}$ đến $+327.67\ ^\circ\text{C}$ với độ phân giải $0.01\ ^\circ\text{C}$, vượt xa độ phân giải $0.0625\ ^\circ\text{C}$ của cảm biến MCP9808!).
2. **Tránh sai số nhị phân IEEE-754 & lỗi `NaN`/`Inf`:** Trong chuẩn số thực dấu phẩy động `float`, số `25.44` không thể biểu diễn tròn trịa ở hệ nhị phân mà lưu xấp xỉ thành `25.440000534057617...`. Hơn nữa nếu 1 bit trên sóng bị lỗi biến dãy byte thành trạng thái `NaN` (*Not-a-Number*) hoặc `Infinity`, trình tạo JSON trên Gateway hoặc Database sẽ bị lỗi cú pháp ngay! Số nguyên điểm cố định (*Fixed-Point*) nhân 100 (`_c100`) vừa chính xác tuyệt đối, vừa không cần bộ đồng xử lý dấu phẩy động FPU (chip ESP32-H2/C6 không có FPU phần cứng, tính `float` bằng phần mềm rất tốn chu kỳ lệnh!).

#### Nguyên lý 3: Tại sao BẮT BUỘC phải có `__attribute__((packed))`?

Hãy xem điều gì xảy ra nếu bạn viết một `struct` bình thường **KHÔNG có `__attribute__((packed))`** (ví dụ với 3 dòng đầu của `wsn_cfg_pkt_t`):

```c
// NẾU KHÔNG CÓ __attribute__((packed)):
struct BadPacket {
    uint8_t  magic;     // Offset 0 (1 byte)
    uint8_t  version;   // Offset 1 (1 byte)
    // ---> TRÌNH BIÊN DỊCH GCC ÂM THẦM CHÈN 2 BYTE RÁC (PADDING) Ở OFFSET 2, 3! <---
    uint32_t cmd_id;    // Offset 4..7 (4 bytes - vì CPU 32-bit thích địa chỉ chia hết cho 4!)
}; // sizeof(struct BadPacket) = 8 bytes thay vì 6 bytes!
```

CPU RISC-V 32-bit đọc một số 4-byte (`uint32_t`) nhanh nhất khi địa chỉ bộ nhớ của nó chia hết cho 4 (`0, 4, 8, 12...`). Vì thế mặc định trình biên dịch GCC tự động **nhét thêm các byte đệm vô nghĩa (Padding Bytes)** vào giữa các trường của `struct`! Tai họa sẽ ập đến khi truyền qua sóng radio:
- Kích thước gói tin bị phình to vô ích, chứa cả rác trong RAM chưa khởi tạo.
- Nếu bên nhận (hoặc script Python giải mã, hoặc phiên bản trình biên dịch khác) có quy tắc căn lề khác, toàn bộ các trường phía sau bị đọc lệch vị trí byte hoàn toàn!

Thuộc tính **`__attribute__((packed))`** của GCC ra lệnh cứng cho trình biên dịch: **"Cấm chèn bất kỳ byte đệm padding nào! Ép sát tất cả các trường khít chặt vào nhau từng byte một!"**. Nhờ đó, kích thước struct trong RAM bằng đúng tổng số byte toán học của từng trường cộng lại!

---

### 3.6. Giải phẫu từng byte của 7 cấu trúc gói tin (Dòng 61–152)

> **Quy luật vàng chung cho cả 7 Struct:**  
> Hãy để ý rằng **TẤT CẢ 7 struct dưới đây** đều tuân thủ nghiêm ngặt cùng một khuôn mẫu khung (Envelope):
> - Byte `0`: `uint8_t magic;` (`0x57` = `'W'`)
> - Byte `1`: `uint8_t version;` (`0x01`)
> - Các byte ở giữa: Dữ liệu nghiệp vụ riêng của từng loại bản tin (sắp xếp theo thứ tự Little-Endian tự nhiên của CPU RISC-V).
> - Byte cuối cùng (`sizeof(pkt) - 1`): `uint8_t crc8;` (Mã kiểm tra lỗi tính trên toàn bộ các byte đứng trước nó).

---

#### Struct 1: `wsn_telemetry_pkt_t` — Khung dữ liệu đo đạc & định tuyến 39 bytes (Dòng 61–82)

```c
/* 39-byte packed telemetry frame: Node -> Gateway */
typedef struct __attribute__((packed)) {
    uint8_t  magic;             /* WSN_PROTO_MAGIC */
    uint8_t  version;           /* WSN_PROTO_VERSION */
    uint8_t  node_id;           /* Logical Node ID (1..5) */
    uint8_t  flags;             /* WSN_FLAG_* bitmask */
    uint8_t  ieee[8];           /* 64-bit IEEE EUI-64 (little-endian as in Zigbee stack) */
    uint16_t boot_id;           /* Monotonic NVS boot counter */
    uint32_t seq;               /* Monotonic packet sequence number within boot_id */
    uint32_t uptime_ms;         /* Node uptime at sampling instant (ms) */
    int16_t  temp_c100;         /* Temperature in 0.01 degC (e.g. 2544 = 25.44 C) */
    uint8_t  retry;             /* Application retransmission count (0..max_retry) */
    uint8_t  hops;              /* Estimated hop count to Coordinator (1, 2, 3...) */
    uint16_t report_period_s;   /* Active reporting period (s) */
    uint16_t sample_period_s;   /* Active sensor sampling period (s) */
    int16_t  alert_high_c100;   /* Active high threshold (0.01 C) */
    int16_t  alert_low_c100;    /* Active low threshold (0.01 C) */
    uint16_t parent_short;      /* NWK short address of parent / next-hop router */
    int8_t   parent_rssi;       /* Link RSSI (dBm) toward parent/next-hop */
    uint8_t  parent_lqi;        /* Link LQI (0..255) toward parent/next-hop */
    uint8_t  crc8;              /* CRC-8/MAXIM over preceding bytes */
} wsn_telemetry_pkt_t;
```

##### Bảng kiểm toán từng byte của `wsn_telemetry_pkt_t` (Tổng = 39 bytes):

| Dòng | Trường dữ liệu | Kiểu | Vị trí Byte (Offset) | Số Byte | Giải thích ý nghĩa kỹ thuật chi tiết |
| :---: | :--- | :---: | :---: | :---: | :--- |
| 63 | `magic` | `uint8_t` | `0` | **1** | Hằng nhận diện giao thức `0x57` (`'W'`). |
| 64 | `version` | `uint8_t` | `1` | **1** | Phiên bản giao thức `0x01`. |
| 65 | `node_id` | `uint8_t` | `2` | **1** | Số hiệu logic của Node (`1, 2` = Relay; `3, 4, 5` = Leaf). |
| 66 | `flags` | `uint8_t` | `3` | **1** | Tổ hợp 6 cờ trạng thái `WSN_FLAG_*` (quá nhiệt, lạnh, lỗi I2C, ngắt phần cứng, gửi muộn, vai trò Relay/Leaf). |
| 67 | `ieee[8]` | `uint8_t[8]` | `4 .. 11` | **8** | Địa chỉ phần cứng 64-bit IEEE EUI-64 duy nhất toàn cầu cháy cứng trong eFuse của chip ESP32-H2 (lưu thứ tự Little-Endian). |
| 68 | `boot_id` | `uint16_t` | `12 .. 13` | **2** | Số lần khởi động lưu trong NVS Flash (`1, 2, 3...`). Giúp Server phát hiện khi nào Node bị sập nguồn reset (vì khi reset, `seq` quay lại từ `1`, nhưng `boot_id` tăng lên nên cặp `(boot_id, seq)` không bao giờ bị trùng với gói cũ!). |
| 69 | `seq` | `uint32_t` | `14 .. 17` | **4** | Số thứ tự bản tin tăng đơn điệu (`1, 2, 3...`) trong lần chạy hiện tại. Dùng để tính **Tỷ lệ chuyển gói thành công PDR (*Packet Delivery Ratio*)** và lọc gói trùng lặp (*Deduplication*) khi ACK bị rơi khiến Node phát lại! |
| 70 | `uptime_ms` | `uint32_t` | `18 .. 21` | **4** | Thời gian tính bằng mili-giây kể từ lúc Node bật nguồn tới đúng thời điểm đọc mẫu nhiệt độ đó (quan trọng cho gói gửi bù `WSN_FLAG_LATE` để biết mẫu đó đo cách đây bao lâu!). |
| 71 | `temp_c100` | `int16_t` | `22 .. 23` | **2** | Nhiệt độ đo từ MCP9808 đơn vị $0.01\ ^\circ\text{C}$ (ví dụ `2544` = $25.44\ ^\circ\text{C}$; `-32768` nếu lỗi cảm biến). |
| 72 | `retry` | `uint8_t` | `24` | **1** | Số lần đã phải phát lại ở tầng Ứng dụng cho gói này (`0` = ăn ngay lần đầu, `1..3` = đã phải BEB retry). |
| 73 | `hops` | `uint8_t` | `25` | **1** | Số chặng sóng ước tính từ Node về tới Coordinator (`1` = kết nối trực tiếp Gateway, `2` = nhảy qua 1 Relay...). |
| 74 | `report_period_s` | `uint16_t` | `26 .. 27` | **2** | Chu kỳ gửi tin đang áp dụng thực tế trên Node (giây) — giúp Web Dashboard hiển thị đúng cấu hình hiện hành của Node. |
| 75 | `sample_period_s` | `uint16_t` | `28 .. 29` | **2** | Chu kỳ đọc cảm biến đang áp dụng thực tế trên Node (giây). |
| 76 | `alert_high_c100` | `int16_t` | `30 .. 31` | **2** | Ngưỡng cảnh báo nóng đang áp dụng trên Node ($0.01\ ^\circ\text{C}$). |
| 77 | `alert_low_c100` | `int16_t` | `32 .. 33` | **2** | Ngưỡng cảnh báo lạnh đang áp dụng trên Node ($0.01\ ^\circ\text{C}$). |
| 78 | `parent_short` | `uint16_t` | `34 .. 35` | **2** | Địa chỉ ngắn 16-bit Zigbee NWK của nút cha / chặng kế tiếp (`0x0000` nếu nối thẳng Coordinator, hoặc địa chỉ ngắn của Relay 1/Relay 2 — giúp Dashboard vẽ **Sơ đồ cây định tuyến Topology** trực tiếp!). |
| 79 | `parent_rssi` | `int8_t` | `36` | **1** | Cường độ sóng RSSI có dấu (dBm, ví dụ `-58`) của liên kết tới nút cha. |
| 80 | `parent_lqi` | `uint8_t` | `37` | **1** | Chỉ số chất lượng liên kết LQI không dấu (`0..255`) tới nút cha. |
| 81 | `crc8` | `uint8_t` | `38` | **1** | Mã kiểm tra lỗi CRC-8 tính trên 38 bytes đầu (`Offset 0..37`). |
| **Cộng** | **19 trường** | | **`0 .. 38`** | **39 Bytes** | $1+1+1+1+8+2+4+4+2+1+1+2+2+2+2+2+1+1+1 = \mathbf{39\text{ bytes}}$ |

Sơ đồ trực quan bố cục 39 bytes liên tiếp trong bộ nhớ RAM và trên sóng vô tuyến:

```mermaid
flowchart TD
    subgraph Pkt39["Bản đồ 39 Bytes của khung wsn_telemetry_pkt_t (Offset 0 .. 38)"]
        direction LR
        R1["[0] magic (1B)<br/>[1] version (1B)<br/>[2] node_id (1B)<br/>[3] flags (1B)<br/>--- 4 Bytes ---"]
        R2["[4..11] ieee[8] (8B)<br/>[12..13] boot_id (2B)<br/>[14..17] seq (4B)<br/>[18..21] uptime_ms (4B)<br/>--- 18 Bytes ---"]
        R3["[22..23] temp_c100 (2B)<br/>[24] retry (1B) | [25] hops (1B)<br/>[26..27] report_period_s (2B)<br/>[28..29] sample_period_s (2B)<br/>[30..31] alert_high_c100 (2B)<br/>[32..33] alert_low_c100 (2B)<br/>--- 12 Bytes ---"]
        R4["[34..35] parent_short (2B)<br/>[36] parent_rssi (1B, int8)<br/>[37] parent_lqi (1B, uint8)<br/>[38] crc8 (1B)<br/>--- 5 Bytes ---"]
        R1 --> R2 --> R3 --> R4
    end
```

---

#### Struct 2: `wsn_telemetry_ack_pkt_t` — Gói báo nhận ứng dụng & Đồng bộ giờ 14 bytes (Dòng 84–93)

```c
/* 14-byte application ACK: Gateway -> Node */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint8_t  node_id;
    uint16_t boot_id;
    uint32_t seq;
    uint32_t server_epoch_s;    /* Optional wall-clock sync (0 if unsynced) */
    uint8_t  crc8;
} wsn_telemetry_ack_pkt_t;
```

- **Tại sao tầng MAC 802.15.4 đã có MAC ACK mà ta vẫn cần gói `wsn_telemetry_ack_pkt_t` ở tầng Ứng dụng?**
  - Vì MAC ACK chỉ xác nhận **1 chặng đơn lẻ** (ví dụ Leaf 3 gửi tới Relay 1, Relay 1 trả MAC ACK cho Leaf 3 ngay; nhưng ngay sau đó chặng từ Relay 1 về Gateway bị nhiễu Wi-Fi làm rớt gói -> nếu chỉ tin vào MAC ACK, Leaf 3 tưởng Gateway đã nhận được rồi và xóa mất dữ liệu!).
  - Gói `wsn_telemetry_ack_pkt_t` đi từ chính **Gateway xuyên ngược qua Relay về tận tay Leaf 3** (xác nhận đầu-cuối *End-to-End Application ACK*), đối chiếu khớp cả 3 khóa `(node_id, boot_id, seq)` thì Node mới yên tâm dừng bộ đếm phát lại BEB!
- **`server_epoch_s` (`uint32_t`, 4 bytes):** Tiện công gửi gói ACK chiều về, Gateway đính kèm luôn đồng hồ thời gian thực Unix Timestamp (số giây tính từ `00:00:00 UTC 01/01/1970`, bằng `0` nếu Gateway chưa đồng bộ giờ được) để Node biết giờ thực tế mà không tốn thêm gói tin riêng!
- **Cộng kích thước:** `magic`(1) + `version`(1) + `node_id`(1) + `boot_id`(2) + `seq`(4) + `server_epoch_s`(4) + `crc8`(1) = **$1 + 1 + 1 + 2 + 4 + 4 + 1 = \mathbf{14\text{ bytes}}$**.

---

#### Struct 3: `wsn_cfg_pkt_t` — Gói lệnh cấu hình từ xa 17 bytes (Dòng 95–107)

```c
/* 17-byte remote configuration command: Gateway -> Node */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint32_t cmd_id;            /* Server database command ID */
    uint8_t  node_id;           /* Target logical node ID (0 = accept any) */
    uint8_t  field_mask;        /* WSN_CFG_MASK_* */
    uint16_t report_period_s;
    uint16_t sample_period_s;
    int16_t  alert_high_c100;
    int16_t  alert_low_c100;
    uint8_t  crc8;
} wsn_cfg_pkt_t;
```

- **`cmd_id` (`uint32_t`, 4 bytes):** Khóa chính `id` của dòng lệnh lưu trong cơ sở dữ liệu SQLite trên FastAPI Server! Khi Node thực thi xong lệnh, nó gắn lại chính số `cmd_id` này vào gói trả lời `wsn_cmd_ack_pkt_t` để Server đánh dấu đúng lệnh đó đã chuyển trạng thái từ `PENDING` sang `ACKED` trên Web Dashboard!
- **`node_id` (`uint8_t`, 1 byte):** ID của Node đích cần cấu hình (`1..5`; nếu bằng `0` nghĩa là lệnh quảng bá áp dụng cho mọi Node nhận được).
- **`field_mask` (`uint8_t`, 1 byte):** Mặt nạ bit `WSN_CFG_MASK_*` chỉ định trường nào trong 4 trường tiếp theo được phép ghi đè.
- **4 trường thông số cấu hình:** `report_period_s` (2B), `sample_period_s` (2B), `alert_high_c100` (2B), `alert_low_c100` (2B).
- **Cộng kích thước:** `magic`(1) + `version`(1) + `cmd_id`(4) + `node_id`(1) + `field_mask`(1) + `report_period_s`(2) + `sample_period_s`(2) + `alert_high_c100`(2) + `alert_low_c100`(2) + `crc8`(1) = **$1 + 1 + 4 + 1 + 1 + 2 + 2 + 2 + 2 + 1 = \mathbf{17\text{ bytes}}$**.

---

#### Struct 4: `wsn_cmd_ack_pkt_t` — Gói báo cáo kết quả thực thi lệnh 9 bytes (Dòng 109–117)

```c
/* 9-byte command execution ACK: Node -> Gateway */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint32_t cmd_id;
    uint8_t  node_id;
    uint8_t  status;            /* 0 = OK, non-zero = error code */
    uint8_t  crc8;
} wsn_cmd_ack_pkt_t;
```

- Được Node gửi ngược về Gateway sau khi nhận `WSN_CMD_SET_CONFIG` hoặc `WSN_CMD_IDENTIFY`.
- **`status` (`uint8_t`, 1 byte):** Mã kết quả thực thi theo quy ước chuẩn C/POSIX: `0` nghĩa là thành công hoàn hảo (`OK`), khác `0` là mã lỗi (ví dụ người dùng cố tình gửi ngưỡng `alert_low >= alert_high` hoặc chu kỳ nằm ngoài giới hạn cho phép).
- **Cộng kích thước:** `magic`(1) + `version`(1) + `cmd_id`(4) + `node_id`(1) + `status`(1) + `crc8`(1) = **$1 + 1 + 4 + 1 + 1 + 1 = \mathbf{9\text{ bytes}}$**.

---

#### Struct 5: `wsn_ping_pkt_t` — Gói thăm dò độ trễ RTT chiều đi 13 bytes (Dòng 119–127)

```c
/* 13-byte RTT ping request: Gateway -> Node */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint32_t cmd_id;            /* Server command ID (0 if periodic/local) */
    uint16_t token;             /* Unique probe token */
    uint32_t gw_tx_us_low;      /* Lower 32 bits of esp_timer_get_time() at Gateway TX */
    uint8_t  crc8;
} wsn_ping_pkt_t;
```

- **`cmd_id` (`uint32_t`, 4 bytes):** ID lệnh Ping từ Server gửi xuống (hoặc `0` nếu Gateway tự chủ động bắn Ping cục bộ).
- **`token` (`uint16_t`, 2 bytes):** Mã thẻ phiên thăm dò tăng dần (`1, 2, 3...`) để phân biệt các gói Ping liên tiếp nhau.
- **`gw_tx_us_low` (`uint32_t`, 4 bytes):**
  - Hàm `esp_timer_get_time()` trên Gateway ESP32-C6 trả về số `int64_t` (8 bytes) đếm số **micro-giây ($\mu\text{s}$)** từ lúc bật máy.
  - Tại sao chỉ trích lấy **32 bit thấp (`uint32_t`, 4 bytes)** bỏ vào gói tin? Vì $2^{32}\ \mu\text{s} = 4,294,967,296\ \mu\text{s} \approx 4295\text{ giây} \approx \mathbf{71.58\text{ phút}}$ mới quay vòng một lần, trong khi một cú Ping khứ hồi Zigbee chỉ mất khoảng $15..300\text{ ms}$! Khi gói phản hồi quay về, Gateway chỉ cần lấy `(uint32_t)now_us - rsp.gw_tx_us_low` (phép trừ không dấu modulo $2^{32}$ của C tự động đúng kể cả khi bộ đếm vừa bước qua ranh giới 71.58 phút!) — tiết kiệm được 4 bytes trên cả chiều đi lẫn chiều về!
- **Cộng kích thước:** `magic`(1) + `version`(1) + `cmd_id`(4) + `token`(2) + `gw_tx_us_low`(4) + `crc8`(1) = **$1 + 1 + 4 + 2 + 4 + 1 = \mathbf{13\text{ bytes}}$**.

---

#### Struct 6: `wsn_ping_rsp_pkt_t` — Gói phản hồi RTT chiều về 19 bytes (Dòng 129–142)

```c
/* 19-byte RTT ping response: Node -> Gateway */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint32_t cmd_id;
    uint16_t token;
    uint32_t gw_tx_us_low;
    uint8_t  node_id;
    uint8_t  hops;
    uint16_t parent_short;
    int8_t   parent_rssi;
    uint8_t  parent_lqi;
    uint8_t  crc8;
} wsn_ping_rsp_pkt_t;
```

- **Thiết kế không trạng thái (Stateless Echo Design):** Node sao chép nguyên xi bộ ba `(cmd_id, token, gw_tx_us_low)` từ gói `wsn_ping_pkt_t` bỏ vào gói trả lời, kèm theo 5 thông số định tuyến tức thời của Node (`node_id`, `hops`, `parent_short`, `parent_rssi`, `parent_lqi`). Nhờ vậy Gateway không cần phải lập bảng RAM ngồi nhớ xem lúc nãy mình phát `token` nào vào giây thứ mấy — gói phản hồi bay về đã mang sẵn dấu thời gian gốc để tính ngay `rtt_ms = (now_us_low - gw_tx_us_low) / 1000.0`!
- **Cộng kích thước:** `magic`(1) + `version`(1) + `cmd_id`(4) + `token`(2) + `gw_tx_us_low`(4) + `node_id`(1) + `hops`(1) + `parent_short`(2) + `parent_rssi`(1) + `parent_lqi`(1) + `crc8`(1) = **$1 + 1 + 4 + 2 + 4 + 1 + 1 + 2 + 1 + 1 + 1 = \mathbf{19\text{ bytes}}$**.

---

#### Struct 7: `wsn_identify_pkt_t` — Gói lệnh nháy đèn LED định danh 10 bytes (Dòng 144–152)

```c
/* 10-byte LED identify command: Gateway -> Node */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint32_t cmd_id;
    uint8_t  node_id;
    uint16_t seconds;
    uint8_t  crc8;
} wsn_identify_pkt_t;
```

- **`cmd_id` (4 bytes):** Mã lệnh từ Server để Node gửi `wsn_cmd_ack_pkt_t` báo đã nhận lệnh nháy đèn.
- **`node_id` (1 byte):** ID của Node cần nháy đèn (`1..5`, hoặc `0` cho mọi Node).
- **`seconds` (`uint16_t`, 2 bytes):** Thời lượng nhấp nháy đèn LED trên mạch (tính bằng giây, ví dụ `10` giây).
- **Cộng kích thước:** `magic`(1) + `version`(1) + `cmd_id`(4) + `node_id`(1) + `seconds`(2) + `crc8`(1) = **$1 + 1 + 4 + 1 + 2 + 1 = \mathbf{10\text{ bytes}}$**.

---

### 3.7. Nguyên mẫu 4 hàm giao thức (Dòng 154–180)

```c
/**
 * @brief Compute CRC-8 (polynomial 0x31, init 0x00) over buffer.
 */
uint8_t wsn_crc8(const void *data, size_t len);

/**
 * @brief Stamp magic, version, and trailing crc8 byte on a packed frame.
 * @param pkt       Pointer to packed struct starting with {magic, version, ...} and ending with {crc8}.
 * @param total_len sizeof(*pkt).
 */
void wsn_pkt_finalize(void *pkt, size_t total_len);

/**
 * @brief Verify magic, version, exact size, and trailing crc8 byte.
 */
bool wsn_pkt_validate(const void *pkt, size_t actual_len, size_t expected_len);

/**
 * @brief Format little-endian 8-byte Zigbee IEEE EUI-64 into "aa:bb:cc:dd:ee:ff:00:11".
 * @param ieee_le   8-byte array as returned by esp_zb_get_long_address().
 * @param out_str   Output buffer of at least 24 bytes.
 */
void wsn_ieee_to_str(const uint8_t ieee_le[8], char out_str[24]);

#ifdef __cplusplus
}
#endif
```

- **Tại sao trong file `.h` chỉ có dòng khai báo kết thúc bằng dấu chấm phẩy `;` (gọi là *Function Prototype* - Nguyên mẫu hàm) mà không có phần thân `{ ... }`?**
  - Trong C, nếu viết phần thân hàm thẳng trong `.h` mà 10 file `.c` cùng `#include "wsn_proto.h"`, trình liên kết (Linker) sẽ thấy 10 bản sao hàm giống hệt nhau và báo lỗi `multiple definition`!
  - File `.h` đóng vai trò là **"bản hợp đồng giao diện"**: cho các file `.c` khác biết tên hàm, kiểu dữ liệu đầu vào và kiểu trả về để gọi cho đúng; còn mã lệnh thực thi thật sự nằm duy nhất một nơi trong `wsn_proto.c`.
- Các chú thích dạng `/** @brief ... @param ... */` là chuẩn tài liệu **Doxygen**: khi bạn rê chuột lên tên hàm trong VS Code, trình soạn thảo tự động hiện hộp thoại giải thích ý nghĩa từng tham số!

---

## 4. File 3: `firmware/components/wsn_proto/wsn_proto.c` (Toàn bộ Dòng 1–53)

Bây giờ chúng ta mở phần "động cơ" thực thi toàn bộ 4 hàm trên. Ta sẽ đọc không sót một dòng nào từ dòng 1 đến dòng 53, giải thích cặn kẽ từng con trỏ và từng phép toán bit!

---

### 4.1. Khai báo thư viện `#include` (Dòng 1–3)

```c
#include "wsn_proto.h"
#include <stdio.h>

```

- **Dòng 1 (`#include "wsn_proto.h"`):** Dùng **dấu ngoặc kép `"..."`** báo trình biên dịch tìm file header trong thư mục của dự án trước (`include/wsn_proto.h`). Việc file `.c` tự `#include` chính file `.h` của nó giúp trình biên dịch kiểm tra chéo chữ ký 4 hàm xem có khớp 100% với bản hợp đồng trong `.h` hay không.
- **Dòng 2 (`#include <stdio.h>`):** Dùng **dấu ngoặc nhọn `<...>`** báo trình biên dịch tìm trong thư mục thư viện C chuẩn của hệ thống (*Standard Input/Output*) để sử dụng hàm định dạng chuỗi an toàn `snprintf()` ở dòng 50.
- **Dòng 3:** *(Dòng trống).*

---

### 4.2. Hàm `wsn_crc8` — Con trỏ `const void *` và Chạy tay từng bit đa thức CRC-8 `0x31` (Dòng 4–19)

```c
uint8_t wsn_crc8(const void *data, size_t len)
{
    const uint8_t *p = (const uint8_t *)data;
    uint8_t crc = 0x00U;
    for (size_t i = 0; i < len; i++) {
        crc ^= p[i];
        for (uint8_t b = 0; b < 8; b++) {
            if (crc & 0x80U) {
                crc = (uint8_t)((crc << 1) ^ 0x31U);
            } else {
                crc <<= 1;
            }
        }
    }
    return crc;
}
```

#### Bước 1: Giải thích chữ ký hàm và Con trỏ tổng quát `const void *data`

- **Kiểu trả về `uint8_t`:** Trả về 1 byte (`0x00..0xFF`) là mã băm kiểm tra lỗi CRC-8.
- **Tham số 1 — `const void *data` (Con trỏ tổng quát chỉ đọc):**
  - **Con trỏ (`*`) là gì?** Trong RAM, mỗi byte đều có một số nhà gọi là **địa chỉ bộ nhớ** (ví dụ `0x40810020`). Thay vì sao chép cả gói tin 39 bytes truyền vào hàm (tốn thời gian copy và tốn Stack), ta chỉ truyền **con số địa chỉ 4-byte** trỏ tới byte đầu tiên của gói tin!
  - **Tại sao kiểu là `void *` mà không phải `wsn_telemetry_pkt_t *`?** Nếu bạn khai báo `wsn_telemetry_pkt_t *data`, hàm này chỉ tính CRC được cho gói Telemetry, còn 6 loại gói kia (`wsn_cfg_pkt_t`, `wsn_ping_pkt_t`...) truyền vào sẽ bị cảnh báo sai kiểu! Trong C, **`void *` là "con trỏ vạn năng" (Generic Pointer)**: bạn truyền địa chỉ của bất kỳ biến hay struct nào (`&tele_pkt`, `&ack_pkt`, mảng `buf`) vào nó đều nhận hợp lệ mà không cần ép kiểu ở chỗ gọi!
  - **Từ khóa `const` đứng trước `void *`:** Là lời cam kết danh dự được trình biên dịch giám sát: *"Hàm `wsn_crc8` chỉ **ĐỌC** các byte tại vùng nhớ `data` để tính toán, tuyệt đối **KHÔNG GHI SỬA** làm hỏng gói tin gốc của bạn!"*.
- **Tham số 2 — `size_t len`:** Truyền theo giá trị (*Pass-by-value*, nằm trên Stack) cho biết cần đọc bao nhiêu byte liên tiếp tính từ địa chỉ `data`.

#### Bước 2: Tại sao Dòng 6 phải ép kiểu `const uint8_t *p = (const uint8_t *)data;`?

- Trong ngôn ngữ C, kiểu `void` là "không có kiểu" nên **không có kích thước**! Nếu bạn viết `data[i]`, trình biên dịch sẽ báo lỗi ngay vì không biết mỗi bước `+ i` phải nhảy đi `1 byte`, `2 bytes` hay `4 bytes`!
- Do đó, Dòng 6 tạo biến con trỏ cục bộ `p` trên Stack có kiểu **`const uint8_t *`** (con trỏ trỏ tới từng phần tử rộng **đúng 1 byte** chỉ đọc) và ép kiểu `(const uint8_t *)data` gán sang.
- Từ lúc này, biểu thức **`p[i]`** (bản chất toán học con trỏ là `*(p + i)`) sẽ nhảy chính xác từng 1 byte một: `p[0]` là byte thứ nhất, `p[1]` là byte thứ hai, ..., `p[len - 1]` là byte cuối cùng!

#### Bước 3: Giải thích thuật toán toán học CRC-8 (Đa thức `0x31`, Khởi tạo `0x00`)

**CRC (*Cyclic Redundancy Check*)** vượt trội hơn phép cộng kiểm tra đơn giản (Checksum) ở chỗ: nếu trên sóng radio có 2 bit bị nhiễu đảo ngược chiều nhau (1 bit tăng +1, 1 bit giảm -1), phép cộng thường sẽ bị đánh lừa vì tổng không đổi; còn CRC thực hiện **phép chia đa thức trên trường hữu hạn nhị phân $GF(2)$** với đa thức sinh chuẩn cảm biến (Sensirion / Dallas-Maxim polynomial):

$$G(x) = x^8 + x^5 + x^4 + x^0 = 1 \cdot x^8 + 0\cdot x^7 + 0\cdot x^6 + 1\cdot x^5 + 1\cdot x^4 + 0\cdot x^3 + 0\cdot x^2 + 0\cdot x^1 + 1\cdot x^0$$

Bỏ đi số hạng bậc 8 cao nhất ($x^8$ bị đẩy tràn ra ngoài khi dịch trái), 8 hệ số còn lại của $x^7 \dots x^0$ viết thành dãy nhị phân chính là **`0011 0001` = `0x31`**!

Hãy xem từng dòng lệnh và từng phép toán bit bên trong vòng lặp:
- **Dòng 7 (`uint8_t crc = 0x00U;`):** Biến thanh ghi dịch 8-bit nằm trên Stack (hoặc thanh ghi CPU), khởi tạo bằng `0x00` (`0000 0000`).
- **Dòng 8 (`for (size_t i = 0; i < len; i++)`):** Vòng lặp ngoài duyệt lần lượt qua từng byte dữ liệu từ `i = 0` đến `len - 1`.
- **Dòng 9 (`crc ^= p[i];`):**
  - Toán tử **`^`** là phép **XOR từng bit (*Exclusive OR*)** — quy tắc: **2 bit giống nhau ra `0`, 2 bit khác nhau ra `1`** (`0^0=0`, `1^1=0`, `0^1=1`, `1^0=1`). Trong đại số đa thức $GF(2)$, phép XOR chính là phép cộng/trừ không nhớ! `crc ^= p[i]` tương đương `crc = crc ^ p[i]`, nạp byte mới trộn vào thanh ghi `crc`.
- **Dòng 10 (`for (uint8_t b = 0; b < 8; b++)`):** Vòng lặp trong xử lý từng bit trong 8 bits của byte đó (từ bit cao nhất xuống bit thấp nhất).
- **Dòng 11 (`if (crc & 0x80U)`):**
  - Số `0x80U` viết ra nhị phân 8-bit là **`1000 0000`** (chỉ có duy nhất bit số 7 — tức **MSB, Most Significant Bit** — bằng `1`, cả 7 bit còn lại bằng `0`).
  - Phép AND bit `crc & 0x80U` che tắt sạch 7 bit thấp và chỉ kiểm tra xem **bit cao nhất (bit 7) hiện tại của `crc` đang là `1` hay `0`**!
- **Dòng 12 (`crc = (uint8_t)((crc << 1) ^ 0x31U);`):**
  - Khi bit cao nhất bằng `1` (đa thức chia được cho $x^8$):
    1. `crc << 1`: Dịch trái toàn bộ các bit sang trái 1 bậc (đẩy bit 7 vừa kiểm tra ra ngoài, chèn bit `0` vào bit 0 — tương đương nhân đa thức với $x$).
    2. `^ 0x31U`: Lấy kết quả vừa dịch XOR với đa thức dư `0x31` (`0011 0001`).
    3. **Tại sao phải ép kiểu `(uint8_t)(...)` ở ngoài?** Trong chuẩn ngôn ngữ C có quy tắc *Integer Promotion*: khi thực hiện `crc << 1`, biến `uint8_t crc` tự động được nâng tạm lên kiểu `int` 32-bit, nên bit 7 bị đẩy sang vị trí bit 8 (`0x100`) chứ chưa mất đi ngay. Ép kiểu `(uint8_t)` cắt giữ lại đúng 8 bit thấp (`0..7`) gọn gàng, sạch sẽ!
- **Dòng 14 (`crc <<= 1;`):**
  - Khi bit cao nhất bằng `0` (nhánh `else`): không chia cho đa thức sinh, chỉ dịch trái 1 bit (`crc = crc << 1`, khi gán trực tiếp trở lại biến `uint8_t crc`, bit 8 tự động bị cắt bỏ).
- **Dòng 18 (`return crc;`):** Sau khi ăn hết `len` bytes, trả về giá trị dư 8-bit cuối cùng làm chữ ký CRC-8!

```mermaid
flowchart TD
    S(["Bắt đầu wsn_crc8(data, len)"]) --> INIT["p = (const uint8_t *)data<br/>crc = 0x00, i = 0"]
    INIT --> L_OUT{"i < len ?"}
    L_OUT -- "Sai (Đã hết dữ liệu)" --> RET(["Trả về crc (1 byte)"])
    L_OUT -- "Đúng" --> XOR_BYTE["crc = crc ^ p[i]<br/>b = 0"]
    XOR_BYTE --> L_IN{"b < 8 ?"}
    L_IN -- "Sai (Xong 8 bit)" --> NEXT_I["i++"] --> L_OUT
    L_IN -- "Đúng" --> CHK_MSB{"(crc & 0x80) != 0 ?<br/>(Bit 7 MSB == 1?)"}
    CHK_MSB -- "Đúng (MSB = 1)" --> POLY["crc = (uint8_t)((crc << 1) ^ 0x31)"]
    CHK_MSB -- "Sai (MSB = 0)" --> SHIFT["crc = (uint8_t)(crc << 1)"]
    POLY --> NEXT_B["b++"]
    SHIFT --> NEXT_B
    NEXT_B --> L_IN
```

#### Bước 4: Chạy tay minh họa từng bit với 1 byte thực tế (`p[0] = 0x57` = `'W'`)

Để bạn hiểu thấu suốt không còn một chút mơ hồ nào, ta hãy đóng vai CPU chạy tay `wsn_crc8` cho 1 byte đầu tiên của mọi gói tin: `data = { 0x57 }`, `len = 1`:
- Khởi đầu: `crc = 0x00` (`0000 0000`), `p[0] = 0x57` (`0101 0111`).
- Vào vòng lặp `i = 0`, Dòng 9: `crc ^= 0x57` $\rightarrow$ `crc = 0x00 ^ 0x57 = 0x57` (**`0101 0111`**).
- Bắt đầu 8 bước vòng lặp trong (`b = 0` đến `b = 7`), với hằng đa thức `0x31` = **`0011 0001`**:

| Bước `b` | `crc` đầu bước (Nhị phân / Hex) | Bit 7 MSB (`crc & 0x80`) | `crc << 1` (8 bit thấp) | Phép toán nhánh được chọn | `crc` cuối bước (Nhị phân / Hex) |
| :---: | :---: | :---: | :---: | :--- | :---: |
| **`b = 0`** | **`0`**`101 0111` (`0x57`) | `0` (Nhánh `else`) | `1010 1110` (`0xAE`) | Chỉ dịch trái | `1010 1110` (**`0xAE`**) |
| **`b = 1`** | **`1`**`010 1110` (`0xAE`) | **`1`** (Nhánh `if`) | `0101 1100` (`0x5C`) | `0101 1100 ^ 0011 0001` | `0110 1101` (**`0x6D`**) |
| **`b = 2`** | **`0`**`110 1101` (`0x6D`) | `0` (Nhánh `else`) | `1101 1010` (`0xDA`) | Chỉ dịch trái | `1101 1010` (**`0xDA`**) |
| **`b = 3`** | **`1`**`101 1010` (`0xDA`) | **`1`** (Nhánh `if`) | `1011 0100` (`0xB4`) | `1011 0100 ^ 0011 0001` | `1000 0101` (**`0x85`**) |
| **`b = 4`** | **`1`**`000 0101` (`0x85`) | **`1`** (Nhánh `if`) | `0000 1010` (`0x0A`) | `0000 1010 ^ 0011 0001` | `0011 1011` (**`0x3B`**) |
| **`b = 5`** | **`0`**`011 1011` (`0x3B`) | `0` (Nhánh `else`) | `0111 0110` (`0x76`) | Chỉ dịch trái | `0111 0110` (**`0x76`**) |
| **`b = 6`** | **`0`**`111 0110` (`0x76`) | `0` (Nhánh `else`) | `1110 1100` (`0xEC`) | Chỉ dịch trái | `1110 1100` (**`0xEC`**) |
| **`b = 7`** | **`1`**`110 1100` (`0xEC`) | **`1`** (Nhánh `if`) | `1101 1000` (`0xD8`) | `1101 1000 ^ 0011 0001` | `1110 1001` (**`0xE9`**) |

- Kết thúc vòng lặp: Hàm trả về `crc = 0xE9` (`1110 1001`, thập phân `233`)! Nếu có thêm byte thứ hai `p[1] = 0x01`, `crc` (`0xE9`) lại tiếp tục XOR với `0x01` rồi quay thêm 8 nhịp tương tự cho tới hết gói tin!

---

### 4.3. Hàm `wsn_pkt_finalize` — Đóng dấu gói tin qua con trỏ mảng byte `uint8_t *b` (Dòng 21–30)

```c
void wsn_pkt_finalize(void *pkt, size_t total_len)
{
    if (!pkt || total_len < 3) {
        return;
    }
    uint8_t *b = (uint8_t *)pkt;
    b[0] = WSN_PROTO_MAGIC;
    b[1] = WSN_PROTO_VERSION;
    b[total_len - 1] = wsn_crc8(b, total_len - 1);
}
```

#### Giải thích chi tiết từng dòng:

- **Dòng 21 (`void wsn_pkt_finalize(void *pkt, size_t total_len)`):**
  - Kiểu trả về `void`: Hàm không trả kết quả qua `return`, mà **ghi trực tiếp vào vùng nhớ struct** do con trỏ `pkt` trỏ tới!
  - Chú ý sự khác biệt tinh tế: Ở đây tham số là **`void *pkt` (KHÔNG có `const`)**, vì hàm này có nhiệm vụ sửa đổi vùng nhớ gói tin trước khi truyền đi!
  - Khi người gọi viết:
    ```c
    wsn_telemetry_pkt_t pkt = { .node_id = 3, .temp_c100 = 2544, /* ... */ };
    wsn_pkt_finalize(&pkt, sizeof(pkt)); // truyền địa chỉ &pkt và kích thước 39
    ```
    người gọi không cần mất công tự gán `pkt.magic`, `pkt.version` hay tự tính `pkt.crc8` — hàm này hoàn tất gói tin chỉ trong 1 dòng gọi!
- **Dòng 23–25 (`if (!pkt || total_len < 3) { return; }`):**
  - **Lập trình phòng thủ (*Defensive Programming*):**
    - `!pkt` tương đương `pkt == NULL` (địa chỉ `0x00000000`). Nếu không kiểm tra mà ghi `b[0] = ...` vào con trỏ `NULL`, CPU RISC-V sẽ lập tức dính lỗi phần cứng *StoreProhibited Panic* và treo khởi động lại chip!
    - `total_len < 3`: Một khung tin tối thiểu phải có đủ 3 chỗ cho `magic` (1 byte) + `version` (1 byte) + `crc8` (1 byte). Nếu `< 3` thì thoát an toàn ngay.
- **Dòng 26 (`uint8_t *b = (uint8_t *)pkt;`):**
  - Ép kiểu con trỏ `void *` sang con trỏ byte có quyền ghi `uint8_t *b`.
  - Nhờ **Quy luật thiết kế đồng nhất của cả 7 struct `__attribute__((packed))`** mà ta đã thấy ở Mục 3.6:
    - Ô nhớ đầu tiên `b[0]` **luôn luôn** trùng khít địa chỉ của trường `.magic`!
    - Ô nhớ thứ hai `b[1]` **luôn luôn** trùng khít địa chỉ của trường `.version`!
    - Ô nhớ cuối cùng `b[total_len - 1]` (vì mảng C đánh chỉ số từ `0` đến `total_len - 1`, ví dụ gói 39 bytes thì byte cuối là `b[38]`) **luôn luôn** trùng khít địa chỉ của trường `.crc8`!
- **Dòng 27 (`b[0] = WSN_PROTO_MAGIC;`):** Đóng dấu chữ `'W'` (`0x57`) vào byte `0`.
- **Dòng 28 (`b[1] = WSN_PROTO_VERSION;`):** Đóng dấu phiên bản `0x01` vào byte `1`.
- **Dòng 29 (`b[total_len - 1] = wsn_crc8(b, total_len - 1);`):**
  - Gọi `wsn_crc8` tính mã kiểm tra lỗi trên **`total_len - 1` byte đầu tiên** (tức từ `b[0]` đến `b[total_len - 2]`, bao gồm cả `magic` và `version` vừa đóng dấu xong, nhưng **trừ byte cuối cùng** ra vì byte cuối chính là nơi chứa kết quả CRC!), rồi ghi kết quả thẳng vào `b[total_len - 1]`.

---

### 4.4. Hàm `wsn_pkt_validate` — Ba lớp khiên kiểm duyệt gói tin thu từ sóng radio (Dòng 32–43)

```c
bool wsn_pkt_validate(const void *pkt, size_t actual_len, size_t expected_len)
{
    if (!pkt || actual_len != expected_len || expected_len < 3) {
        return false;
    }
    const uint8_t *b = (const uint8_t *)pkt;
    if (b[0] != WSN_PROTO_MAGIC || b[1] != WSN_PROTO_VERSION) {
        return false;
    }
    uint8_t calc = wsn_crc8(b, expected_len - 1);
    return calc == b[expected_len - 1];
}
```

#### Giải thích chi tiết từng dòng:

Khi ăng-ten Zigbee bắt được một mảng byte từ không trung đưa lên callback ứng dụng, dữ liệu đó là **chưa đáng tin cậy** (có thể bị cắt cụt, bị nhiễu sóng hay từ thiết bị lạ). Hàm `wsn_pkt_validate` dựng lên **3 lớp khiên bảo vệ liên tiếp** (chỉ trả về `true` nếu vượt qua cả 3 lớp):

- **Chữ ký hàm (Dòng 32):**
  - `const void *pkt`: Con trỏ chỉ đọc trỏ vào vùng đệm nhận được từ ngăn xếp Zigbee.
  - `size_t actual_len`: Độ dài payload thực tế thu được từ gói ZCL.
  - `size_t expected_len`: Độ dài chuẩn mà loại lệnh đó bắt buộc phải có (ví dụ nhận lệnh `WSN_CMD_TELEMETRY` thì truyền `sizeof(wsn_telemetry_pkt_t)` tức `39`).
- **Khiên 1 — Kiểm tra Con trỏ & Kích thước chính xác (Dòng 34–36):**
  - `if (!pkt || actual_len != expected_len || expected_len < 3) return false;`
  - Nếu con trỏ rỗng, hoặc gói thu được thiếu dù chỉ 1 byte hay thừa 1 byte so với `sizeof` của struct đích (`actual_len != expected_len`), từ chối ngay (`return false`)! Điều này ngăn chặn triệt để lỗi đọc tràn ra ngoài vùng đệm (*Out-of-Bounds Buffer Read*) khi ép con trỏ sang struct ở bước sau!
- **Khiên 2 — Kiểm tra Định danh & Phiên bản giao thức (Dòng 37–40):**
  - `const uint8_t *b = (const uint8_t *)pkt;`
  - `if (b[0] != WSN_PROTO_MAGIC || b[1] != WSN_PROTO_VERSION) return false;`
  - Đối chiếu byte `0` phải đúng là `'W'` (`0x57`) và byte `1` phải đúng phiên bản `0x01`.
- **Khiên 3 — Đối chiếu tính toàn vẹn dữ liệu bằng CRC-8 (Dòng 41–42):**
  - `uint8_t calc = wsn_crc8(b, expected_len - 1);`: Bên nhận tự chạy lại hàm `wsn_crc8` trên `expected_len - 1` byte đầu tiên để tính ra mã `calc`.
  - `return calc == b[expected_len - 1];`: So sánh mã tự tính `calc` với mã CRC mà bên gửi đã niêm phong ở byte cuối cùng `b[expected_len - 1]`. Nếu khớp bằng nhau trả về `true` (gói tin sạch 100%), nếu lệch trả về `false` (gói tin bị hỏng bit trên đường truyền -> hủy bỏ an toàn!).

---

### 4.5. Hàm `wsn_ieee_to_str` — Đảo ngược Little-Endian sang chuỗi MAC EUI-64 bằng `snprintf` (Dòng 45–53)

```c
void wsn_ieee_to_str(const uint8_t ieee_le[8], char out_str[24])
{
    if (!ieee_le || !out_str) {
        return;
    }
    snprintf(out_str, 24, "%02x:%02x:%02x:%02x:%02x:%02x:%02x:%02x",
             ieee_le[7], ieee_le[6], ieee_le[5], ieee_le[4],
             ieee_le[3], ieee_le[2], ieee_le[1], ieee_le[0]);
}
```

Hàm ngắn gọn 9 dòng này chứa **3 kiến thức cực kỳ quan trọng của ngôn ngữ C** mà sinh viên rất hay vấp lỗi khi đi thi và đi làm:

#### Kiến thức 1: Mảng truyền vào hàm trong C thực chất là Con trỏ (`Array-to-Pointer Decay`)

- Nhìn dòng 45: `void wsn_ieee_to_str(const uint8_t ieee_le[8], char out_str[24])`.
- Trong ngôn ngữ C, khi bạn viết tham số hàm dạng mảng `uint8_t ieee_le[8]`, trình biên dịch **KHÔNG copy 8 bytes mảng**, mà tự động biến tham số đó thành **con trỏ `const uint8_t *ieee_le`** và **`char *out_str`**! Con số `8` và `24` trong ngoặc vuông đóng vai trò tài liệu nhắc nhở lập trình viên phải truyền mảng đủ lớn.
- Vì bản chất chúng là con trỏ, người gọi hoàn toàn có thể vô tình truyền `NULL` vào -> đó là lý do Dòng 47 **phải kiểm tra `if (!ieee_le || !out_str) return;`**!
- Và cũng vì `out_str` là con trỏ trỏ thẳng vào mảng `char buf[24]` của hàm gọi, khi `snprintf` ghi các ký tự vào `out_str`, hàm gọi bên ngoài nhận được chuỗi kết quả ngay lập tức!

#### Kiến thức 2: Tại sao mảng chuỗi `out_str` phải dài đúng `24` bytes (chứ không phải `23`)?

Hãy đếm độ dài chuỗi địa chỉ MAC 64-bit chuẩn `"40:4c:ca:ff:fe:5a:12:34"`:
- 8 byte in ra dạng Hex, mỗi byte gồm 2 chữ số Hex: $8 \times 2 = 16$ ký tự.
- Giữa 8 cặp số có **7 dấu hai chấm `:`**: $16 + 7 = 23$ ký tự nhìn thấy được.
- **QUY TẮC SỐNG CÒN CỦA CHUỖI TRONG C:** Mọi chuỗi ký tự (`char[]`) trong C bắt buộc phải kết thúc bằng **1 byte ký tự rỗng NUL (`'\0'`, mã ASCII bằng `0`)** ở cuối để các hàm `printf`, `strlen` biết điểm dừng của chuỗi!
- Do đó tổng kích thước bộ đệm tối thiểu bắt buộc là: $23 + 1 = \mathbf{24\text{ bytes}}$!

#### Kiến thức 3: Tại sao phải in ngược thứ tự `ieee_le[7], ieee_le[6], ..., ieee_le[0]` (Little-Endian vs Big-Endian)?

- Chip ESP32-H2/C6 và ngăn xếp Zigbee ZBOSS (`esp_zb_get_long_address()`) lưu số 64-bit theo chuẩn **Little-Endian (*Đầu nhỏ đi trước*)**: nghĩa là **byte có trọng số thấp nhất (LSB)** nằm ở chỉ số mảng `0`, còn **byte có trọng số cao nhất (MSB — chứa 3 byte mã hãng sản xuất Espressif OUI như `40:4c:ca`)** lại nằm ở chỉ số mảng `7`!
- Trong khi đó, con người viết số và viết địa chỉ MAC theo thứ tự từ trái sang phải là **Big-Endian (*Byte cao viết trước, byte thấp viết sau*)**!

```mermaid
flowchart LR
    subgraph MemLE["Bộ nhớ Zigbee Little-Endian: ieee_le[0..7]"]
        direction LR
        B0["[0]<br/>0x34 (LSB)"] --- B1["[1]<br/>0x12"] --- B2["[2]<br/>0x5a"] --- B3["[3]<br/>0xfe"] --- B4["[4]<br/>0xff"] --- B5["[5]<br/>0xca"] --- B6["[6]<br/>0x4c"] --- B7["[7]<br/>0x40 (MSB)"]
    end

    MemLE -->|"Đảo thứ tự ieee_le[7] xuống ieee_le[0]<br/>qua hàm snprintf"| STR["Chuỗi con người đọc & gửi JSON (24 bytes):<br/>&quot;40:4c:ca:ff:fe:5a:12:34\0&quot;"]
```

- **Giải thích hàm chuẩn `snprintf(out_str, 24, "%02x:...", ...)` (Dòng 50–52):**
  - **Tại sao dùng `snprintf` mà không dùng `sprintf`?** Hàm `sprintf` cũ không kiểm tra kích thước mảng đích, rất dễ ghi tràn bộ nhớ (*Buffer Overflow* — lỗ hổng bảo mật kinh điển trong C). Hàm `snprintf` có tham số thứ hai là `24`, đảm bảo nó chỉ ghi tối đa `23` ký tự + `1` byte `'\0'`, không bao giờ tràn ra ngoài 24 bytes!
  - **Giải mã đặc tả định dạng `"%02x"`:**
    - `%x`: Đổi số nguyên không dấu sang chuỗi hệ thập lục phân chữ thường (`0..9`, `a..f`).
    - `2`: Độ rộng hiển thị tối thiểu là **2 ký tự**.
    - `0`: Nếu số nhỏ hơn `0x10` (chỉ có 1 chữ số hex, ví dụ `0x05`), tự động **điền thêm chữ số `0` vào bên trái** thành `"05"` (nếu chỉ viết `%x` sẽ in ra `"5"` làm chuỗi MAC bị ngắn lệch thành `"40:4c:ca:ff:fe:5a:5:4"`, còn nếu viết `%2x` không có số `0` sẽ điền dấu cách `" 5"`!).

---

## Tổng kết Bài 02

Qua việc giải phẫu toàn bộ 180 dòng `wsn_proto.h` và 53 dòng `wsn_proto.c`, bạn đã làm chủ những kỹ thuật cốt lõi nhất của lập trình giao thức nhúng C:
1. Dùng **`__attribute__((packed))`** và các kiểu cố định bit (`uint8_t`, `int8_t`, `uint16_t`, `int16_t`, `uint32_t`) kèm quy ước điểm cố định **`_c100` (`0.01 °C`)** để nén trọn vẹn 19 trường Telemetry vào **39 bytes**, truyền vừa khít trong 1 khung sóng IEEE 802.15.4 duy nhất mà không cần số thực `float`.
2. Dùng phép dịch bit **`(1U << n)`** để đóng gói 6 cờ trạng thái độc lập vào 1 byte `flags`.
3. Thiết kế khuôn khung đồng nhất `{ magic, version, ..., crc8 }` để chỉ dùng 1 cặp hàm **`wsn_pkt_finalize`** / **`wsn_pkt_validate`** với con trỏ tổng quát **`void *`** phục vụ cho toàn bộ 7 loại bản tin của mạng.
4. Hiểu tường tận từng bước dịch bit và XOR của đa thức **CRC-8 (`0x31`)** cũng như cách đảo thứ tự **Little-Endian** khi định dạng chuỗi địa chỉ MAC EUI-64 an toàn với `snprintf`.

Ở **Bài 03** tiếp theo, chúng ta sẽ giải mã toàn bộ thư viện dùng chung thứ hai là **`wsn_backoff`**: tìm hiểu tại sao mạng không dây phải dùng CSMA/CA thay vì CSMA/CD, cách dùng con trỏ cấu trúc `bo->attempt` và toán tử giải tham chiếu `*out_delay_ms`, cùng thuật toán **Truncated Binary Exponential Backoff (BEB)** và **Jitter** chống tràn số 64-bit!
