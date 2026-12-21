# Thiết kế Phần cứng, Ánh xạ Chân Mạch Nguyên Lý & BOM (EE4552)

## 1. Phân tích Mạch nguyên lý tự thiết kế (5 Node Cảm biến: 2 Relay + 3 Leaf)

Toàn bộ 5 nút cảm biến trong mạng (**2 Relay Router** và **3 Leaf Sleepy End Device**) dùng chung một thiết kế PCB thống nhất dựa trên module **ESP32-H2-MINI-1-H4S** và cảm biến nhiệt độ số **Microchip MCP9808-E/MS**:

```mermaid
flowchart LR
    subgraph Power["Khối Nguồn & Đo Dòng (Trang 2 & 4)"]
        J2["J2: Header Pin"] --> Q2["Q2: AO3401A\nChống ngược cực"]
        Q2 -->|"VBAT_PROT"| Q1["Q1: AO3401A + R7 100k\nAuto Mux VBUS/VBAT"]
        USB["USB VBUS 5V"] --> Q1
        Q1 -->|"V_IN_BUS"| J5["J5: Jumper Đo Dòng\n(Ampe kế / PPK2)"]
        J5 -->|"LDO_IN"| IC1["IC1: RT9080-33G\nLDO 3.3V (Iq = 2 µA)"]
        IC1 -->|"3V3"| VCC["Rail 3V3"]
    end

    subgraph MCU["Khối Vi điều khiển & RF 802.15.4 (Trang 1)"]
        U3["U3: ESP32-H2-MINI-1-H4S\n32-bit RISC-V + IEEE 802.15.4 Zigbee"]
        SW1["SW1: RST + R8 10k + C8 1uF"] -->|"EN"| U3
        SW2["SW2: BOOT + R9/R10 10k"] -->|"IO9"| U3
        Y1["Y1: Thạch anh RTC 32.768 kHz\nC9, C10 18pF"] -->|"IO13/IO14"| U3
        J3["J3: Header UART0\n(3V3, TXD0, RXD0, GND)"] <-->|"TXD0/RXD0"| U3
        J4["J4: Header GPIO mở rộng\n(IO2, IO3, IO4, IO5)"] <--> U3
    end

    subgraph Periph["Khối Cảm biến & Chỉ thị (Trang 2 & 3)"]
        U2["U2: MCP9808-E/MS\nA2=A1=A0=GND (0x18)"]
        D2["D2: LedRed + R3 1k"]
    end

    VCC --> U3
    VCC --> U2
    U3 <-->|"IO10 (SDA, R1 10k)\nIO11 (SCL, R2 10k)"| U2
    U2 -->|"ALERT (IO12, R4 10k)"| U3
    U3 -->|"IO0 (J_LED)"| D2
```

### Bảng ánh xạ chân (Pinout Mapping) khớp 100% Schematic Altium ↔ Firmware ESP-IDF

| Tín hiệu trên Schematic | Chân ESP32-H2-MINI-1-H4S | Định nghĩa trong `board.h` | Điện trở / Linh kiện đi kèm | Chức năng trong Firmware |
|---|---|---|---|---|
| `J_LED` | Pin 6 (`IO0`) | `BOARD_PIN_LED_RED` (`GPIO_NUM_0`) | Nối tiếp `R3 = 1 kΩ` tới Anode `D2 (LedRed)` | Tích cực mức CAO: nháy ngắn khi TX/ACK, nháy 4 Hz khi nhận lệnh `Identify` |
| `BOOT` (`SW2`) | Pin 23 (`IO9`) | `BOARD_PIN_BTN_BOOT` (`GPIO_NUM_9`) | Kéo lên `3V3` qua `R9 = 10 kΩ`, qua `R10 = 10 kΩ` | Tích cực mức THẤP (hỗ trợ đánh thức Light Sleep): nhấn ngắn gửi gói tức thời / mở Permit-Join 180s (trên Relay); giữ ≥ 3s xóa NVRAM Zigbee (Factory Reset) |
| `I2C_SDA_IO10` | Pin 10 (`IO10`) | `BOARD_PIN_I2C_SDA` (`GPIO_NUM_10`) | Kéo lên `3V3` qua `R1 = 10 kΩ` | Đường dữ liệu I2C Master 100 kHz tới MCP9808 Pin 1 (`SDA`) |
| `I2C_SCL_IO11` | Pin 25 (`IO11`) | `BOARD_PIN_I2C_SCL` (`GPIO_NUM_11`) | Kéo lên `3V3` qua `R2 = 10 kΩ` | Đường xung nhịp I2C Master 100 kHz tới MCP9808 Pin 2 (`SCL`) |
| `IO12_Alert` | Pin 16 (`IO12`) | `BOARD_PIN_MCP_ALERT` (`GPIO_NUM_12`) | Kéo lên `3V3` qua `R4 = 10 kΩ` | Ngõ vào ngắt/đánh thức từ cực máng hở MCP9808 Pin 3 (`ALERT`, tích cực THẤP) khi vượt ngưỡng phần cứng |
| `Header_Pin1..4` (`J4`) | `IO2, IO3, IO4, IO5` | `BOARD_PIN_HDR_P1..P4` | Header `J4` | `IO2` xuất xung đồng bộ lúc bắt đầu phát `TX` tới khi nhận `ACK` để đo thời gian phát & đối chiếu dao động ký (Test T2/T3/T7) |
| `USB_N / USB_P` | Pin 26 (`IO26`), Pin 27 (`IO27`) | USB Serial/JTAG tích hợp | Trực tiếp | Nạp code và xem log trực tiếp qua cáp USB |
| `TXD0 / RXD0` (`J3`) | Pin 31, Pin 30 | UART0 Console | Header `J3` (4 chân) | Nạp code và thu log qua USB-UART rời khi chạy pin |
| `V_IN_BUS` ↔ `LDO_IN` | Header `J5` (2 chân) | Điểm đo phần cứng | Nắp chụp Jumper | Tháo jumper `J5` để mắc nối tiếp đồng hồ đo dòng µA / Nordic PPK2 phục vụ **Bài kiểm thử năng lượng T7** |

### Giải thích điểm mạnh của mạch nguồn tự thiết kế
1. **Bảo vệ chống ngược cực tổn hao thấp (`Q2 AO3401A`)**: Dùng P-MOSFET thay vì diode Schottky giúp sụt áp thuận $V_{DS} = I \cdot R_{DS(\text{on})} < 2\text{ mV}$, tận dụng tối đa dung lượng pin Li-ion / LiFePO4.
2. **Tự động chuyển mạch nguồn USB / Pin (`Q1 AO3401A` + `R7 100 kΩ`)**: Khi cắm USB (`VBUS = 5V`), cực Gate `Q1` lên mức cao khóa đường pin `VBAT_PROT`; khi rút USB, `R7` kéo Gate xuống `GND` dẫn `Q1` cấp nguồn từ pin không gián đoạn.
3. **LDO dòng tĩnh siêu thấp `RT9080-33G`**: Dòng tĩnh $I_q \approx 2\text{ µA}$ (so với AMS1117 tốn ~5 mA!), quyết định trực tiếp khả năng đạt dòng ngủ tổng cộng ~20 µA cho các Leaf node ở bài kiểm thử **T7**.

---

## 2. Gateway Phần cứng bên ngoài (ESP32-C6 DevKit)

- **Vi điều khiển**: **ESP32-C6** (ví dụ `ESP32-C6-DevKitC-1` hoặc `ESP32-C6-MINI-1`).
- **Lý do kỹ thuật chọn ESP32-C6 làm Gateway**:
  - Các node cảm biến dùng `ESP32-H2` (chỉ có IEEE 802.15.4 + BLE, **không có Wi-Fi** để tối ưu chi phí và năng lượng).
  - `ESP32-C6` tích hợp đồng thời **IEEE 802.15.4 (Zigbee 3.0 Coordinator)** VÀ **IEEE 802.11ax (Wi-Fi 6 Station)** trên cùng một SoC, sử dụng bộ phân xử đồng tồn tại RF theo khe thời gian (`esp_coex_wifi_i154_enable()`). Nhờ vậy không cần nối dây UART giữa 2 chip (Host + RCP), giảm độ trễ và tăng độ tin cậy phần cứng.

---

## 3. Danh mục linh kiện — Bill of Materials (BOM) cho toàn hệ thống (5 Node + 1 Gateway)

| STT | Hạng mục / Ký hiệu | Mã linh kiện | Thông số chính | Số lượng / 1 PCB Node | Tổng SL (5 Node + 1 GW) | Ghi chú |
|---|---|---|---|---|---|---|
| 1 | `U3` (Node MCU+RF) | `ESP32-H2-MINI-1-H4S` | RISC-V 96 MHz, 4MB Flash, IEEE 802.15.4 Zigbee | 1 | 5 | 2 Relay + 3 Leaf |
| 2 | `U2` (Temp Sensor) | `MCP9808-E/MS` | MSOP-8, I2C, ±0.25°C typ, 0.0625°C res, 0.1µA SHDN | 1 | 5 | Địa chỉ `0x18` |
| 3 | `IC1` (LDO 3.3V) | `RT9080-33GJ5` | SOT-23-5, 600 mA, $I_q = 2\text{ µA}$ | 1 | 5 | Tối ưu dòng ngủ |
| 4 | `Q1, Q2` (P-MOSFET) | `AO3401A` | SOT-23, -30V, -4A, $R_{DS(\text{on})} \approx 50\text{ mΩ}$ | 2 | 10 | Mux nguồn & chống ngược cực |
| 5 | `Y1` (RTC Crystal) | `32.768 kHz` | Thạch anh đồng hồ thời gian thực + `C9, C10 = 18 pF` | 1 bộ | 5 bộ | Giữ nhịp Light Sleep |
| 6 | `D2` (LED chỉ thị) | `LED Red 0603` | Đỏ + điện trở hạn dòng `R3 = 1 kΩ` | 1 bộ | 5 bộ | Chân `IO0` |
| 7 | `R1,R2,R4,R8,R9,R10` | Điện trở `10 kΩ` 0603 | Pull-up I2C, ALERT, EN, BOOT | 6 | 30 | 1% SMD |
| 8 | `R7` | Điện trở `100 kΩ` 0603 | Pull-down Gate `Q1` | 1 | 5 | 1% SMD |
| 9 | `C2, C3, C7` | Tụ gốm `10 µF` 0603/0805 | Lọc nguồn vào/ra LDO & rail 3V3 | 3 | 15 | X5R/X7R 10V+ |
| 10 | `C8` | Tụ gốm `1 µF` 0603 | RC trễ chân `EN` | 1 | 5 | X7R |
| 11 | `C4, C5, C6` | Tụ gốm `100 nF` 0603 | Decoupling sát chân VDD của MCU, MCP9808, LDO | 3 | 15 | X7R |
| 12 | `SW1, SW2` | Nút nhấn Tactile SMD | `RST` và `BOOT` | 2 | 10 | 3×4 mm hoặc 6×6 mm |
| 13 | `J2, J3, J4, J5` | Pin Header 2.54 mm | Pin nguồn (2P), UART (4P), GPIO (4P), Đo dòng (2P+jumper) | 1 bộ | 5 bộ | Kèm jumper `J5` |
| 14 | Nguồn Pin cho Node | Khay + Pin Li-ion 18650 / LiPo | 3.7 V, 1500–2500 mAh | 1 | 5 | Cấp vào `J2` |
| 15 | Gateway ngoài | `ESP32-C6-DevKitC-1` | RISC-V 160 MHz, Zigbee 3.0 + Wi-Fi 6, nguồn USB 5V | — | 1 | Kết nối Server FastAPI |
