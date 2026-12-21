# BÀI 01: HỆ THỐNG BUILD ESP-IDF — CMAKE, KCONFIG, BẢNG PHÂN VÙNG FLASH VÀ SCRIPT TỰ ĐỘNG HÓA

> **Đối tượng đọc:** Sinh viên mới bắt đầu học lập trình nhúng C và ESP-IDF.  
> **Mục tiêu bài học:** Hiểu thấu đáo **100% từng dòng cấu hình và kịch bản build** trong dự án mạng cảm biến không dây Zigbee (`wsn-zigbee-temp/firmware`). Sau bài này, bạn sẽ hiểu làm thế nào từ các file mã nguồn `.c`/`.h` trên máy tính lại biến thành 6 bản firmware nhị phân `.bin` nạp vào chip **ESP32-H2** (Node cảm biến/Relay) và **ESP32-C6** (Gateway Zigbee–Wi-Fi), cách chia bộ nhớ Flash 4 MB trên chip, và cách truyền tham số cấu hình vào code C mà không tốn một byte RAM nào.

---

## Mục lục

1. [Bức tranh tổng thể: Hệ thống Build ESP-IDF hoạt động như thế nào?](#1-bức-tranh-tổng-thể-hệ-thống-build-esp-idf-hoạt-động-như-thế-nào)
2. [Nhóm 1: Các file `CMakeLists.txt` của Node và Gateway](#2-nhóm-1-các-file-cmakelists-của-node-và-gateway)
   - [2.1. `firmware/node/CMakeLists.txt` (Dòng 1–9)](#21-firmwarenodecmakeliststxt-dòng-19)
   - [2.2. `firmware/node/main/CMakeLists.txt` (Dòng 1–5)](#22-firmwarenodemaincmakeliststxt-dòng-15)
   - [2.3. `firmware/gateway/CMakeLists.txt` (Dòng 1–9)](#23-firmwaregatewaycmakeliststxt-dòng-19)
   - [2.4. `firmware/gateway/main/CMakeLists.txt` (Dòng 1–5)](#24-firmwaregatewaymaincmakeliststxt-dòng-15)
3. [Nhóm 2: Quản lý thư viện Zigbee với `idf_component.yml`](#3-nhóm-2-quản-lý-thư-viện-zigbee-với-idf_componentyml)
   - [3.1. `firmware/node/components/node_zb/idf_component.yml` (Dòng 1–4)](#31-firmwarenodecomponentsnode_zbidf_componentyml-dòng-14)
   - [3.2. `firmware/gateway/components/gw_zb/idf_component.yml` (Dòng 1–4)](#32-firmwaregatewaycomponentsgw_zbidf_componentyml-dòng-14)
4. [Nhóm 3: Bảng phân vùng bộ nhớ Flash (`partitions.csv`)](#4-nhóm-3-bảng-phân-vùng-bộ-nhớ-flash-partitionscsv)
   - [4.1. Kiến thức nền tảng: Bộ nhớ Flash 4 MB và địa chỉ Hex `0x9000`](#41-kiến-thức-nền-tảng-bộ-nhớ-flash-4-mb-và-địa-chỉ-hex-0x9000)
   - [4.2. `firmware/node/partitions.csv` (Dòng 1–6)](#42-firmwarenodepartitionscsv-dòng-16)
   - [4.3. `firmware/gateway/partitions.csv` (Dòng 1–6)](#43-firmwaregatewaypartitionscsv-dòng-16)
5. [Nhóm 4: Định nghĩa menu tham số dự án (`Kconfig.projbuild`)](#5-nhóm-4-định-nghĩa-menu-tham-số-dự-án-kconfigprojbuild)
   - [5.1. Cơ chế Kconfig biến thành hằng `#define CONFIG_...` trong C](#51-cơ-chế-kconfig-biến-thành-hằng-define-config_-trong-c)
   - [5.2. `firmware/node/main/Kconfig.projbuild` (Dòng 1–76)](#52-firmwarenodemainkconfigprojbuild-dòng-176)
   - [5.3. `firmware/gateway/main/Kconfig.projbuild` (Dòng 1–55)](#53-firmwaregatewaymainkconfigprojbuild-dòng-155)
6. [Nhóm 5: Cấu hình `sdkconfig.defaults` và Đa hồ sơ `profiles/*.defaults`](#6-nhóm-5-cấu-hình-sdkconfigdefaults-và-đa-hồ-sơ-profilesdefaults)
   - [6.1. Cơ chế chồng lớp (Overlay) tạo 5 Node từ 1 mã nguồn duy nhất](#61-cơ-chế-chồng-lớp-overlay-tạo-5-node-từ-1-mã-nguồn-duy-nhất)
   - [6.2. `firmware/node/sdkconfig.defaults` (Dòng 1–23)](#62-firmwarenodesdkconfigdefaults-dòng-123)
   - [6.3. Hồ sơ Router chuyển tiếp: `relay1.defaults` và `relay2.defaults` (Dòng 1–10)](#63-hồ-sơ-router-chuyển-tiếp-relay1defaults-và-relay2defaults-dòng-110)
   - [6.4. Hồ sơ Nút lá ngủ sâu: `leaf3.defaults`, `leaf4.defaults`, `leaf5.defaults` (Dòng 1–10)](#64-hồ-sơ-nút-lá-ngủ-sâu-leaf3defaults-leaf4defaults-leaf5defaults-dòng-110)
   - [6.5. `firmware/gateway/sdkconfig.defaults` (Dòng 1–19)](#65-firmwaregatewaysdkconfigdefaults-dòng-119)
7. [Nhóm 6: Kịch bản tự động hóa Build & Nạp firmware (`build_all.bat` & `build_all.ps1`)](#7-nhóm-6-kịch-bản-tự-động-hóa-build--nạp-firmware-build_allbat--build_allps1)
   - [7.1. `firmware/build_all.bat` (Dòng 1–20)](#71-firmwarebuild_allbat-dòng-120)
   - [7.2. `firmware/build_all.ps1` (Dòng 1–87)](#72-firmwarebuild_allps1-dòng-187)

---

## 1. Bức tranh tổng thể: Hệ thống Build ESP-IDF hoạt động như thế nào?

Khi bạn mới học lập trình C trên máy tính PC, bạn thường chỉ gõ `gcc main.c -o main.exe` rồi chạy. Nhưng trong lập trình nhúng thực tế cho vi điều khiển **ESP32-H2** và **ESP32-C6** (sử dụng kiến trúc CPU **RISC-V 32-bit**), quá trình biên dịch phức tạp hơn nhiều vì:

1. **Biên dịch chéo (Cross-Compilation):** Máy tính của bạn chạy chip Intel/AMD x86_64 (Windows), nhưng file nhị phân tạo ra phải là mã máy RISC-V (`riscv32-esp-elf-gcc`) để nạp vào chip ESP32-H2 hoặc ESP32-C6.
2. **Kiến trúc chia nhỏ theo Thành phần (Component-based Architecture):** ESP-IDF không gom tất cả code vào một cục mà chia thành từng **Component** (mô-đun độc lập, ví dụ: `wsn_proto`, `wsn_backoff`, `node_sensor`, `gw_wifi`...). Mỗi component tự khai báo nó có file `.c` nào, thư mục `.h` nào, và cần dùng thêm component nào khác.
3. **Chia sẻ mã nguồn dùng chung (Shared Components):** Dự án có 2 ứng dụng riêng biệt (`firmware/node` cho ESP32-H2 và `firmware/gateway` cho ESP32-C6), nhưng cả hai đều phải hiểu cùng một định dạng gói tin (`wsn_proto`) và thuật toán tránh xung đột (`wsn_backoff`) đặt tại thư mục cha `firmware/components/`.
4. **Cấu hình lúc biên dịch (Compile-time Configuration):** Cùng một bộ code `firmware/node`, nhưng khi nạp cho **Node 1 (Relay)** thì phải bật chức năng Router không ngủ, mang ID = 1; khi nạp cho **Node 3 (Leaf)** thì phải bật chế độ End Device ngủ tiết kiệm pin, mang ID = 3. Hệ thống **Kconfig + `sdkconfig.defaults`** giải quyết việc này.

Sơ đồ dưới đây mô tả luồng đi từ các file cấu hình bạn sắp đọc cho tới file `.bin` nạp xuống mạch phần cứng:

```mermaid
flowchart TD
    subgraph Shared["Thư mục dùng chung: firmware/components/"]
        WP["wsn_proto<br/>(Khung tin nhị phân + CRC-8)"]
        WB["wsn_backoff<br/>(Thuật toán BEB + Jitter)"]
    end

    subgraph NodeProj["Dự án Node: firmware/node/ (Chip ESP32-H2)"]
        NCM["CMakeLists.txt + main/CMakeLists.txt"]
        NKC["main/Kconfig.projbuild"]
        NSD["sdkconfig.defaults + profiles/*.defaults"]
        NPT["partitions.csv (App 1400KB)"]
        NYM["node_zb/idf_component.yml<br/>(esp-zigbee-lib + esp-zboss-lib)"]
    end

    subgraph GwProj["Dự án Gateway: firmware/gateway/ (Chip ESP32-C6)"]
        GCM["CMakeLists.txt + main/CMakeLists.txt"]
        GKC["main/Kconfig.projbuild"]
        GSD["sdkconfig.defaults (Wi-Fi + Zigbee Coex)"]
        GPT["partitions.csv (App 1900KB)"]
        GYM["gw_zb/idf_component.yml<br/>(esp-zigbee-lib + esp-zboss-lib)"]
    end

    SCRIPT["build_all.bat -> build_all.ps1"] --> NCM
    SCRIPT --> GCM
    Shared --> NCM
    Shared --> GCM

    NKC & NSD --> N_HDR["build_*/config/sdkconfig.h<br/>(#define CONFIG_WSN_...)"]
    GKC & GSD --> G_HDR["build_gateway/config/sdkconfig.h<br/>(#define CONFIG_WSN_...)"]

    NCM & NPT & NYM & N_HDR --> N_BIN["5 bản Firmware Node (.bin)<br/>relay1, relay2, leaf3, leaf4, leaf5"]
    GCM & GPT & GYM & G_HDR --> G_BIN["1 bản Firmware Gateway (.bin)<br/>build_gateway"]
```

---

## 2. Nhóm 1: Các file `CMakeLists.txt` của Node và Gateway

**CMake** không phải là trình biên dịch C; nó là **"kiến trúc sư lập bản vẽ thi công"**. CMake đọc các file `CMakeLists.txt`, tìm tất cả các component liên quan, rồi xuất ra kịch bản `build.ninja` để công cụ **Ninja** gọi trình biên dịch `riscv32-esp-elf-gcc` dịch từng file `.c`.

Trong một dự án ESP-IDF, luôn có **2 cấp `CMakeLists.txt`**:
- **Cấp Dự án (Top-level Project `CMakeLists.txt`):** Nằm ở thư mục gốc của dự án (`firmware/node/CMakeLists.txt` hoặc `firmware/gateway/CMakeLists.txt`), khai báo tên dự án và nơi tìm các thư mục component.
- **Cấp Component (`main/CMakeLists.txt`, `components/*/CMakeLists.txt`):** Nằm bên trong từng component, khai báo danh sách file `.c` và thư viện phụ thuộc của riêng component đó.

---

### 2.1. `firmware/node/CMakeLists.txt` (Dòng 1–9)

Nội dung nguyên bản toàn bộ 9 dòng của file:

```cmake
cmake_minimum_required(VERSION 3.16)

set(EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../components"
    "${CMAKE_CURRENT_LIST_DIR}/components"
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(wsn_zigbee_node)
```

#### Giải thích chi tiết từng dòng:

- **Dòng 1: `cmake_minimum_required(VERSION 3.16)`**
  - **Ý nghĩa:** Yêu cầu phần mềm CMake trên máy tính phải có phiên bản tối thiểu là `3.16`.
  - **Tại sao cần:** Hệ thống macro build của ESP-IDF v5.x sử dụng các cú pháp CMake hiện đại có từ bản 3.16 trở lên. Nếu máy cài bản CMake quá cũ, CMake sẽ báo lỗi dừng ngay ở dòng 1 với thông báo rõ ràng thay vì chạy tiếp rồi báo lỗi khó hiểu.

- **Dòng 2:** *(Dòng trống giúp phân tách bố cục file dễ đọc).*

- **Dòng 3–6: Khối lệnh `set(EXTRA_COMPONENT_DIRS ...)`**
  - **`set(TÊN_BIẾN giá_trị_1 giá_trị_2 ...)`:** Lệnh tạo hoặc gán giá trị cho một biến danh sách (list variable) trong ngôn ngữ CMake.
  - **Tại sao biến lại tên là `EXTRA_COMPONENT_DIRS`?** Đây là **tên biến đặc biệt do ESP-IDF quy định sẵn** (viết hoa `UPPER_SNAKE_CASE`), nghĩa là *"Danh sách các thư mục chứa component bổ sung"*. Mặc định, ESP-IDF chỉ tìm component trong thư mục `main/` và `components/` ngay bên trong dự án. Nếu bạn để component ở chỗ khác, bạn phải khai báo vào biến này.
  - **`${CMAKE_CURRENT_LIST_DIR}`:** Cú pháp `${...}` dùng để lấy giá trị của một biến trong CMake. `CMAKE_CURRENT_LIST_DIR` là biến có sẵn của CMake chứa đường dẫn tuyệt đối tới thư mục đang chứa file `CMakeLists.txt` hiện tại (ở đây chính là `.../wsn-zigbee-temp/firmware/node`).
  - **Dòng 4: `"${CMAKE_CURRENT_LIST_DIR}/../components"`**
    - Ký hiệu `..` nghĩa là lùi ra thư mục cha một cấp (`firmware/`), rồi đi vào `components`.
    - Đường dẫn thực tế trở thành `.../firmware/components` — nơi chứa 2 thư viện dùng chung là `wsn_proto` và `wsn_backoff`!
  - **Dòng 5: `"${CMAKE_CURRENT_LIST_DIR}/components"`**
    - Trỏ thẳng vào `.../firmware/node/components` — nơi chứa các thư viện riêng của Node (`node_app`, `node_zb`, `node_sensor`, `node_store`, `node_led`...). Ghi tường minh cả hai đường dẫn trong ngoặc kép `"..."` giúp CMake không bị lỗi khi đường dẫn thư mục Windows có dấu cách và ngoặc đơn như `New folder (2)`!

- **Dòng 7:** *(Dòng trống).*

- **Dòng 8: `include($ENV{IDF_PATH}/tools/cmake/project.cmake)`**
  - **`$ENV{IDF_PATH}`:** Đọc biến môi trường (Environment Variable) tên là `IDF_PATH` từ hệ điều hành Windows (ví dụ `C:\Espressif\frameworks\esp-idf-v5.x`).
  - **`include(...)`:** Nạp và thực thi toàn bộ mã kịch bản cốt lõi `project.cmake` của Espressif. File này định nghĩa cách gọi trình biên dịch RISC-V, cách sinh bảng phân vùng, cách quét `EXTRA_COMPONENT_DIRS`...
  - **Lưu ý sống còn cho người mới:** Dòng `set(EXTRA_COMPONENT_DIRS ...)` ở dòng 3–6 **BẮT BUỘC phải đặt TRƯỚC dòng `include(...)` này**! Vì ngay khi `project.cmake` được nạp hoặc khi gọi `project()`, nó sẽ đọc biến `EXTRA_COMPONENT_DIRS`. Nếu bạn đặt `set(...)` ở cuối file, ESP-IDF sẽ không tìm thấy `wsn_proto`!

- **Dòng 9: `project(wsn_zigbee_node)`**
  - Khởi tạo dự án biên dịch với tên định danh `wsn_zigbee_node` (quy ước `snake_case` chữ thường nối bằng gạch dưới).
  - Tên này quyết định tên các file đầu ra trong thư mục build: `wsn_zigbee_node.elf` (file chứa mã máy kèm bảng ký hiệu gỡ lỗi) và `wsn_zigbee_node.bin` (file nhị phân thuần túy nạp xuống Flash của ESP32-H2).

---

### 2.2. `firmware/node/main/CMakeLists.txt` (Dòng 1–5)

Trong ESP-IDF, thư mục `main/` là một component đặc biệt chứa hàm khởi đầu `app_main(void)` (tương đương hàm `main()` trong C chuẩn). Nội dung toàn bộ 5 dòng:

```cmake
idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES nvs_flash node_app
)
```

#### Giải thích chi tiết từng dòng:

- **Dòng 1 & Dòng 5: `idf_component_register( ... )`**
  - Là hàm CMake do ESP-IDF cung cấp để đăng ký thư mục hiện tại (`main`) trở thành một Component trong đồ thị biên dịch.
- **Dòng 2: `SRCS "main.c"`**
  - `SRCS` (viết tắt của *Sources*): Liệt kê các file mã nguồn `.c` cần được biên dịch thành mã máy. Ở đây `main/` rất gọn gàng, chỉ có duy nhất `main.c` đóng vai trò điểm khởi động, còn toàn bộ logic nghiệp vụ đã được tách sạch sang các component chuyên biệt.
- **Dòng 3: `INCLUDE_DIRS "."`**
  - `INCLUDE_DIRS` (*Include Directories*): Khai báo các thư mục chứa file tiêu đề `.h` công khai của component này. Dấu chấm `"."` đại diện cho chính thư mục hiện tại (`firmware/node/main`).
- **Dòng 4: `REQUIRES nvs_flash node_app`**
  - `REQUIRES`: Khai báo danh sách các component mà `main.c` cần sử dụng (`#include`).
  - **`nvs_flash`**: Component có sẵn của ESP-IDF dùng để khởi tạo bộ nhớ lưu trữ không mất điện NVS trên Flash (`nvs_flash_init()`).
  - **`node_app`**: Component ứng dụng trung tâm của Node (nằm trong `firmware/node/components/node_app`). Khi khai báo `REQUIRES node_app`, CMake tự động thêm đường dẫn `include/` của `node_app` vào cờ `-I` của trình biên dịch GCC và nối (link) thư viện `libnode_app.a` vào chương trình cuối cùng.

---

### 2.3. `firmware/gateway/CMakeLists.txt` (Dòng 1–9)

Nội dung toàn bộ 9 dòng của file cấp dự án phía Gateway:

```cmake
cmake_minimum_required(VERSION 3.16)

set(EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../components"
    "${CMAKE_CURRENT_LIST_DIR}/components"
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(wsn_zigbee_gateway)
```

#### Giải thích chi tiết từng dòng:

- **Dòng 1–2:** Yêu cầu CMake tối thiểu `3.16` giống hệt phía Node.
- **Dòng 3–6:** Cấu hình `EXTRA_COMPONENT_DIRS`:
  - `"${CMAKE_CURRENT_LIST_DIR}/../components"`: Cùng trỏ về `.../firmware/components`! Đây chính là điểm kết nối kiến trúc giúp **Gateway (ESP32-C6)** dùng chung chính xác từng dòng code `wsn_proto` với **Node (ESP32-H2)**. Nếu bạn sửa cấu trúc gói tin trong `wsn_proto.h`, cả Node và Gateway đều cập nhật đồng bộ 100%, không bao giờ xảy ra lỗi "bên gửi sửa mà bên nhận quên sửa"!
  - `"${CMAKE_CURRENT_LIST_DIR}/components"`: Trỏ về `.../firmware/gateway/components` (chứa các mô-đun riêng của Gateway: `gw_wifi`, `gw_time`, `gw_registry`, `gw_zb`, `gw_uplink`).
- **Dòng 7–8:** Nạp bộ khung `project.cmake` từ `$ENV{IDF_PATH}`.
- **Dòng 9: `project(wsn_zigbee_gateway)`**
  - Đặt tên dự án là `wsn_zigbee_gateway`, xuất ra file nhị phân `wsn_zigbee_gateway.bin` nạp cho chip ESP32-C6.

---

### 2.4. `firmware/gateway/main/CMakeLists.txt` (Dòng 1–5)

Nội dung toàn bộ 5 dòng của component `main` phía Gateway:

```cmake
idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES nvs_flash esp_driver_gpio freertos esp_timer gw_wifi gw_time gw_registry gw_zb gw_uplink
)
```

#### Giải thích chi tiết từng dòng:

- **Dòng 1–3 & Dòng 5:** Đăng ký component `main` với file nguồn `"main.c"` và thư mục include `"."`.
- **Dòng 4: `REQUIRES nvs_flash esp_driver_gpio freertos esp_timer gw_wifi gw_time gw_registry gw_zb gw_uplink`**
  - Tại sao `main.c` của Gateway lại `REQUIRES` nhiều component hơn Node? Vì `firmware/gateway/main/main.c` trực tiếp đứng ra điều phối khởi tạo toàn bộ các phân hệ của trạm trung tâm theo đúng thứ tự:
    1. **`nvs_flash`** *(ESP-IDF)*: Khởi tạo vùng nhớ Flash NVS (cần thiết cho cả Wi-Fi và lưu trữ cấu hình).
    2. **`esp_driver_gpio`** *(ESP-IDF)*: Trình điều khiển chân vào/ra số GPIO — dùng để đọc nút nhấn `BOOT` (GPIO 9 trên ESP32-C6: nhấn ngắn mở mạng Zigbee Permit-Join 180s, nhấn giữ 4s khôi phục cài đặt gốc Factory Reset).
    3. **`freertos`** *(ESP-IDF)*: Hệ điều hành thời gian thực FreeRTOS — cung cấp Task (`xTaskCreate`), `vTaskDelay`, Mutex/Queue để chạy song song luồng Wi-Fi HTTP và luồng Zigbee.
    4. **`esp_timer`** *(ESP-IDF)*: Bộ định thời phần cứng độ phân giải 1 micro-giây (`esp_timer_get_time()`), dùng đo thời gian hoạt động và đóng dấu mốc thời gian đo RTT Ping.
    5. **`gw_wifi`** *(Nội bộ)*: Quản lý kết nối Wi-Fi Station 2.4 GHz tới Router phòng thí nghiệm.
    6. **`gw_time`** *(Nội bộ)*: Đồng bộ đồng hồ thời gian thực qua giao thức SNTP/Server Epoch.
    7. **`gw_registry`** *(Nội bộ)*: Bảng danh bạ lưu trạng thái các Node cảm biến trong RAM kèm hàng đợi bản tin chờ đẩy lên Server.
    8. **`gw_zb`** *(Nội bộ)*: Ngăn xếp Zigbee Coordinator tiếp nhận gói tin từ mạng lưới cảm biến và phát lệnh điều khiển xuống Node.
    9. **`gw_uplink`** *(Nội bộ)*: Tiến trình HTTP Client gửi gói JSON đồng bộ định kỳ lên máy chủ FastAPI (`/api/v1/gateway/sync`).

---

## 3. Nhóm 2: Quản lý thư viện Zigbee với `idf_component.yml`

Trong ESP-IDF v5.x, bộ khung ESP-IDF gốc không nhồi sẵn toàn bộ thư viện Zigbee vào bên trong để tránh làm bộ cài nặng nề, mà sử dụng công cụ **IDF Component Manager** (tương tự `pip` của Python hay `npm` của Node.js). Các thư viện ngoài được khai báo trong file cấu hình định dạng YAML có tên chuẩn là **`idf_component.yml`**.

Khi chạy build lần đầu, ESP-IDF đọc file này, tự động tải đúng phiên bản thư viện từ kho lưu trữ chính thức *Espressif Component Registry* về thư mục `managed_components/` và khóa phiên bản vào file `dependencies.lock`.

---

### 3.1. `firmware/node/components/node_zb/idf_component.yml` (Dòng 1–4)

Nội dung toàn bộ 4 dòng:

```yaml
dependencies:
  idf: ">=5.2.0"
  espressif/esp-zigbee-lib: "~1.6.9"
  espressif/esp-zboss-lib: "~1.6.0"
```

#### Giải thích chi tiết từng dòng:

- **Dòng 1: `dependencies:`**
  - Từ khóa gốc của chuẩn YAML khai báo danh sách các gói phụ thuộc. Lưu ý trong YAML, cấu trúc cha–con được xác định bằng **khoảng trắng thụt đầu dòng** (2 dấu cách ở các dòng 2–4), tuyệt đối không dùng phím Tab.
- **Dòng 2: `  idf: ">=5.2.0"`**
  - Khai báo component `node_zb` yêu cầu phiên bản khung **ESP-IDF từ `5.2.0` trở lên** (`>=`). Chip ESP32-H2 và các API quản lý năng lượng Light Sleep kết hợp IEEE 802.15.4 hoạt động ổn định từ nhánh ESP-IDF 5.2+.
- **Dòng 3: `  espressif/esp-zigbee-lib: "~1.6.9"`**
  - **`espressif/esp-zigbee-lib`** (tên dạng `nhà_cung_cấp/tên_gói`): Thư viện **ESP-Zigbee SDK** chính hãng của Espressif, cung cấp các hàm C thân thiện có tiền tố `esp_zb_...` (như tạo Endpoint, tạo Cluster, gửi ZCL Custom Command, mở mạng...).
  - **Ý nghĩa ký hiệu xấp xỉ `"~1.6.9"` (Tilde Version Range trong Semantic Versioning `MAJOR.MINOR.PATCH`):**
    - `1` = Major (phiên bản lớn), `6` = Minor (phiên bản tính năng), `9` = Patch (bản vá lỗi).
    - Dấu ngã `~1.6.9` cho phép trình quản lý tải phiên bản **`>= 1.6.9` và `< 1.7.0`** (ví dụ `1.6.9`, `1.6.10` nếu có bản sửa lỗi nhỏ, nhưng **chặn không lên `1.7.0`**). Điều này cực kỳ quan trọng trong nhúng vì bản `1.7.0` có thể đổi tên struct hoặc thay đổi hành vi API làm lỗi biên dịch!
- **Dòng 4: `  espressif/esp-zboss-lib: "~1.6.0"`**
  - **`espressif/esp-zboss-lib`**: Thư viện lõi ngăn xếp giao thức **ZBOSS (Zigbee Open Source Stack)** chuẩn Zigbee PRO / Zigbee 3.0 được chứng nhận bởi Connectivity Standards Alliance (CSA).
  - Mối quan hệ: `esp-zigbee-lib` là lớp vỏ API phía trên của Espressif, còn `esp-zboss-lib` là "động cơ" xử lý định tuyến Mesh AODV, mã hóa AES-128 CCM*, quản lý bảng hàng xóm ở bên dưới. Ký hiệu `"~1.6.0"` giữ thư viện trong nhánh `1.6.x` tương thích đồng bộ với `esp-zigbee-lib ~1.6.9`.

---

### 3.2. `firmware/gateway/components/gw_zb/idf_component.yml` (Dòng 1–4)

Nội dung toàn bộ 4 dòng:

```yaml
dependencies:
  idf: ">=5.2.0"
  espressif/esp-zigbee-lib: "~1.6.9"
  espressif/esp-zboss-lib: "~1.6.0"
```

#### Giải thích chi tiết từng dòng:

- **Dòng 1–4:** Giống hệt 100% với `node_zb/idf_component.yml`!
- **Tại sao cả Node (ESP32-H2) và Gateway (ESP32-C6) phải khóa cùng phiên bản `~1.6.9` và `~1.6.0`?**
  - Khi biên dịch cho Node, Component Manager tự lấy bản binary ZBOSS biên dịch sẵn cho kiến trúc chip `esp32h2`. Khi biên dịch cho Gateway, nó tự lấy bản binary ZBOSS cho chip `esp32c6`.
  - Việc giữ cả hai đầu mạng chạy **cùng một phiên bản Zigbee Stack** đảm bảo tính tương thích tuyệt đối về cơ chế bắt tay gia nhập mạng (BDB Commissioning), trao đổi khóa bảo mật (Trust Center Link Key) và truyền bản tin ZCL Custom Cluster.

---

## 4. Nhóm 3: Bảng phân vùng bộ nhớ Flash (`partitions.csv`)

### 4.1. Kiến thức nền tảng: Bộ nhớ Flash 4 MB và địa chỉ Hex `0x9000`

Trên vi điều khiển ESP32-H2 và ESP32-C6 có gắn chip nhớ **SPI Flash dung lượng 4 MB** (`4 * 1024 * 1024 = 4,194,304 bytes`). Không giống như RAM (mất sạch dữ liệu khi rút điện), **Flash giữ nguyên dữ liệu khi mất điện** — đóng vai trò giống như ổ cứng SSD của máy tính.

Trong lập trình nhúng, địa chỉ bộ nhớ luôn viết ở **hệ thập lục phân (Hexadecimal)** có tiền tố `0x` (dùng 16 chữ số `0..9` và `A..F`, trong đó `0x10 = 16`, `0x400 = 1024 bytes = 1 KB`, `0x1000 = 4096 bytes = 4 KB = 1 Sector xóa nhỏ nhất của Flash`, `0x10000 = 65536 bytes = 64 KB`).

> **Câu hỏi kinh điển của người mới học:** *"Tại sao dòng đầu tiên trong `partitions.csv` không bắt đầu từ địa chỉ `0x0000` mà lại bắt đầu từ **`0x9000`**?"*

Bởi vì **36 KB đầu tiên (`0x0000` đến `0x8FFF`)** của Flash đã được phần cứng ROM của chip ESP32-H2 / ESP32-C6 đặt chỗ cố định cho quá trình khởi động:

1. **Từ `0x0000` đến `0x7FFF` (Kích thước `0x8000` = 32 KB):** Chứa **2nd-Stage Bootloader** (`bootloader.bin`). Ngay khi cấp điện, mã ROM cứng trong chip nhảy tới `0x0000` để chạy Bootloader này.
2. **Từ `0x8000` đến `0x8FFF` (Kích thước `0x1000` = 4 KB = đúng 1 Sector Flash):** Chứa chính **Bảng phân vùng (`partition-table.bin`)** được dịch ra từ file `partitions.csv`! Bootloader đọc vùng `0x8000` để biết code ứng dụng nằm ở đâu mà nhảy vào chạy.
3. Vì `0x8000 + 0x1000 = 0x9000` (tức byte thứ 36,864 = 36 KB), nên phân vùng dữ liệu đầu tiên (`nvs`) bắt đầu khít ngay tại **`0x9000`**, không lãng phí một byte nào!

```mermaid
flowchart LR
    subgraph Flash4MB["Bản đồ bộ nhớ SPI Flash 4 MB (0x000000 .. 0x3FFFFF)"]
        direction TB
        BL["0x000000 - 0x007FFF (32 KB)<br/>2nd-Stage Bootloader"]
        PT["0x008000 - 0x008FFF (4 KB)<br/>Partition Table (partitions.csv)"]
        NVS["0x009000 - 0x00EFFF (24 KB = 0x6000)<br/>nvs (Cấu hình Node, boot_id, Wi-Fi)"]
        PHY["0x00F000 - 0x00FFFF (4 KB = 0x1000)<br/>phy_init (Hiệu chuẩn RF PHY)"]
        APP["0x010000 - ...<br/>factory (Chương trình Firmware chính)<br/>Node: 1400 KB | Gateway: 1900 KB"]
        ZBS["Ngay sau factory (16 KB)<br/>zb_storage (Khóa mạng & Bảng định tuyến Zigbee)"]
        ZBF["Ngay sau zb_storage (1 KB / 1 sector)<br/>zb_fct (Zigbee Factory Data)"]
        FREE["Phần còn lại tới 0x3FFFFF<br/>Trống dự phòng (~2 MB)"]
        BL --> PT --> NVS --> PHY --> APP --> ZBS --> ZBF --> FREE
    end
```

---

### 4.2. `firmware/node/partitions.csv` (Dòng 1–6)

Nội dung nguyên bản toàn bộ 6 dòng:

```csv
# Name,      Type, SubType, Offset,  Size,   Flags
nvs,         data, nvs,     0x9000,  0x6000,
phy_init,    data, phy,     0xf000,  0x1000,
factory,     app,  factory, 0x10000, 1400K,
zb_storage,  data, fat,     ,        16K,
zb_fct,      data, fat,     ,        1K,
```

#### Giải thích chi tiết từng dòng và từng cột:

- **Dòng 1: `# Name, Type, SubType, Offset, Size, Flags`**
  - Dấu `#` ở đầu dòng đánh dấu đây là **dòng chú thích (comment)**, công cụ `gen_esp32part.py` sẽ bỏ qua dòng này. Nó ghi tiêu đề 6 cột phân cách bằng dấu phẩy `,` (định dạng CSV - *Comma-Separated Values*):
    1. `Name`: Tên định danh phân vùng (tối đa 16 ký tự, code C dùng tên này để tìm phân vùng).
    2. `Type`: Loại phân vùng chính — chỉ có 2 loại chuẩn là `app` (chứa mã máy thực thi) hoặc `data` (chứa dữ liệu đọc/ghi).
    3. `SubType`: Phân loại chi tiết bên trong `Type` (ví dụ `factory`, `nvs`, `phy`, `fat`...).
    4. `Offset`: Địa chỉ byte bắt đầu trên chip Flash (hệ Hex).
    5. `Size`: Dung lượng của phân vùng (có thể viết bằng Hex như `0x6000`, hoặc viết số thập phân kèm hậu tố `K` = KiB = 1024 bytes, `M` = MiB).
    6. `Flags`: Cờ đặc biệt (ví dụ `encrypted` nếu mã hóa Flash; để trống sau dấu phẩy cuối nghĩa là không bật cờ nào).

- **Dòng 2: `nvs, data, nvs, 0x9000, 0x6000,`**
  - **Ý nghĩa:** Phân vùng **NVS (*Non-Volatile Storage*)** — hệ thống lưu trữ dạng Cặp Khóa–Giá trị (*Key–Value*) chịu mài mòn Flash (Wear Leveling) của ESP-IDF.
  - **Tính toán địa chỉ:** Bắt đầu tại `0x9000`, kích thước `0x6000` (`6 * 4096 = 24,576 bytes = 24 KB`, gồm 6 sector 4 KB). Địa chỉ kết thúc là `0x9000 + 0x6000 - 1 = 0xEFFF`.
  - **Dự án dùng làm gì?** Node dùng NVS để lưu bộ đếm số lần khởi động `boot_id` (mỗi lần mất điện bật lại tăng lên 1), cấu hình chu kỳ đo/gửi từ xa do Gateway gửi xuống, ngưỡng cảnh báo nhiệt độ, và bộ đệm gói tin mất mạng!

- **Dòng 3: `phy_init, data, phy, 0xf000, 0x1000,`**
  - **Ý nghĩa:** Phân vùng chứa thông số hiệu chuẩn tầng vật lý vô tuyến (**RF PHY calibration data**), giúp bộ thu phát sóng 2.4 GHz phát đúng tần số và công suất.
  - **Tính toán địa chỉ:** Nối tiếp ngay tại `0x9000 + 0x6000 = 0xF000`, kích thước `0x1000` (`4,096 bytes = 4 KB = 1 sector`), kết thúc tại `0xFFFF`.

- **Dòng 4: `factory, app, factory, 0x10000, 1400K,`**
  - **Ý nghĩa:** Phân vùng chứa **chương trình ứng dụng chính (`wsn_zigbee_node.bin`)**. Khi bật nguồn, Bootloader tìm phân vùng `app` có SubType `factory` để nạp và chạy hàm `app_main()`.
  - **Tại sao `Offset` phải đúng bằng `0x10000` (64 KB)?** Phần cứng bộ ánh xạ bộ nhớ (MMU Cache) của ESP32 yêu cầu mọi phân vùng loại `app` **bắt buộc phải căn lề chia hết cho 64 KB (`0x10000`)**! Bạn thấy sự khéo léo chưa: `0xF000 + 0x1000` của dòng trên vừa khít bằng `0x10000` mà không hở một byte trống nào!
  - **Kích thước `1400K`:** Bằng `1400 * 1024 = 1,433,600 bytes` (`0x15E000` bytes ≈ 1.37 MB), kéo dài từ `0x10000` đến `0x16DFFF`. Dung lượng này dư sức chứa toàn bộ code Node + FreeRTOS + ngăn xếp Zigbee ZBOSS (~700–850 KB).

- **Dòng 5: `zb_storage, data, fat, , 16K,`**
  - **Ý nghĩa:** Phân vùng lưu trữ bền vững của ngăn xếp **Zigbee ZBOSS** (thư viện `esp-zboss-lib` cứng tên tìm phân vùng đúng tên `"zb_storage"`!).
  - **Tại sao cột `Offset` lại để trống (`, ,`)?** Khi bỏ trống cột Offset, công cụ ESP-IDF tự động tính toán đặt phân vùng này nối tiếp ngay sau phân vùng `factory` (`0x10000 + 0x15E000 = 0x16E000`). Cách viết này cực kỳ thông minh: nếu sau này bạn tăng kích thước `factory` lên `1500K`, `zb_storage` tự động dịch xuống mà bạn không cần bấm máy tính Hex tính lại từng dòng!
  - **Dung lượng `16K` (16,384 bytes = `0x4000`, từ `0x16E000` đến `0x171FFF`):** Lưu thông tin mạng Zigbee đã gia nhập (Extended PAN ID, kênh hoạt động, Network Key AES-128, địa chỉ ngắn 16-bit NWK Address, bảng hàng xóm của Relay). Nhờ phân vùng này, khi rút nguồn Node cắm lại, Node nhớ ngay mạng cũ mà không cần bấm Permit-Join ghép nối lại từ đầu!

- **Dòng 6: `zb_fct, data, fat, , 1K,`**
  - **Ý nghĩa:** Phân vùng **Zigbee Factory Data** (`zb_fct`) do thư viện ZBOSS quy định để đọc dữ liệu sản xuất xuất xưởng (như mã cài đặt bảo mật Install Code hoặc thông tin chứng chỉ nhà máy nếu kích hoạt).
  - **Địa chỉ & Kích thước:** Tự động xếp nối tiếp tại `0x172000`, khai báo `1K` (`1024 bytes` = `0x400`). Toàn bộ bảng phân vùng của Node mới chỉ dùng hết khoảng **~1.48 MB trên tổng số 4 MB Flash**!

---

### 4.3. `firmware/gateway/partitions.csv` (Dòng 1–6)

Nội dung nguyên bản toàn bộ 6 dòng của Gateway:

```csv
# Name,      Type, SubType, Offset,  Size,   Flags
nvs,         data, nvs,     0x9000,  0x6000,
phy_init,    data, phy,     0xf000,  0x1000,
factory,     app,  factory, 0x10000, 1900K,
zb_storage,  data, fat,     ,        16K,
zb_fct,      data, fat,     ,        1K,
```

#### Giải thích chi tiết và so sánh với Node:

- **Dòng 1, 2, 3, 5, 6:** Giống hệt 100% về cấu trúc với `node/partitions.csv` (`nvs` 24 KB tại `0x9000`, `phy_init` 4 KB tại `0xF000`, `zb_storage` 16 KB, `zb_fct` 1 KB). Riêng trên Gateway, `zb_storage` còn gánh trách nhiệm cực kỳ quan trọng của **Zigbee Coordinator & Trust Center**: lưu danh sách toàn bộ các Node đã gia nhập mạng để khi Gateway mất điện khởi động lại, toàn mạng cảm biến vẫn giữ nguyên kết nối!
- **Dòng 4 (Điểm khác biệt duy nhất): `factory, app, factory, 0x10000, 1900K,`**
  - Kích thước phân vùng `factory` của Gateway được cấp **`1900K`** (`1,945,600 bytes = 0x1DB000`, kéo dài từ `0x10000` đến `0x1EAFFF`; kéo theo `zb_storage` tự động tịnh tiến xuống `0x1EC000` để căn lề hoặc `0x1EB000`), lớn hơn Node `500 KB`.
  - **Tại sao Gateway cần phân vùng App lớn hơn?** Vì chip ESP32-C6 tại Gateway phải nhúng **hai ngăn xếp giao thức vô tuyến lớn cùng lúc** vào một file `.bin`:
    1. Ngăn xếp **Zigbee Coordinator (ZBOSS + 802.15.4 MAC)**; VÀ
    2. Ngăn xếp **Wi-Fi 802.11 + WPA2/WPA3 Security + TCP/IP LwIP + ESP HTTP Client + cJSON**!
  - Nếu để mặc định `1024K` (1 MB) của ESP-IDF, trình liên kết sẽ báo lỗi tràn phân vùng Flash (`app partition is too small`). Cấp `1900K` giúp Gateway thoải mái chạy đồng thời cả hai mạng mà vẫn còn dư hơn 2 MB Flash trống trên chip 4 MB!

---

## 5. Nhóm 4: Định nghĩa menu tham số dự án (`Kconfig.projbuild`)

### 5.1. Cơ chế Kconfig biến thành hằng `#define CONFIG_...` trong C

Trong lập trình nhúng chuyên nghiệp, ta **tuyệt đối tránh viết cứng (hard-code)** các con số như mật khẩu Wi-Fi, địa chỉ IP Server, hay số thứ tự Node rải rác sâu trong các file `.c`. Thay vào đó, ESP-IDF dùng ngôn ngữ cấu hình **Kconfig** (mượn từ nhân hệ điều hành Linux Kernel).

Quy tắc hoạt động cực kỳ đơn giản mà mọi sinh viên cần nhớ:
1. Bạn định nghĩa một mục `config TÊN_THAM_SỐ` trong file `main/Kconfig.projbuild`.
2. Bạn gán giá trị cho nó trong file `sdkconfig.defaults` (hoặc qua giao diện menu `idf.py menuconfig`) với tiền tố **`CONFIG_`**: ví dụ `CONFIG_WSN_NODE_ID=3`.
3. Khi biên dịch, ESP-IDF tự động sinh ra file tiêu đề C `build/config/sdkconfig.h` chứa dòng chỉ thị tiền xử lý:
   ```c
   #define CONFIG_WSN_NODE_ID 3
   ```
4. Trong bất kỳ file `.c` nào, bạn chỉ cần `#include "sdkconfig.h"` là dùng được ngay `CONFIG_WSN_NODE_ID`! Vì đây là hằng `#define` (tiền xử lý thay thế trực tiếp con số `3` vào câu lệnh máy lúc biên dịch), nó **không tốn một byte biến RAM nào** khi chạy!

> **Quy ước đặt tên chuẩn kỹ thuật nhúng trong các file Kconfig dưới đây:**
> - Toàn bộ tên mục cấu hình viết hoa **`UPPER_SNAKE_CASE`** và bắt đầu bằng tiền tố dự án **`WSN_`** để không bao giờ trùng tên với hàng nghìn biến `CONFIG_ESP_...` hay `CONFIG_ZB_...` có sẵn của hệ thống.
> - **Hậu tố đơn vị đo lường luôn gắn rõ ở cuối tên:**
>   - `_DBM`: Đơn vị công suất phát sóng vô tuyến $dBm$ ($1\text{ mW} = 0\text{ dBm}$).
>   - `_S`: Đơn vị thời gian **giây** (*Seconds*).
>   - `_MS`: Đơn vị thời gian **mili-giây** (*Milliseconds*, $1\text{ s} = 1000\text{ ms}$).
>   - `_C100`: Nhiệt độ tính theo đơn vị **$0.01\ ^\circ\text{C}$** (tức lấy độ C nhân 100, ví dụ $35.00\ ^\circ\text{C} \rightarrow 3500$). Tại sao phải nhân 100? Vì **hệ thống Kconfig chỉ hỗ trợ kiểu số nguyên `int`, chuỗi `string`, logic `bool` chứ KHÔNG hỗ trợ số thực `float`**! Hơn nữa, dùng số nguyên nhân 100 khớp trực tiếp với kiểu `int16_t` trong gói tin Zigbee mà không cần phép nhân số thực tốn CPU.

---

### 5.2. `firmware/node/main/Kconfig.projbuild` (Dòng 1–76)

Ta sẽ đọc lần lượt từng cụm dòng liên tiếp từ dòng 1 đến dòng 76 (không bỏ sót dòng nào).

#### Cụm 1 — Mở Menu, Định danh Node, Kênh sóng và Công suất phát (Dòng 1–27):

```kconfig
menu "WSN Sensor Node Configuration (EE4552)"

    config WSN_NODE_ID
        int "Logical Node ID (1..5)"
        range 1 32
        default 1
        help
            Unique logical identifier of this sensor node in the WSN:
              - Node 1, 2: Zigbee Router (Relay + MCP9808 sensor)
              - Node 3, 4, 5: Zigbee Sleepy End Device (Leaf + MCP9808 sensor)

    config WSN_ZB_CHANNEL
        int "Primary Zigbee IEEE 802.15.4 Channel (11..26)"
        range 11 26
        default 25
        help
            Channel 25 (2475 MHz) sits between Wi-Fi channel 11 and the upper ISM band edge,
            minimizing 2.4 GHz Wi-Fi coexistence interference with the ESP32-C6 Gateway.

    config WSN_ZB_TX_POWER_DBM
        int "Zigbee Radio TX Power (dBm)"
        range -15 20
        default 8
        help
            Transmit power in dBm. Lowering to -12..-6 dBm allows benchtop demonstration
            of 2-hop Relay forwarding inside a single room (Test T3 & T6).
```

- **Dòng 1 (`menu "..."`) & Dòng 76 (`endmenu`):** Tạo một thư mục menu riêng tên `"WSN Sensor Node Configuration (EE4552)"` trong giao diện `idf.py menuconfig`, gom gọn tất cả cài đặt của đồ án vào một chỗ.
- **Dòng 3–10 (`config WSN_NODE_ID`):**
  - Sinh ra hằng số nguyên (`int`) `CONFIG_WSN_NODE_ID`.
  - `range 1 32`: Ép buộc giá trị hợp lệ chỉ từ `1` đến `32` (nếu ai gõ `0` hoặc `99`, hệ thống build sẽ báo lỗi từ chối ngay!). Mặc định `default 1`.
  - Trong dự án 5 nút: Node `1, 2` là **Zigbee Router (Relay)** vừa đo nhiệt độ vừa chuyển tiếp gói tin; Node `3, 4, 5` là **Sleepy End Device (Leaf)** chuyên đo nhiệt độ và ngủ tiết kiệm pin.
- **Dòng 12–19 (`config WSN_ZB_CHANNEL`):**
  - Sinh ra hằng số nguyên `CONFIG_WSN_ZB_CHANNEL`, giới hạn `range 11 26` (chuẩn IEEE 802.15.4 ở băng tần 2.4 GHz có đúng 16 kênh đánh số từ 11 đến 26, mỗi kênh rộng 2 MHz, cách nhau 5 MHz theo công thức $f = 2405 + 5 \times (k - 11)\text{ MHz}$).
  - **Tại sao chọn `default 25`?** Kênh 25 nằm ở tần số **$2475\text{ MHz}$**, lọt vào vùng trống phía trên kênh 11 của Wi-Fi ($2462\text{ MHz}$, biên băng thông $\approx 2473\text{ MHz}$). Vì Gateway ESP32-C6 vừa thu Zigbee vừa phát Wi-Fi 2.4 GHz trên cùng một mạch, đặt Zigbee ở kênh 25 giúp giảm thiểu tối đa nhiễu giao thoa sóng với Wi-Fi phòng thí nghiệm!
- **Dòng 20–27 (`config WSN_ZB_TX_POWER_DBM`):**
  - Sinh ra hằng số nguyên có dấu `CONFIG_WSN_ZB_TX_POWER_DBM` trong dải `-15` đến `+20` dBm, mặc định `8` dBm ($\approx 6.3\text{ mW}$).
  - **Mẹo kỹ thuật thực nghiệm rất hay (ghi trong `help`):** Sóng Zigbee ở `+8 dBm` truyền xa hàng chục mét xuyên phòng. Khi bảo vệ đồ án trên một chiếc bàn học nhỏ (1–2 mét), nếu phát mạnh `+8 dBm` thì Leaf 3 sẽ nói chuyện thẳng tới Gateway (1 chặng), khó ép nó nhảy qua Relay 1 để chứng minh mạng Mesh 2 chặng! Hạ tham số này xuống `-12..-6 dBm` giúp thu nhỏ bán kính phủ sóng còn vài chục cm ngay trên mặt bàn để biểu diễn định tuyến đa chặng (Multi-hop) cực kỳ trực quan!

#### Cụm 2 — Chu kỳ gửi/đo và Ngưỡng cảnh báo nhiệt độ mặc định (Dòng 28–55):

```kconfig
    config WSN_DEFAULT_REPORT_PERIOD_S
        int "Default Telemetry Report Period (seconds)"
        range 5 3600
        default 30
        help
            Initial Zigbee reporting period before remote reconfiguration via Gateway/Dashboard.

    config WSN_DEFAULT_SAMPLE_PERIOD_S
        int "Default MCP9808 Sampling Period (seconds)"
        range 2 600
        default 10
        help
            Initial MCP9808 temperature sampling interval.

    config WSN_DEFAULT_ALERT_HIGH_C100
        int "Default High Temperature Alert Threshold (0.01 degC)"
        range -4000 12500
        default 3500
        help
            3500 corresponds to 35.00 degC.

    config WSN_DEFAULT_ALERT_LOW_C100
        int "Default Low Temperature Alert Threshold (0.01 degC)"
        range -4000 12500
        default 1500
        help
            1500 corresponds to 15.00 degC.
```

- **Dòng 28–34 (`config WSN_DEFAULT_REPORT_PERIOD_S`):** Chu kỳ gửi bản tin Telemetry qua sóng Zigbee về Gateway lúc mới nạp code (chưa có cấu hình lưu trong NVS). Kiểu `int`, phạm vi `5..3600` giây (5 giây đến 1 giờ), mặc định `30` giây.
- **Dòng 35–41 (`config WSN_DEFAULT_SAMPLE_PERIOD_S`):** Chu kỳ đánh thức cảm biến nhiệt độ I2C **MCP9808** để đọc nhiệt độ tại chỗ. Phạm vi `2..600` giây, mặc định `10` giây. (Lưu ý: đọc cảm biến mỗi 10s tốn rất ít điện so với phát sóng radio mỗi 30s; nhưng nếu phát hiện vượt ngưỡng cảnh báo lúc 10s, Node có thể cảnh báo sớm!).
- **Dòng 42–48 (`config WSN_DEFAULT_ALERT_HIGH_C100`):** Ngưỡng cảnh báo quá nhiệt mặc định. Dải `-4000..12500` chính là dải đo vật lý của chip cảm biến MCP9808 từ **$-40.00\ ^\circ\text{C}$ đến $+125.00\ ^\circ\text{C}$**! Giá trị mặc định `3500` tương ứng **$35.00\ ^\circ\text{C}$**.
- **Dòng 49–55 (`config WSN_DEFAULT_ALERT_LOW_C100`):** Ngưỡng cảnh báo nhiệt độ thấp mặc định. Dải `-4000..12500`, mặc định `1500` tương ứng **$15.00\ ^\circ\text{C}$**.

#### Cụm 3 — Cấu hình truyền lại BEB, ACK Timeout và Giả lập cảm biến (Dòng 56–76):

```kconfig
    config WSN_MAX_APP_RETRIES
        int "Max Application-Layer Retries (Truncated BEB)"
        range 0 6
        default 3
        help
            Maximum application-level retransmissions using Truncated Binary Exponential Backoff
            when Gateway WSN_CMD_TELEMETRY_ACK is not received within ACK timeout.

    config WSN_ACK_TIMEOUT_MS
        int "Application ACK Timeout (milliseconds)"
        range 400 10000
        default 1800

    config WSN_ALLOW_MOCK_SENSOR
        bool "Synthesize demo temperature if MCP9808 is disconnected"
        default n
        help
            Enable only when testing bare ESP32-H2 devkits without MCP9808 soldered.
            Leave disabled (n) on the custom PCB so disconnected sensor raises WSN_FLAG_SENSOR_ERR.

endmenu
```

- **Dòng 56–63 (`config WSN_MAX_APP_RETRIES`):** Số lần phát lại tối đa ở tầng Ứng dụng (dùng thuật toán Truncated BEB mà ta sẽ học ở Bài 03) khi Node gửi gói Telemetry mà không nhận được gói `WSN_CMD_TELEMETRY_ACK` từ Gateway. Dải `0..6`, mặc định `3` lần.
- **Dòng 64–68 (`config WSN_ACK_TIMEOUT_MS`):** Thời gian chờ gói ACK tối đa trước khi coi là mất gói để kích hoạt phát lại. Dải `400..10000` ms, mặc định `1800` ms (1.8 giây — đủ rộng cho gói tin đi qua 2–3 chặng Relay và chờ Gateway bận đồng bộ Wi-Fi).
- **Dòng 69–75 (`config WSN_ALLOW_MOCK_SENSOR`):**
  - Kiểu **`bool`** (chỉ nhận giá trị `y` = Yes/Bật hoặc `n` = No/Tắt). Lưu ý cơ chế đặc biệt của Kconfig đối với kiểu `bool`:
    - Nếu bằng `y`: sinh ra `#define CONFIG_WSN_ALLOW_MOCK_SENSOR 1` trong `sdkconfig.h`.
    - Nếu bằng `n` (`default n`): hằng `CONFIG_WSN_ALLOW_MOCK_SENSOR` **KHÔNG được định nghĩa** trong `sdkconfig.h` (để code C kiểm tra bằng `#if CONFIG_WSN_ALLOW_MOCK_SENSOR` hoặc `#ifdef`).
  - Ý nghĩa thực tế: Mặc định tắt (`n`) để trên mạch PCB thật, nếu đứt dây I2C cảm biến MCP9808 thì Node phải bật cờ lỗi `WSN_FLAG_SENSOR_ERR` báo động trung thực lên Dashboard. Chỉ bật `y` khi sinh viên test tạm trên kit ESP32-H2 trần chưa hàn cảm biến.
- **Dòng 76 (`endmenu`):** Đóng khối menu cấu hình của Node.

---

### 5.3. `firmware/gateway/main/Kconfig.projbuild` (Dòng 1–55)

Ta đọc toàn bộ 55 dòng của file cấu hình phía Gateway theo 2 cụm liên tiếp:

#### Cụm 1 — Định danh Gateway, Kết nối Wi-Fi và Máy chủ FastAPI (Dòng 1–33):

```kconfig
menu "WSN Zigbee-WiFi Gateway Configuration (EE4552)"

    config WSN_GW_ID
        string "Gateway Identifier"
        default "GW-C6-01"

    config WSN_WIFI_SSID
        string "Wi-Fi SSID (2.4 GHz)"
        default "HUST_WSN_LAB"
        help
            2.4 GHz Wi-Fi Access Point SSID connecting the ESP32-C6 Gateway to the FastAPI server.

    config WSN_WIFI_PASSWORD
        string "Wi-Fi Password"
        default "12345678"

    config WSN_SERVER_SYNC_URL
        string "FastAPI Server Sync Endpoint URL"
        default "http://192.168.1.100:8000/api/v1/gateway/sync"
        help
            Full HTTP URL of FastAPI POST /api/v1/gateway/sync endpoint.

    config WSN_GATEWAY_API_KEY
        string "Gateway API Key (X-Gateway-Key header)"
        default "wsn-zigbee-gw-secret-key-2026"
        help
            Must match GATEWAY_API_KEY in server/.env.

    config WSN_GW_SYNC_PERIOD_MS
        int "Periodic HTTP Sync Interval (ms)"
        range 1000 60000
        default 5000
```

- **Dòng 1:** Mở menu cấu hình của Gateway.
- **Dòng 3–5 (`config WSN_GW_ID`):** Kiểu **`string`** (chuỗi ký tự). Khi xuất ra `sdkconfig.h`, Kconfig tự bọc dấu ngoặc kép C: `#define CONFIG_WSN_GW_ID "GW-C6-01"`. Chuỗi này nằm trong bộ nhớ Flash chỉ đọc (`.rodata`), được đính kèm vào gói JSON gửi lên Backend để phân biệt nếu hệ thống có nhiều Gateway.
- **Dòng 7–15 (`WSN_WIFI_SSID` & `WSN_WIFI_PASSWORD`):** Tên mạng Wi-Fi 2.4 GHz (`"HUST_WSN_LAB"`) và mật khẩu (`"12345678"`) để ESP32-C6 kết nối vào mạng LAN chứa máy chủ.
- **Dòng 17–21 (`WSN_SERVER_SYNC_URL`):** Đường dẫn URL đầy đủ của API đồng bộ trên Backend FastAPI (`"http://192.168.1.100:8000/api/v1/gateway/sync"`).
- **Dòng 23–27 (`WSN_GATEWAY_API_KEY`):** Khóa bí mật xác thực (`"wsn-zigbee-gw-secret-key-2026"`). Gateway đính chuỗi này vào HTTP Header `X-Gateway-Key` trong mỗi request POST; nếu không khớp với biến `GATEWAY_API_KEY` trong `server/.env`, Backend sẽ chặn ngay với lỗi `401/403` để chống kẻ lạ bơm dữ liệu giả vào hệ thống!
- **Dòng 29–33 (`WSN_GW_SYNC_PERIOD_MS`):** Chu kỳ Gateway gom toàn bộ bản tin Zigbee mới nhận được để đẩy một lần (batch sync) lên Server qua HTTP. Kiểu `int`, phạm vi `1000..60000` ms (1–60 giây), mặc định `5000` ms (5 giây).

#### Cụm 2 — Cấu hình Zigbee Coordinator, Cửa sổ Mở mạng và Nút bấm BOOT (Dòng 34–55):

```kconfig
    config WSN_ZB_CHANNEL
        int "Zigbee Coordinator Primary Channel (11..26)"
        range 11 26
        default 25
        help
            Channel 25 (2475 MHz) minimizes Wi-Fi 2.4 GHz channel 1/6/11 interference.

    config WSN_ZB_TX_POWER_DBM
        int "Zigbee Coordinator TX Power (dBm)"
        range -15 20
        default 10

    config WSN_BOOT_PERMIT_JOIN_S
        int "Initial Permit-Join Window on Boot (seconds)"
        range 0 254
        default 180

    config WSN_GW_BTN_GPIO
        int "BOOT Button GPIO on ESP32-C6 DevKit (short=open join 180s, 4s=factory reset)"
        default 9

endmenu
```

- **Dòng 34–39 (`WSN_ZB_CHANNEL`):** Kênh sóng Zigbee mà Coordinator lập mạng, mặc định kênh `25` ($2475\text{ MHz}$) khớp với các Node.
- **Dòng 41–44 (`WSN_ZB_TX_POWER_DBM`):** Công suất phát Zigbee của Coordinator, mặc định `10` dBm ($\approx 10\text{ mW}$, nhỉnh hơn Node một chút vì Gateway cắm nguồn USB cố định không lo tốn pin).
- **Dòng 46–49 (`WSN_BOOT_PERMIT_JOIN_S`):**
  - Thời gian mở cửa cho phép Node mới gia nhập mạng (*Permit-Join*) ngay sau khi Gateway khởi động, mặc định `180` giây (3 phút).
  - **Tại sao `range` lại kết thúc ở `254` mà không phải `255`?** Trong đặc tả Zigbee (trường 1 byte `PermitDuration` `0..255`), giá trị `0x00` là đóng mạng ngay, `1..254` là số giây mở mạng có thời hạn, còn giá trị `255` (`0xFF`) mang ý nghĩa đặc biệt là "mở mạng vĩnh viễn" ở chuẩn Zigbee cũ — điều mà chuẩn bảo mật **Zigbee 3.0 BDB cấm** (mạng phải tự động khóa cửa sau tối đa 254 giây để kẻ tấn công không thể lén ghép thiết bị lạ vào mạng!).
- **Dòng 51–53 (`WSN_GW_BTN_GPIO`):** Chân GPIO nối với nút bấm vật lý `BOOT` trên bo mạch ESP32-C6 DevKit. Trên họ chip RISC-V của Espressif (ESP32-C3/C6/H2), chân Strapping/BOOT luôn là **GPIO 9** (khác với ESP32 đời cũ là GPIO 0). Nhấn nhả nhanh nút này sẽ mở lại Permit-Join 180s; nhấn giữ 4 giây sẽ xóa trắng mạng Zigbee (Factory Reset).
- **Dòng 55 (`endmenu`):** Kết thúc menu cấu hình Gateway.

---

## 6. Nhóm 5: Cấu hình `sdkconfig.defaults` và Đa hồ sơ `profiles/*.defaults`

### 6.1. Cơ chế chồng lớp (Overlay) tạo 5 Node từ 1 mã nguồn duy nhất

Hệ thống cảm biến của chúng ta có **5 mạch Node ESP32-H2** với 2 vai trò hoàn toàn trái ngược nhau:
- **Node 1 & Node 2 (`relay1`, `relay2`):** Đóng vai trò **Zigbee Router (Relay)**. Chúng phải thức 100% thời gian, không bao giờ tắt bộ thu sóng radio để sẵn sàng hứng gói tin từ các nút ở xa chuyển tiếp về Gateway.
- **Node 3, Node 4 & Node 5 (`leaf3`, `leaf4`, `leaf5`):** Đóng vai trò **Sleepy End Device (Leaf)**. Giữa các lần đọc cảm biến và gửi tin, chúng tắt cả radio lẫn Flash để chìm vào giấc ngủ **Light Sleep** chỉ tiêu thụ vài chục micro-ampe ($\mu\text{A}$).

Làm sao không phải tách thành 5 thư mục code copy-paste (cực kỳ ác mộng khi sửa lỗi)? Dự án dùng cơ chế **Chồng lớp cấu hình (`SDKCONFIG_DEFAULTS` Overlay)** của ESP-IDF:

```mermaid
flowchart LR
    BASE["firmware/node/sdkconfig.defaults<br/>(Nền chung: Chip esp32h2, Flash 4MB,<br/>partitions.csv, Zigbee ON, PM ON)"]
    P_R1["profiles/relay1.defaults<br/>(Ghi đè: ZCZR=y, NODE_ID=1,<br/>PM_ENABLE=n, SLEEP_ENABLE=n)"]
    P_L3["profiles/leaf3.defaults<br/>(Ghi đè: ZED=y, NODE_ID=3,<br/>TX=5dBm, PM_ENABLE=y)"]

    BASE -->|"Nạp trước, sau đó đè relay1"| B_R1["build_relay1/sdkconfig<br/>-> Firmware Router #1"]
    BASE -->|"Nạp trước, sau đó đè leaf3"| B_L3["build_leaf3/sdkconfig<br/>-> Firmware Sleepy Leaf #3"]
```

Khi truyền chuỗi `"sdkconfig.defaults;profiles/relay1.defaults"`, ESP-IDF đọc file bên trái trước, sau đó đọc file bên phải: **bất kỳ dòng nào trùng tên sẽ lấy giá trị của file bên phải ghi đè lên!**

---

### 6.2. `firmware/node/sdkconfig.defaults` (Dòng 1–23)

Nội dung nguyên bản toàn bộ 23 dòng của file nền dùng chung cho mọi Node:

```ini
CONFIG_IDF_TARGET="esp32h2"
CONFIG_ESPTOOLPY_FLASHSIZE_4MB=y

# Custom Partition Table with zb_storage & zb_fct
CONFIG_PARTITION_TABLE_CUSTOM=y
CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="partitions.csv"

# Zigbee Core (default profile = Leaf End Device; overridden by profiles/relay*.defaults for Relays)
CONFIG_ZB_ENABLED=y

# FreeRTOS 1000 Hz tick for accurate timing & tickless light sleep
CONFIG_FREERTOS_HZ=1000

# Power Management support (activated at runtime for Leaf ZED role)
CONFIG_PM_ENABLE=y
CONFIG_FREERTOS_USE_TICKLESS_IDLE=y
CONFIG_PM_POWER_DOWN_PERIPHERAL_IN_LIGHT_SLEEP=y
CONFIG_IEEE802154_SLEEP_ENABLE=y
CONFIG_ESP_SLEEP_POWER_DOWN_FLASH=y
CONFIG_ESP_PHY_MAC_BB_PD=y

# Keep USB Serial/JTAG & UART0 console usable
CONFIG_LOG_DEFAULT_LEVEL_INFO=y
```

#### Giải thích chi tiết từng dòng:

- **Dòng 1 (`CONFIG_IDF_TARGET="esp32h2"`):** Chỉ định chip đích là **ESP32-H2** (vi điều khiển RISC-V chuyên dụng cho IEEE 802.15.4 Zigbee/Thread + BLE, không có Wi-Fi nên tiêu thụ điện năng rất thấp).
- **Dòng 2 (`CONFIG_ESPTOOLPY_FLASHSIZE_4MB=y`):** Khai báo với công cụ nạp `esptool.py` rằng module phần cứng (`ESP32-H2-MINI-1-H4S`) có dung lượng Flash **4 MB** (chứ không phải mặc định 2 MB).
- **Dòng 3–6 (Bảng phân vùng tùy chỉnh):**
  - `CONFIG_PARTITION_TABLE_CUSTOM=y`: Báo cho ESP-IDF không dùng bảng phân vùng mặc định (vì bảng mặc định không có `zb_storage` và `zb_fct`).
  - `CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="partitions.csv"`: Trỏ tới file `partitions.csv` mà ta đã mổ xẻ ở Mục 4.2.
- **Dòng 8–9 (`CONFIG_ZB_ENABLED=y`):** Kích hoạt ngăn xếp Zigbee trong ESP-IDF.
- **Dòng 11–12 (`CONFIG_FREERTOS_HZ=1000`):**
  - Mặc định FreeRTOS trong ESP-IDF đặt tần số nhịp hệ điều hành là `100 Hz` (1 tick = 10 ms).
  - Đặt lên **`1000 Hz`** nghĩa là **1 tick đúng bằng 1 ms**, giúp các phép chờ backoff vài chục mili-giây và cơ chế tính thời gian ngủ **Tickless Idle** đạt độ chính xác tới từng mili-giây!
- **Dòng 14–20 (Tổ hợp 6 cờ Quản lý năng lượng & Light Sleep tự động cho ESP32-H2):**
  1. `CONFIG_PM_ENABLE=y`: Bật bộ quản lý năng lượng trung tâm (*ESP Power Management*).
  2. `CONFIG_FREERTOS_USE_TICKLESS_IDLE=y`: Khi tất cả các Task FreeRTOS đều đang chờ (`vTaskDelay` hoặc chờ sự kiện), thay vì đánh thức CPU dậy 1000 lần mỗi giây chỉ để đếm nhịp tick, hệ thống tắt ngắt tick và đưa CPU vào chế độ **Automatic Light Sleep** suốt quãng thời gian rảnh rồi tự thức dậy đúng hẹn!
  3. `CONFIG_PM_POWER_DOWN_PERIPHERAL_IN_LIGHT_SLEEP=y`: Cắt nguồn các khối ngoại vi số không sử dụng trong khi ngủ Light Sleep (vẫn bảo toàn trạng thái thanh ghi nhờ phần cứng Retention DMA).
  4. `CONFIG_IEEE802154_SLEEP_ENABLE=y`: Cho phép khối phần cứng vô tuyến IEEE 802.15.4 tắt nguồn thu phát giữa các chu kỳ Zigbee Data Poll.
  5. `CONFIG_ESP_SLEEP_POWER_DOWN_FLASH=y`: Ngắt nguồn cả chip nhớ SPI Flash khi chip đang ngủ Light Sleep để giảm dòng rò xuống mức tối thiểu.
  6. `CONFIG_ESP_PHY_MAC_BB_PD=y`: Cho phép tắt nguồn (*Power Down - PD*) tầng vật lý (PHY), tầng MAC và khối băng gốc (Baseband - BB) vô tuyến trong lúc ngủ, lưu cấu hình vào RAM Retention để bật dậy phát sóng lại ngay trong vài mili-giây.
- **Dòng 22–23 (`CONFIG_LOG_DEFAULT_LEVEL_INFO=y`):** Giữ mức in nhật ký gỡ lỗi (`ESP_LOGI`, `ESP_LOGW`, `ESP_LOGE`) qua cổng USB Serial/JTAG hoặc UART0 để sinh viên theo dõi trực tiếp hoạt động của Node trên màn hình máy tính.

---

### 6.3. Hồ sơ Router chuyển tiếp: `relay1.defaults` và `relay2.defaults` (Dòng 1–10)

#### File `firmware/node/profiles/relay1.defaults` (Toàn bộ Dòng 1–10):

```ini
# Profile: Node 1 - Relay Router #1 (ESP32-H2-MINI-1-H4S + MCP9808)
CONFIG_ZB_ZCZR=y
CONFIG_WSN_NODE_ID=1
CONFIG_WSN_ZB_CHANNEL=25
CONFIG_WSN_ZB_TX_POWER_DBM=8
CONFIG_WSN_DEFAULT_REPORT_PERIOD_S=30
CONFIG_WSN_DEFAULT_SAMPLE_PERIOD_S=10
# Relay must keep radio RX always active to forward multi-hop packets
CONFIG_PM_ENABLE=n
CONFIG_IEEE802154_SLEEP_ENABLE=n
```

#### File `firmware/node/profiles/relay2.defaults` (Toàn bộ Dòng 1–10):

```ini
# Profile: Node 2 - Relay Router #2 (ESP32-H2-MINI-1-H4S + MCP9808)
CONFIG_ZB_ZCZR=y
CONFIG_WSN_NODE_ID=2
CONFIG_WSN_ZB_CHANNEL=25
CONFIG_WSN_ZB_TX_POWER_DBM=8
CONFIG_WSN_DEFAULT_REPORT_PERIOD_S=30
CONFIG_WSN_DEFAULT_SAMPLE_PERIOD_S=10
# Relay must keep radio RX always active to forward multi-hop packets
CONFIG_PM_ENABLE=n
CONFIG_IEEE802154_SLEEP_ENABLE=n
```

#### Giải thích chi tiết từng dòng (cả 2 file chỉ khác nhau đúng Dòng 1 chú thích và Dòng 3 `WSN_NODE_ID`):

- **Dòng 1:** Chú thích mô tả hồ sơ phần cứng (Node 1 là Relay Router #1, Node 2 là Relay Router #2).
- **Dòng 2 (`CONFIG_ZB_ZCZR=y`):** Cờ của thư viện `esp-zigbee-lib` chọn liên kết bản thư viện ZBOSS đầy đủ tính năng định tuyến **ZCZR** (*Zigbee Coordinator / Zigbee Router*). Bản thư viện này có bảng định tuyến Mesh (Routing Table), bảng hàng xóm (Neighbor Table) và khả năng lưu giữ gói tin tạm thời (Indirect Transmission) cho các nút con đang ngủ!
- **Dòng 3 (`CONFIG_WSN_NODE_ID=1` ở `relay1`, và `=2` ở `relay2`):** Gán ID logic duy nhất `1` và `2`.
- **Dòng 4 (`CONFIG_WSN_ZB_CHANNEL=25`):** Hoạt động trên kênh 25 (2475 MHz).
- **Dòng 5 (`CONFIG_WSN_ZB_TX_POWER_DBM=8`):** Relay phát với công suất khỏe `+8 dBm` để phủ sóng rộng làm cầu nối vững chắc về Gateway.
- **Dòng 6–7:** Chu kỳ báo cáo mặc định `30` giây, chu kỳ lấy mẫu cảm biến `10` giây.
- **Dòng 8–10 (`CONFIG_PM_ENABLE=n` và `CONFIG_IEEE802154_SLEEP_ENABLE=n`):**
  - **Cực kỳ quan trọng:** Ghi đè giá trị `=y` trong `sdkconfig.defaults` thành **`=n` (Tắt ngủ)**!
  - **Tại sao?** Trong mạng Zigbee, các nút lá (Leaf) có thể thức dậy bất cứ lúc nào để gửi dữ liệu cho Router cha. Do đó, một Zigbee Router (`rx_on_when_idle = true`) **bắt buộc phải mở mắt lắng nghe sóng vô tuyến 24/24**! Nếu Router tự ý tắt radio đi ngủ, mọi gói tin từ các nút con gửi tới sẽ bị rơi mất hoàn toàn.

---

### 6.4. Hồ sơ Nút lá ngủ sâu: `leaf3.defaults`, `leaf4.defaults`, `leaf5.defaults` (Dòng 1–10)

#### File `firmware/node/profiles/leaf3.defaults` (Toàn bộ Dòng 1–10):

```ini
# Profile: Node 3 - Leaf Sleepy End Device #1 (ESP32-H2-MINI-1-H4S + MCP9808)
CONFIG_ZB_ZED=y
CONFIG_WSN_NODE_ID=3
CONFIG_WSN_ZB_CHANNEL=25
CONFIG_WSN_ZB_TX_POWER_DBM=5
CONFIG_WSN_DEFAULT_REPORT_PERIOD_S=30
CONFIG_WSN_DEFAULT_SAMPLE_PERIOD_S=10
CONFIG_PM_ENABLE=y
CONFIG_FREERTOS_USE_TICKLESS_IDLE=y
CONFIG_IEEE802154_SLEEP_ENABLE=y
```

#### File `firmware/node/profiles/leaf4.defaults` (Toàn bộ Dòng 1–10):

```ini
# Profile: Node 4 - Leaf Sleepy End Device #2 (ESP32-H2-MINI-1-H4S + MCP9808)
CONFIG_ZB_ZED=y
CONFIG_WSN_NODE_ID=4
CONFIG_WSN_ZB_CHANNEL=25
CONFIG_WSN_ZB_TX_POWER_DBM=5
CONFIG_WSN_DEFAULT_REPORT_PERIOD_S=30
CONFIG_WSN_DEFAULT_SAMPLE_PERIOD_S=10
CONFIG_PM_ENABLE=y
CONFIG_FREERTOS_USE_TICKLESS_IDLE=y
CONFIG_IEEE802154_SLEEP_ENABLE=y
```

#### File `firmware/node/profiles/leaf5.defaults` (Toàn bộ Dòng 1–10):

```ini
# Profile: Node 5 - Leaf Sleepy End Device #3 (ESP32-H2-MINI-1-H4S + MCP9808)
CONFIG_ZB_ZED=y
CONFIG_WSN_NODE_ID=5
CONFIG_WSN_ZB_CHANNEL=25
CONFIG_WSN_ZB_TX_POWER_DBM=5
CONFIG_WSN_DEFAULT_REPORT_PERIOD_S=30
CONFIG_WSN_DEFAULT_SAMPLE_PERIOD_S=10
CONFIG_PM_ENABLE=y
CONFIG_FREERTOS_USE_TICKLESS_IDLE=y
CONFIG_IEEE802154_SLEEP_ENABLE=y
```

#### Giải thích chi tiết từng dòng (3 file chỉ khác nhau chú thích Dòng 1 và `CONFIG_WSN_NODE_ID` = `3`, `4`, `5` ở Dòng 3):

- **Dòng 2 (`CONFIG_ZB_ZED=y`):** Chọn liên kết bản thư viện ZBOSS rút gọn **ZED (*Zigbee End Device*)** thay cho `ZCZR`. Bản ZED bỏ toàn bộ code định tuyến chuyển tiếp, vừa nhẹ Flash/RAM vừa hỗ trợ cơ chế **Sleepy End Device** (ngủ tắt radio và chỉ định kỳ gửi gói *MAC Data Request* ngắn hỏi nút cha xem có thư nhắn nào của Gateway gửi xuống không).
- **Dòng 3:** Gán `CONFIG_WSN_NODE_ID` lần lượt là `3`, `4`, `5`.
- **Dòng 4:** Kênh sóng Zigbee `25`.
- **Dòng 5 (`CONFIG_WSN_ZB_TX_POWER_DBM=5`):** Công suất phát vừa phải `+5 dBm` ($\approx 3.16\text{ mW}$), vừa tiết kiệm dòng phóng đỉnh của pin vừa khuyến khích các nút Leaf ở xa kết nối qua Relay (`+8 dBm`) thay vì cố với trực tiếp tới Gateway với tín hiệu yếu.
- **Dòng 6–7:** Chu kỳ báo cáo `30` giây, chu kỳ lấy mẫu `10` giây.
- **Dòng 8–10 (`CONFIG_PM_ENABLE=y`, `CONFIG_FREERTOS_USE_TICKLESS_IDLE=y`, `CONFIG_IEEE802154_SLEEP_ENABLE=y`):** Khẳng định tường minh kích hoạt trọn bộ quản lý năng lượng + Tickless Light Sleep + tắt radio 802.15.4 khi nhàn rỗi cho các nút lá chạy pin.

---

### 6.5. `firmware/gateway/sdkconfig.defaults` (Dòng 1–19)

Nội dung nguyên bản toàn bộ 19 dòng của cấu hình mặc định phía Gateway:

```ini
CONFIG_IDF_TARGET="esp32c6"
CONFIG_ESPTOOLPY_FLASHSIZE_4MB=y

# Custom Partition Table with zb_storage & zb_fct
CONFIG_PARTITION_TABLE_CUSTOM=y
CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="partitions.csv"

# Zigbee Coordinator + Native 802.15.4 Radio
CONFIG_ZB_ENABLED=y
CONFIG_ZB_ZCZR=y
CONFIG_ZB_RADIO_NATIVE=y

# Single-Antenna ESP32-C6 Wi-Fi + IEEE 802.15.4 Time-Division RF Coexistence
CONFIG_ESP_COEX_SW_COEXIST_ENABLE=y

# System & Network tuning
CONFIG_ESP_SYSTEM_EVENT_TASK_STACK_SIZE=4096
CONFIG_FREERTOS_HZ=1000
CONFIG_LOG_DEFAULT_LEVEL_INFO=y
```

#### Giải thích chi tiết từng dòng:

- **Dòng 1 (`CONFIG_IDF_TARGET="esp32c6"`):** Chỉ định vi điều khiển đích là **ESP32-C6**. Tại sao Gateway phải dùng ESP32-C6 còn Node dùng ESP32-H2? Vì ESP32-H2 không có Wi-Fi, trong khi **ESP32-C6 tích hợp cả Wi-Fi 6 (802.11ax/b/g/n) LẪN IEEE 802.15.4 (Zigbee/Thread) trên một con chip duy nhất** — giúp xây dựng Gateway chỉ bằng 1 chip thay vì phải ghép 2 chip nối dây UART như kiến trúc cũ!
- **Dòng 2–6:** Cấu hình Flash 4 MB và bảng phân vùng tùy chỉnh `partitions.csv` (bản `1900K` cho `factory`).
- **Dòng 8–11 (Nhóm cấu hình Zigbee Coordinator):**
  - `CONFIG_ZB_ENABLED=y`: Bật Zigbee SDK.
  - `CONFIG_ZB_ZCZR=y`: Nạp thư viện ZBOSS đầy đủ (`Coordinator / Router`).
  - `CONFIG_ZB_RADIO_NATIVE=y`: Khai báo sử dụng **khối thu phát sóng 802.15.4 nội tại (Native Radio)** nằm ngay bên trong chip ESP32-C6 (phân biệt với chế độ *Host + RCP* nơi chip chính không có 802.15.4 phải điều khiển một chip phụ qua dây SPI/UART).
- **Dòng 13–14 (`CONFIG_ESP_COEX_SW_COEXIST_ENABLE=y`) — Trái tim của Gateway 1 ăng-ten:**
  - Trên bo mạch ESP32-C6 chỉ có **một ăng-ten 2.4 GHz duy nhất**, nhưng cả bộ điều khiển Wi-Fi và bộ điều khiển Zigbee 802.15.4 đều muốn dùng ăng-ten đó cùng lúc!
  - Nếu không bật cờ này, khi Wi-Fi đang truyền HTTP POST lên Server, nó sẽ chiếm cứng bộ thu phát RF làm rớt toàn bộ gói tin Zigbee từ các Node gửi về (hoặc ngược lại làm đứt kết nối Wi-Fi).
  - Bật `CONFIG_ESP_COEX_SW_COEXIST_ENABLE=y` kích hoạt **Bộ trọng tài phân chia thời gian bằng phần mềm (Software RF Coexistence Arbiter)** của Espressif: tự động cấp quyền ưu tiên luân phiên theo từng mili-giây giữa Wi-Fi (nhận Beacon, gửi gói TCP) và Zigbee (nhận Telemetry, phát ACK) trên cùng một ăng-ten một cách mượt mà!
- **Dòng 16–19 (Tinh chỉnh Hệ thống):**
  - `CONFIG_ESP_SYSTEM_EVENT_TASK_STACK_SIZE=4096`: Tăng kích thước vùng nhớ Stack của Task xử lý sự kiện hệ thống (`sys_evt`, nơi chạy các hàm callback sự kiện Wi-Fi kết nối/mất mạng/nhận IP) lên **4096 bytes** (mặc định thường chỉ 2304 bytes dễ bị lỗi tràn bộ nhớ *Stack Overflow* khi xử lý đồng thời sự kiện Wi-Fi và đánh thức đồng bộ).
  - `CONFIG_FREERTOS_HZ=1000`: Nhịp hệ điều hành 1 ms/tick.
  - `CONFIG_LOG_DEFAULT_LEVEL_INFO=y`: Bật log mức `INFO`.

---

## 7. Nhóm 6: Kịch bản tự động hóa Build & Nạp firmware (`build_all.bat` & `build_all.ps1`)

Nếu gõ lệnh thủ công bằng tay trên Terminal để biên dịch 6 bản firmware khác nhau, mỗi lần bạn phải gõ một dòng lệnh dài hàng trăm ký tự kèm `-B build_relay1 -DIDF_TARGET=esp32h2 -DSDKCONFIG_DEFAULTS="..."`, rất dễ gõ nhầm làm ghi đè cấu hình của Node này sang Node kia!

Do đó, dự án cung cấp cặp kịch bản tự động hóa 1-dòng-lệnh trên Windows:
1. **`build_all.bat`**: Tấm vỏ bọc nhẹ bằng Windows Batch để người dùng gõ trực tiếp trong `cmd.exe` hoặc nhấp đúp mà không bị Windows chặn quyền chạy PowerShell.
2. **`build_all.ps1`**: Kịch bản PowerShell chính thực hiện kiểm tra tham số, nạp môi trường ESP-IDF, tách riêng thư mục build cho từng thiết bị và giới hạn RAM biên dịch an toàn.

---

### 7.1. `firmware/build_all.bat` (Dòng 1–20)

Nội dung nguyên bản toàn bộ 20 dòng:

```bat
@echo off
REM Wrapper bypasses Windows PowerShell Restricted ExecutionPolicy
REM Usage:
REM   build_all.bat                  (builds gateway + relay1 + leaf3)
REM   build_all.bat relay1           (builds Node 1 Relay)
REM   build_all.bat leaf3 flash COM5 (flashes Node 3 Leaf to COM5)

set TARGET=%1
if "%TARGET%"=="" set TARGET=all

set ACTION=%2
if "%ACTION%"=="" set ACTION=build

set PORT=%3

if "%PORT%"=="" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_all.ps1" -Target %TARGET% -Action %ACTION%
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_all.ps1" -Target %TARGET% -Action %ACTION% -Port %PORT%
)
```

#### Giải thích chi tiết từng dòng lệnh Windows Batch:

- **Dòng 1 (`@echo off`):** Mặc định `cmd.exe` sẽ in lại từng dòng code của file `.bat` ra màn hình trước khi chạy nó (gây rối mắt). Lệnh `echo off` tắt việc in lặp đó, còn dấu `@` ở đầu ngăn không cho in chính chữ `echo off` ra màn hình.
- **Dòng 2–6 (`REM ...`):** `REM` (viết tắt của *Remark*) là câu lệnh chú thích trong Batch, giải thích lý do tồn tại của file wrapper và 3 ví dụ cách gõ lệnh.
- **Dòng 8–9 (`set TARGET=%1` và `if "%TARGET%"=="" set TARGET=all`):**
  - Trong Batch, `%1`, `%2`, `%3` là các **tham số vị trí** người dùng gõ sau tên file (ví dụ gõ `build_all.bat leaf3 flash COM5` thì `%1` là `leaf3`, `%2` là `flash`, `%3` là `COM5`).
  - `set TARGET=%1`: Tạo biến môi trường cục bộ tên `TARGET` nhận giá trị của tham số thứ nhất.
  - `if "%TARGET%"=="" set TARGET=all`: Nếu người dùng chỉ gõ `build_all.bat` không kèm tham số nào (`%1` rỗng, nên `"%TARGET%"` thành `""`), tự động gán giá trị mặc định `TARGET=all`. (Bọc ngoặc kép hai vế `"..."==""` là quy tắc bắt buộc trong Batch vì nếu biến rỗng mà viết `if %TARGET%==` sẽ bị lỗi cú pháp!).
- **Dòng 11–12 (`set ACTION=%2` và `if "%ACTION%"=="" set ACTION=build`):** Lấy tham số thứ hai làm hành động (`build`, `flash`, `monitor`, `flash-monitor`); nếu bỏ trống thì mặc định là `build` (chỉ biên dịch, không nạp).
- **Dòng 14 (`set PORT=%3`):** Lấy tham số thứ ba làm cổng nối tiếp USB (ví dụ `COM5`).
- **Dòng 16–20 (Khối `if "%PORT%"=="" (...) else (...)`):**
  - Gọi trình thông dịch `powershell` với 3 cờ cực kỳ hữu ích:
    1. `-NoProfile`: Không nạp file cấu hình cá nhân của người dùng để khởi động PowerShell nhanh tức thì và không bị xung đột môi trường.
    2. `-ExecutionPolicy Bypass`: Mặc định Windows khóa không cho chạy file `.ps1` (chính sách `Restricted`). Cờ `Bypass` mở quyền chạy hợp lệ **chỉ cho riêng lần gọi file này** mà không làm thay đổi cài đặt bảo mật của máy tính!
    3. `-File "%~dp0build_all.ps1"`: Biến đặc biệt **`%~dp0`** trong Batch tách lấy **Ổ đĩa (`d` = Drive) + Đường dẫn thư mục (`p` = Path) của chính file `.bat` số `0`** (có sẵn dấu `\` ở cuối, ví dụ `c:\Users\DELL\Downloads\New folder (2)\wsn-zigbee-temp\firmware\`). Nhờ `%~dp0` và cặp ngoặc kép bao ngoài, dù bạn đang đứng ở thư mục nào trên máy tính để gọi `build_all.bat`, nó vẫn luôn tìm đúng file `build_all.ps1` nằm cạnh nó!
  - Nếu không truyền `PORT`, gọi không có `-Port`; nếu có truyền `PORT`, nối thêm `-Port %PORT%`.

---

### 7.2. `firmware/build_all.ps1` (Dòng 1–87)

Ta chia file PowerShell 87 dòng này thành 4 cụm liên tiếp từ dòng 1 đến dòng 87 để mổ xẻ từng câu lệnh.

#### Cụm 1 — Tài liệu hướng dẫn & Khai báo tham số đầu vào có kiểm tra hợp lệ (Dòng 1–29):

```powershell
<#
.SYNOPSIS
    Build hoặc nạp (flash) firmware ESP-IDF cho toàn bộ hệ thống WSN Zigbee (EE4552):
      - gateway : ESP32-C6 (Zigbee Coordinator + Wi-Fi HTTP Client)
      - relay1  : ESP32-H2-MINI-1-H4S + MCP9808 (Node 1 - Zigbee Router)
      - relay2  : ESP32-H2-MINI-1-H4S + MCP9808 (Node 2 - Zigbee Router)
      - leaf3   : ESP32-H2-MINI-1-H4S + MCP9808 (Node 3 - Sleepy End Device)
      - leaf4   : ESP32-H2-MINI-1-H4S + MCP9808 (Node 4 - Sleepy End Device)
      - leaf5   : ESP32-H2-MINI-1-H4S + MCP9808 (Node 5 - Sleepy End Device)
      - all     : Build kiểm tra cả gateway + relay1 + leaf3

.EXAMPLE
    .\build_all.ps1 -Target relay1
    .\build_all.ps1 -Target leaf3 -Port COM5 -Action flash
    .\build_all.ps1 -Target gateway -Port COM6 -Action flash-monitor
#>
param(
    [ValidateSet("all", "gateway", "relay1", "relay2", "leaf3", "leaf4", "leaf5")]
    [string]$Target = "all",

    [ValidateSet("build", "flash", "monitor", "flash-monitor")]
    [string]$Action = "build",

    [string]$Port = ""
)

$ErrorActionPreference = "Stop"
$FwRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
```

- **Dòng 1–16 (`<# ... #>`):** Chú thích nhiều dòng chuẩn *Comment-Based Help* của PowerShell. Nếu bạn gõ `Get-Help .\build_all.ps1`, PowerShell tự động đọc `.SYNOPSIS` và `.EXAMPLE` để hiển thị trang hướng dẫn sử dụng chuyên nghiệp.
- **Dòng 17–25 (`param(...)`):** Khai báo 3 tham số đầu vào của script (trong PowerShell, mọi tên biến đều bắt đầu bằng ký hiệu đô-la `$`):
  - **`[ValidateSet(...)]`**: Bộ gác cổng kiểm tra giá trị hợp lệ tự động! Nếu sinh viên gõ sai chính tả như `-Target leaf9` hay `-Action burn`, PowerShell chặn ngay lập tức và in ra danh sách các từ khóa đúng (`all, gateway, relay1, ...`).
  - **`[string]$Target = "all"`**: Kiểu chuỗi ký tự, mặc định là `"all"`.
  - **`[string]$Action = "build"`**: Kiểu chuỗi ký tự, mặc định là `"build"`.
  - **`[string]$Port = ""`**: Cổng COM nạp mạch, mặc định chuỗi rỗng `""`.
- **Dòng 27 (`$ErrorActionPreference = "Stop"`):** Biến hệ thống của PowerShell. Mặc định PowerShell gặp lỗi vẫn cố chạy tiếp các dòng sau (`Continue`); đặt thành `"Stop"` buộc script dừng ngay lập tức khi có bất kỳ lệnh PowerShell nào gặp lỗi.
- **Dòng 28 (`$FwRoot = Split-Path -Parent $MyInvocation.MyCommand.Path`):**
  - `$MyInvocation.MyCommand.Path` lấy đường dẫn đầy đủ tới chính file `build_all.ps1`.
  - `Split-Path -Parent` cắt bỏ tên file ở cuối, giữ lại đường dẫn thư mục cha (`.../wsn-zigbee-temp/firmware`) lưu vào biến `$FwRoot`.
- **Dòng 29:** *(Dòng trống).*

#### Cụm 2 — Hàm cốt lõi `Invoke-IdfTarget`: Xử lý tham số và hai kỹ thuật chống lỗi thực tế trên Windows (Dòng 30–70):

```powershell
function Invoke-IdfTarget {
    param([string]$ProjDir, [string]$BuildDir, [string]$DefaultsFiles, [string]$IdfTarget)

    $portArg = ""
    if ($Port -ne "") { $portArg = "-p $Port" }

    $actCmd = "build"
    $useLowMemNinja = $false
    if ($Action -eq "build") { $useLowMemNinja = $true }
    elseif ($Action -eq "flash") { $actCmd = "$portArg flash" }
    elseif ($Action -eq "monitor") { $actCmd = "$portArg monitor" }
    elseif ($Action -eq "flash-monitor") { $actCmd = "$portArg flash monitor" }

    Write-Host ">>> [$BuildDir] Target=$IdfTarget | Defaults=$DefaultsFiles | Action=$Action" -ForegroundColor Cyan

    $initBat = "C:\Espressif\idf_cmd_init.bat"
    Push-Location $ProjDir
    try {
        if (Test-Path $initBat) {
            # Run idf_cmd_init.bat from C:\Espressif first to avoid cmd.exe ')' bug when workspace path has parentheses like 'New folder (2)'
            # Use 'ninja -j 2' directly for build so laptops with tight RAM never hit cc1plus out-of-memory
            if ($useLowMemNinja) {
                $reconf = ""
                if (-not (Test-Path "$ProjDir\$BuildDir\build.ninja")) {
                    $reconf = "idf.py -B $BuildDir -DIDF_TARGET=$IdfTarget -DSDKCONFIG_DEFAULTS=`"$DefaultsFiles`" -DSDKCONFIG=$BuildDir/sdkconfig reconfigure && "
                }
                $inner = "cd /d C:\Espressif && call C:\Espressif\idf_cmd_init.bat esp-idf-29323a3f5a0574597d6dbaa0af20c775 >nul 2>&1 && cd /d `"$ProjDir`" && ${reconf}ninja -C $BuildDir -j 2"
            } else {
                $inner = "cd /d C:\Espressif && call C:\Espressif\idf_cmd_init.bat esp-idf-29323a3f5a0574597d6dbaa0af20c775 >nul 2>&1 && cd /d `"$ProjDir`" && idf.py -B $BuildDir -DIDF_TARGET=$IdfTarget -DSDKCONFIG_DEFAULTS=`"$DefaultsFiles`" -DSDKCONFIG=$BuildDir/sdkconfig $actCmd"
            }
            cmd /c $inner
        } else {
            idf.py -B $BuildDir -DIDF_TARGET=$IdfTarget -DSDKCONFIG_DEFAULTS="$DefaultsFiles" -DSDKCONFIG="$ProjDir\$BuildDir\sdkconfig" $actCmd.Split(" ")
        }
    } finally {
        Pop-Location
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Build/Flash failed for $BuildDir (exit code $LASTEXITCODE)"
    }
}
```

Hãy đọc kỹ từng phần của hàm này vì nó chứa những kinh nghiệm kỹ thuật cực kỳ thực chiến:

- **Dòng 30–31:** Định nghĩa hàm `Invoke-IdfTarget` nhận 4 tham số kiểu chuỗi:
  1. `$ProjDir`: Đường dẫn thư mục dự án (`.../firmware/gateway` hoặc `.../firmware/node`).
  2. `$BuildDir`: Tên thư mục chứa kết quả biên dịch riêng biệt (`build_gateway`, `build_relay1`, `build_leaf3`...). Tách riêng thư mục build giúp bạn build `leaf3` xong quay lại build `relay1` chỉ mất 1 giây mà không phải xóa đi dịch lại từ đầu!
  3. `$DefaultsFiles`: Danh sách file `.defaults` truyền cho ESP-IDF.
  4. `$IdfTarget`: Tên chip (`"esp32c6"` hoặc `"esp32h2"`).
- **Dòng 33–34:** Nếu `$Port` khác rỗng (`-ne` trong PowerShell là *Not Equal* `!=`), tạo chuỗi cờ `"-p COMx"` cho `idf.py`.
- **Dòng 36–41:** Phân nhánh theo `$Action` (`-eq` là *Equal* `==`):
  - Nếu chỉ `"build"`, bật cờ boolean `$useLowMemNinja = $true`.
  - Nếu `"flash"`, `"monitor"`, hoặc `"flash-monitor"` (vừa nạp code xong mở luôn cửa sổ đọc log Serial), ghép chuỗi lệnh tương ứng vào `$actCmd`.
- **Dòng 43:** `Write-Host` in dòng tiêu đề trạng thái màu xanh lơ (`Cyan`) rõ ràng ra màn hình.
- **Dòng 45–47 & Dòng 64–66 (`Push-Location $ProjDir` ... `try { ... } finally { Pop-Location }`):**
  - `Push-Location` lưu lại thư mục hiện tại vào ngăn xếp rồi chuyển thư mục làm việc vào `$ProjDir`.
  - Khối `finally { Pop-Location }` đảm bảo **100% dù quá trình build thành công hay bị lỗi giữa chừng hoặc người dùng bấm `Ctrl+C`**, Terminal vẫn luôn được trả về đúng thư mục ban đầu!
- **Dòng 48 (`if (Test-Path $initBat)`):** Kiểm tra xem máy có cài bộ cài chuẩn Windows Espressif IDE tại `C:\Espressif\idf_cmd_init.bat` hay không. Nếu có, script tự động kích hoạt môi trường ESP-IDF mà người dùng **không cần phải mở sẵn cửa sổ ESP-IDF Command Prompt**!
- **Dòng 49–60 (Hai kỹ thuật xử lý lỗi kinh điển trên Windows):**
  1. **Tránh lỗi vỡ dấu ngoặc đơn `)` của `cmd.exe`:** Thư mục bài tập của bạn có tên `New folder (2)` chứa ký tự `)`. File `idf_cmd_init.bat` của Espressif bên trong có lệnh `if (...)` đọc đường dẫn hiện tại `%CD%`; nếu đứng ở `New folder (2)` gọi nó, `cmd.exe` tưởng dấu `)` của chữ `(2)` là dấu đóng khối `if`, gây sập script ngay lập tức! Cách giải quyết ở dòng 56 & 58: Nhảy sang `cd /d C:\Espressif` trước -> gọi `call C:\Espressif\idf_cmd_init.bat ... >nul 2>&1` (ẩn log khởi tạo cho gọn) -> sau đó mới `cd /d "$ProjDir"` nhảy về thư mục dự án!
  2. **Tránh lỗi tràn RAM máy tính (`cc1plus out-of-memory`) với `ninja -j 2`:** Khi gọi `idf.py build`, mặc định Ninja bật số tiến trình GCC chạy song song bằng số luồng CPU (ví dụ 12–16 tiến trình cùng lúc), ngốn hàng GB RAM khiến laptop sinh viên hay bị treo hoặc báo lỗi thiếu bộ nhớ. Do đó ở dòng 51–56:
     - Nếu chưa có file `build.ninja` (lần build đầu tiên của profile đó), chạy lệnh `idf.py -B $BuildDir -DIDF_TARGET=$IdfTarget -DSDKCONFIG_DEFAULTS="$DefaultsFiles" -DSDKCONFIG=$BuildDir/sdkconfig reconfigure` để CMake sinh kịch bản Ninja và tạo file `sdkconfig` nằm riêng gọn bên trong `$BuildDir/sdkconfig` (ký tự `` `" `` dùng dấu huyền backtick `` ` `` của PowerShell để thoát dấu ngoặc kép bên trong chuỗi!).
     - Sau đó gọi trực tiếp **`ninja -C $BuildDir -j 2`** (chỉ chạy tối đa **2 tiến trình biên dịch song song**), vừa cực nhanh ở các lần sửa code sau (bỏ qua bước khởi động Python `idf.py`), vừa chạy êm ru trên mọi laptop ít RAM!
  - Dòng 60 (`cmd /c $inner`): Khởi chạy chuỗi lệnh nối nhau bằng toán tử `&&` (trong `cmd.exe`, `A && B` nghĩa là lệnh `A` chạy thành công không lỗi thì mới chạy tiếp lệnh `B`) rồi thoát `cmd`.
- **Dòng 61–63 (`else`):** Trường hợp máy cài ESP-IDF ở ổ đĩa khác (người dùng đã mở sẵn ESP-IDF Terminal có sẵn lệnh `idf.py` trong `PATH`), gọi trực tiếp `idf.py` và tách chuỗi `$actCmd.Split(" ")` thành từng đối số rời (ví dụ `"-p"`, `"COM5"`, `"flash"`, `"monitor"`).
- **Dòng 67–69 (`if ($LASTEXITCODE -ne 0) { throw ... }`):** Trong PowerShell, `$ErrorActionPreference = "Stop"` không tự bắt lỗi của chương trình `.exe`/`cmd` bên ngoài. Vì vậy phải kiểm tra biến tự động **`$LASTEXITCODE`** (mã thoát của tiến trình vừa chạy: `0` là thành công, khác `0` là thất bại). Nếu khác `0`, lệnh `throw` dừng toàn bộ script ngay lập tức và báo rõ profile nào bị lỗi!

#### Cụm 3 — Hàm định tuyến hồ sơ `Run-Profile` và Điểm bắt đầu thực thi (Dòng 71–87):

```powershell
function Run-Profile([string]$Name) {
    if ($Name -eq "gateway") {
        Invoke-IdfTarget -ProjDir "$FwRoot\gateway" -BuildDir "build_gateway" -DefaultsFiles "sdkconfig.defaults" -IdfTarget "esp32c6"
    } else {
        $defs = "sdkconfig.defaults;profiles/$Name.defaults"
        Invoke-IdfTarget -ProjDir "$FwRoot\node" -BuildDir "build_$Name" -DefaultsFiles $defs -IdfTarget "esp32h2"
    }
}

if ($Target -eq "all") {
    Run-Profile "gateway"
    Run-Profile "relay1"
    Run-Profile "leaf3"
} else {
    Run-Profile $Target
}
```

- **Dòng 71:** *(Dòng trống).*
- **Dòng 72–79 (`function Run-Profile([string]$Name)`):** Ánh xạ tên hồ sơ thân thiện của người dùng sang đúng thư mục dự án, thư mục build riêng, danh sách `.defaults` và tên chip:
  - Nếu `$Name -eq "gateway"`: Trỏ vào `"$FwRoot\gateway"`, xuất ra thư mục `"build_gateway"`, nạp `"sdkconfig.defaults"`, chip `"esp32c6"`.
  - Ngược lại (`relay1`, `relay2`, `leaf3`, `leaf4`, `leaf5`): Tất cả đều trỏ vào **cùng một thư mục mã nguồn `"$FwRoot\node"`**, chip `"esp32h2"`, nhưng tách riêng thư mục đầu ra thành `"build_relay1"`, `"build_leaf3"`... và ghép chuỗi chồng lớp cấu hình `"sdkconfig.defaults;profiles/$Name.defaults"` (phân cách bằng dấu chấm phẩy `;` theo đúng chuẩn danh sách CMake/ESP-IDF)!
- **Dòng 81–87 (Khối điều khiển chính ở cuối file):**
  - Nếu người dùng chọn `$Target -eq "all"` (mặc định khi chạy `build_all.bat`), script lần lượt build kiểm tra đại diện đủ **cả 3 vai trò kiến trúc khác nhau trong hệ thống**:
    1. `"gateway"` (Coordinator ESP32-C6 + Wi-Fi),
    2. `"relay1"` (Router ESP32-H2 luôn thức),
    3. `"leaf3"` (Sleepy End Device ESP32-H2 ngủ Light Sleep).
  - Nếu người dùng chỉ định một đích cụ thể (ví dụ `relay2` hay `leaf5`), nhánh `else` ở dòng 86 gọi `Run-Profile $Target` để biên dịch hoặc nạp đúng bo mạch đó.

---

## Tổng kết Bài 01

Qua bài đầu tiên này, bạn đã nắm vững toàn bộ "khung xương" của một dự án ESP-IDF thực tế đa vi điều khiển:
1. **CMake (`EXTRA_COMPONENT_DIRS`)** giúp hai chip khác nhau (**ESP32-H2** và **ESP32-C6**) dùng chung một thư mục giao thức `firmware/components/` mà không phải nhân bản code.
2. **`idf_component.yml`** khóa chặt phiên bản ngăn xếp Zigbee (`esp-zigbee-lib ~1.6.9` và `esp-zboss-lib ~1.6.0`).
3. **`partitions.csv`** chia chip Flash 4 MB bắt đầu từ `0x9000` (ngay sau Bootloader + Partition Table), cấp `1400K` cho Node, `1900K` cho Gateway (chạy kép Wi-Fi + Zigbee), kèm 2 phân vùng sống còn của ZBOSS là `zb_storage` và `zb_fct`.
4. **`Kconfig.projbuild` + `sdkconfig.defaults` + `profiles/*.defaults`** truyền hằng cấu hình `#define CONFIG_...` không tốn RAM và biến 1 mã nguồn Node duy nhất thành cả **Router luôn thức** lẫn **Sleepy End Device ngủ tiết kiệm pin**.
5. **`build_all.bat` & `build_all.ps1`** tự động hóa hoàn toàn quy trình build/flash với thư mục build độc lập và chống tràn RAM bằng `ninja -j 2`.

Ở **Bài 02** tiếp theo, chúng ta sẽ đi thẳng vào đọc từng dòng code C đầu tiên trong thư viện dùng chung **`wsn_proto`**: giải mã từng byte của 7 khung tin nhị phân truyền qua sóng Zigbee, thuộc tính `__attribute__((packed))`, con trỏ `void *`, thứ tự byte Little-Endian và chạy tay thuật toán kiểm tra lỗi **CRC-8**!
