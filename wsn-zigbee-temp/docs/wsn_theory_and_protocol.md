# Cơ sở Lý thuyết WSN (Bài giảng EE4552) & Áp dụng vào Thiết kế Hệ thống

Tài liệu này giải thích rõ cách toàn bộ kiến thức cốt lõi trong bài giảng môn **Mạng cảm biến không dây (EE4552)** được vận dụng trực tiếp vào kiến trúc mạng và mã nguồn của dự án, đồng thời giải đáp chi tiết cơ chế kết nối từ **Zigbee WSN → Gateway ESP32-C6 → FastAPI Server → MySQL → Dashboard**.

---

## 1. Khảo sát & Lựa chọn Công nghệ RF / Kiến trúc Mạng (Yêu cầu mục 4 đề bài)

| Tiêu chí đánh giá | Phương án A: **Zigbee 3.0 / IEEE 802.15.4** (LỰA CHỌN) | Phương án B: BLE Mesh | Phương án C: Wi-Fi (IEEE 802.11n) | Phương án D: LoRa thô / Custom Multi-hop |
|---|---|---|---|---|
| Băng tần & Tốc độ bit | 2.4 GHz O-QPSK DSSS, **250 kbps** | 2.4 GHz GFSK, 1 Mbps | 2.4 GHz OFDM, 54–150 Mbps | 433/915 MHz CSS, 0.3–50 kbps |
| Phạm vi trong tòa nhà | 15–35 m/chặng (xuyên 1–2 tường gạch), mở rộng nhiều tầng nhờ Relay | 10–25 m/chặng | 20–40 m tới AP (chỉ Star) | 200 m–2 km (dư thừa cho 1 tòa nhà, airtime dài) |
| Kiến trúc Multi-hop | **Chuẩn hóa sẵn Tree + Mesh (AODV)**, tự phục hồi tuyến, phân tách rõ Router (FFD) & Sleepy End Device (RFD) | Managed Flooding (tốn năng lượng nút relay, nhiều gói lặp) | Không hỗ trợ multi-hop cảm biến năng lượng thấp (chỉ Star) | Tự viết định tuyến từ đầu, không có stack MAC CSMA/CA chuẩn |
| Tiêu thụ năng lượng Leaf | **Rất thấp**: ngủ ~20 µA, thức dậy phát 4.5 ms → sống hàng trăm ngày | Thấp cho LPN, cao cho Friend/Relay | Cao (70–180 mA khi kết nối WPA2, thời gian thức dài) | Phát lâu (50–300 ms/gói) làm tốn năng lượng mỗi bản tin |
| Độ tương thích phần cứng | Tích hợp **native** trên cả `ESP32-H2` (Node) và `ESP32-C6` (Gateway) | Có trên H2/C6 nhưng overhead lớn | `ESP32-H2` **không có Wi-Fi** | Cần hàn thêm module SX1278 SPI ngoài |

**Kết luận lựa chọn**: Chọn **Zigbee 3.0 (IEEE 802.15.4)** ở cấu hình **Multi-Hop Hybrid Tree/Mesh** gồm:
- **1 Coordinator (Gateway - ESP32-C6)**: địa chỉ ngắn `0x0000`, khởi tạo mạng PAN ở **Kênh 25 (2475 MHz)** để tránh giao thoa Wi-Fi kênh 1/6/11.
- **2 Relay Router (Node 1 & Node 2 - ESP32-H2-MINI-1-H4S + MCP9808)**: thiết bị FFD luôn bật thu (`rx_on_when_idle = true`), vừa tự đo nhiệt độ tại vị trí đặt relay, vừa định tuyến/chuyển tiếp gói tin đa chặng và giữ hộ bản tin downlink cho các nút con đang ngủ.
- **3 Leaf Sleepy End Device (Node 3, 4, 5 - ESP32-H2-MINI-1-H4S + MCP9808)**: thiết bị RFD tối ưu năng lượng (`rx_on_when_idle = false`), ngủ **Light Sleep** + đưa MCP9808 về **Shutdown (0.1 µA)** giữa các chu kỳ đo, truyền dữ liệu qua Relay về Gateway (**đường truyền ≥ 2 hop**).

---

## 2. Vận dụng Kiến thức Bài giảng WSN vào Mã nguồn

### 2.1. Lớp MAC: Tại sao dùng CSMA/CA chứ KHÔNG dùng CSMA/CD? Cơ chế hoạt động & Chống xung đột đa tầng

Trong bài giảng WSN (Chương Lớp MAC), đây là câu hỏi kinh điển khi bảo vệ đồ án:
1. **Vì sao mạng có dây (Ethernet IEEE 802.3) dùng được CSMA/CD (Collision Detection) nhưng mạng cảm biến không dây bắt buộc dùng CSMA/CA (Collision Avoidance)?**
   - **Tỷ số công suất Thu/Phát (Half-Duplex Self-Interference)**: Trên cùng 1 anten 2.4 GHz của ESP32-H2, công suất phát $P_{TX} \approx +8\text{ dBm}$ lớn hơn tín hiệu thu từ nút xa $P_{RX} \approx -75\text{ dBm}$ tới **83 dB (gấp ~200 triệu lần)**. Bộ thu phát bán song công không thể vừa phát vừa lắng nghe để phát hiện va chạm ("điếc khi đang nói").
   - **Bài toán Nút ẩn (Hidden Terminal Problem)**: Giả sử `Leaf 3` và `Leaf 4` ở hai phòng cách xa nhau (không nghe thấy sóng của nhau), nhưng cả hai đều gửi gói về `Relay 1` ở hành lang giữa. Xung đột xảy ra tại **anten thu của `Relay 1`**, không phải tại vị trí của `Leaf 3` hay `Leaf 4`. Do đó phát hiện xung đột tại máy phát là bất khả thi về mặt vật lý.

2. **Hai tầng tránh xung đột được triển khai trong dự án**:
   - **Tầng MAC phần cứng IEEE 802.15.4 (Unslotted CSMA/CA trong `ieee802154` của ESP32-H2/C6)**:
     + Mỗi lần phát khung, MAC khởi tạo `NB = 0` (Number of Backoffs), `BE = macMinBE = 3` (Backoff Exponent).
     + Bốc ngẫu nhiên $r \in [0, 2^{BE}-1]$ khe thời gian `aUnitBackoffPeriod` ($20\text{ symbols} = 320\text{ µs}$), chờ hết $r \times 320\text{ µs}$ rồi thực hiện **CCA (Clear Channel Assessment)** trong $8\text{ symbols} = 128\text{ µs}$.
     + Nếu kênh rảnh: phát khung và chờ **MAC Hardware ACK** (thời gian chuyển thu-phát `aTurnaroundTime` = $12\text{ symbols} = 192\text{ µs}$).
     + Nếu kênh bận: tăng `NB = NB + 1`, `BE = min(BE + 1, macMaxBE = 5)`. Nếu `NB > macMaxCSMABackoffs (4)` thì báo lỗi truy cập kênh để tầng trên xử lý.
   - **Tầng Ứng dụng Đa chặng (`firmware/components/wsn_backoff/wsn_backoff.c`)**:
     + Trong bài kiểm thử **T4 (Tải đa nút)**, nếu 5 nút có cùng chu kỳ $T = 30\text{ s}$, sau vài chu kỳ chúng dễ rơi vào hiện tượng **đồng bộ hóa lưu lượng (Traffic Synchronization / Funneling Effect)** — cùng thức dậy và bắn gói về Relay tại cùng một mili-giây!
     + Hàm `wsn_jitter_period_ms(rep_ms, 10)` cộng nhiễu ngẫu nhiên phân bố đều $\pm 10\%$ vào mỗi chu kỳ kế tiếp để **phá vỡ khóa pha (Periodic Desynchronization)**.
     + Nếu gói đa chặng vẫn mất do nút ẩn hoặc nhiễu Wi-Fi và không nhận được `WSN_CMD_TELEMETRY_ACK` từ Gateway trong `1800 ms`, hàm `wsn_backoff_next_delay()` thực hiện **Truncated Binary Exponential Backoff (BEB)** có jitter:
       $$T_{\text{retry}}(k) = \text{Uniform}\left[\frac{W_k}{2},\; W_k\right], \quad W_k = \min\left(B_{\max},\; B_{\min}\cdot 2^k\right)$$
       Số lần phát lại `retry` được ghi trực tiếp vào khung tin gửi lên Server để thống kê thực nghiệm!

### 2.2. Lớp Mạng (NWK): Multi-hop Forwarding, Neighbor Table, Indirect Transmission & Tự phục hồi (Self-Healing)

- **Chuyển tiếp đa chặng (Forwarding)**:
  - Trên các nút **Leaf (ZED)**: mọi bản tin gửi về `0x0000` được đóng gói MAC unicast tới `parent_short` (ví dụ `Relay 1`).
  - Trên các nút **Relay (ZR)**: tầng NWK của ZBOSS duy trì **Bảng láng giềng (`Neighbor Table`)** và **Bảng định tuyến (`Routing Table`)** theo giao thức **AODV (Ad-hoc On-Demand Distance Vector)** kết hợp bản tin định kỳ `NWK Link Status` (cấu hình 10 giây/lần qua `esp_zb_nwk_set_link_status_period(10)`). Chi phí tuyến $C = \sum c(e_i)$ được tính từ **LQI (Link Quality Indicator)** từng chặng để chọn đường có chất lượng sóng tốt nhất về `0x0000`.
- **Truyền gián tiếp cho nút ngủ (Indirect Transmission / Data Polling)**:
  - Vì `Leaf 3, 4, 5` tắt bộ thu khi ngủ Light Sleep, Gateway **không thể** bắn lệnh `set_config` hay `ping` trực tiếp vào lúc bất kỳ. Thay vào đó, `Relay` cha lưu tạm khung tin trong bộ đệm gián tiếp (Indirect Buffer). Định kỳ theo `keep_alive = 3000 ms` (hoặc ngay sau khi vừa gửi Telemetry), Leaf phát khung `MAC Data Request` ngắn (chỉ ~5.5 ms) hỏi cha; nếu bit `Frame Pending = 1` trong MAC ACK của cha, Leaf giữ bộ thu mở thêm vài mili-giây để nhận lệnh rồi ngủ tiếp!
- **Tự phục hồi tuyến & Lưu đệm chống mất gói khi ngắt Relay (Bài test T6)**:
  - Khi rút nguồn `Relay 1`, `Leaf 3` phát gói không nhận được ACK → sau 2 chu kỳ thất bại liên tiếp (hoặc MAC Orphan Notification), ZBOSS + `node_zb_request_rejoin()` kích hoạt **Trust Center Rejoin / Network Steering** để `Leaf 3` tự động chuyển sang làm con của **`Relay 2`** (hoặc `Gateway`).
  - Trong suốt thời gian chuyển tuyến, các mẫu nhiệt độ mới của `Leaf 3` được cất vào **Ring Buffer 16 phần tử (`s_ring` trong `node_app.c`)**, đánh dấu cờ `WSN_FLAG_LATE` (`bit 4`) và xả bù lên Gateway ngay khi có tuyến mới!

### 2.3. Lớp Ứng dụng: Khung tin nhị phân, Chống trùng lặp & Đồng bộ thời gian / Đo RTT

- **Định dạng bản tin Telemetry (`wsn_telemetry_pkt_t` = 39 bytes, Little-Endian)**:

| Offset | Trường | Kiểu | Kích thước | Ý nghĩa |
|---|---|---|---|---|
| 0 | `magic` | `uint8` | 1 B | `0x57` (`'W'`) nhận diện giao thức |
| 1 | `version` | `uint8` | 1 B | `0x01` |
| 2 | `node_id` | `uint8` | 1 B | Định danh nút logic `1..5` |
| 3 | `flags` | `uint8` | 1 B | Bit0 `HIGH`, Bit1 `LOW`, Bit2 `SENSOR_ERR`, Bit3 `HW_ALERT`, Bit4 `LATE`, Bit5 `IS_RELAY` |
| 4 | `ieee[8]` | `uint8[8]` | 8 B | Địa chỉ phần cứng EUI-64 của nguồn |
| 12 | `boot_id` | `uint16` | 2 B | Bộ đếm lần khởi động lưu trong NVS |
| 14 | `seq` | `uint32` | 4 B | Số thứ tự bản tin tăng dần (`1, 2, 3...`) |
| 18 | `uptime_ms` | `uint32` | 4 B | Thời điểm đo theo đồng hồ nội của nút (ms) |
| 22 | `temp_c100` | `int16` | 2 B | Nhiệt độ đơn vị `0.01 °C` (`2544` = `25.44 °C`) |
| 24 | `retry` | `uint8` | 1 B | Số lần phát lại tầng ứng dụng trước khi thành công |
| 25 | `hops` | `uint8` | 1 B | Số chặng từ nguồn về Gateway (`1`, `2`, `3`...) |
| 26 | `report_period_s` | `uint16` | 2 B | Chu kỳ báo cáo hiện hành (giây) |
| 28 | `sample_period_s` | `uint16` | 2 B | Chu kỳ lấy mẫu cảm biến hiện hành (giây) |
| 30 | `alert_high_c100` | `int16` | 2 B | Ngưỡng cảnh báo cao hiện hành (`0.01 °C`) |
| 32 | `alert_low_c100` | `int16` | 2 B | Ngưỡng cảnh báo thấp hiện hành (`0.01 °C`) |
| 34 | `parent_short` | `uint16` | 2 B | Địa chỉ ngắn 16-bit của nút cha / Relay chuyển tiếp |
| 36 | `parent_rssi` | `int8` | 1 B | Cường độ tín hiệu thu RSSI (dBm) trên chặng tới cha |
| 37 | `parent_lqi` | `uint8` | 1 B | Chất lượng liên kết LQI (`0..255`) trên chặng tới cha |
| 38 | `crc8` | `uint8` | 1 B | Mã kiểm tra lỗi CRC-8 (đa thức `0x31`) |

- **Chống trùng lặp 2 lớp (End-to-End Idempotency)**:
  1. **Tại Gateway (`gw_registry.c`)**: Khi bản tin `WSN_CMD_TELEMETRY_ACK` chiều về bị rớt, Node sẽ phát lại cùng cặp `(boot_id, seq)`. Gateway **vẫn gửi lại `TELEMETRY_ACK`** để Node dừng phát lại, nhưng kiểm tra bộ nhớ vòng `recent_seqs[8]` của Node đó để loại bỏ gói trùng và ghi sự kiện `duplicate_dropped`.
  2. **Tại Server & MySQL (`readings` table)**: Ràng buộc `UNIQUE KEY uq_reading_node_boot_seq (node_id, boot_id, seq)` đảm bảo kể cả khi HTTP retry giữa Gateway và Server xảy ra, cơ sở dữ liệu tuyệt đối không bao giờ lưu 2 dòng trùng lặp.

---

## 3. Giải đáp chi tiết: Gateway ESP32-C6 đẩy dữ liệu lên Server & Nhận lệnh điều khiển như thế nào? Có cần Database không?

```mermaid
sequenceDiagram
    participant L as Leaf 3 (ESP32-H2)
    participant R as Relay 1 (ESP32-H2)
    participant G as Gateway (ESP32-C6)
    participant S as FastAPI Server
    participant DB as MySQL 8.0
    participant UI as Web Dashboard (Lazy Load)

    L->>R: 1. Zigbee Ch.25: WSN_CMD_TELEMETRY (seq=120, T=26.50°C, parent=Relay1)
    R->>G: 2. Multi-hop Forward -> Coordinator 0x0000
    G-->>R: 3. WSN_CMD_TELEMETRY_ACK (seq=120)
    R-->>L: 4. Forward ACK -> Leaf 3 về Light Sleep (20 µA)
    Note over G: Lưu Ring Buffer RAM (128 gói)\nChống trùng (node_id, boot_id, seq)\nÁnh xạ parent_short -> parent_node_id=1
    G->>S: 5. Wi-Fi HTTP POST /api/v1/gateway/sync (X-Gateway-Key)\n{readings[], nodes[], events[], pings[], cmd_acks[]}
    S->>DB: 6. INSERT IGNORE readings, UPSERT nodes,\nĐánh giá Alert Hysteresis 0.5°C, Lấy commands pending
    S-->>UI: 7. WebSocket /ws/live push tức thời
    S-->>G: 8. HTTP 200 {server_epoch_ms, commands:[{cmd_id:12, type:"set_config", node_id:3,...}]}
    G->>R: 9. Zigbee WSN_CMD_SET_CONFIG -> Relay lưu Indirect Buffer
    L->>R: 10. MAC Data Request (Poll) -> rút lệnh SET_CONFIG
    L->>G: 11. Lưu NVS + gửi WSN_CMD_CONFIG_ACK (cmd_id=12, ok)
```

1. **Làm sao ESP32-C6 vừa chạy mạng Zigbee vừa gửi dữ liệu lên Server?**
   - `ESP32-C6` chạy song song 2 ngăn xếp giao thức: **Zigbee 3.0 Coordinator** và **Wi-Fi TCP/IP** nhờ bộ chia sẻ anten phần mềm `CONFIG_ESP_COEX_SW_COEXIST_ENABLE=y` + `esp_coex_wifi_i154_enable()`.
   - Hai ngăn xếp **tách biệt hoàn toàn** qua module đệm RAM `gw_registry`: task Zigbee nhận gói trong vài mili-giây rồi đẩy vào hàng đợi vòng 128 phần tử; task `gw_uplink` định kỳ mỗi 5 giây (hoặc ngay sau 400 ms khi có gói mới) đóng gói JSON và gọi `HTTP POST /api/v1/gateway/sync` lên FastAPI. Nếu mất Wi-Fi tạm thời, dữ liệu vẫn nằm an toàn trong RAM của Gateway cho tới khi có mạng lại!
   - Để gửi lệnh từ Dashboard xuống Node cảm biến (ví dụ đổi chu kỳ đo từ 30s sang 60s hoặc bắn Ping đo RTT): Node cảm biến **không có địa chỉ IP**, nên Gateway dùng cơ chế **Piggybacked Piggyback Polling trong phản hồi `/sync`**: mỗi lần Gateway gọi `POST /api/v1/gateway/sync`, FastAPI trả kèm mảng `commands[]` đang chờ. Gateway dịch JSON sang khung nhị phân Zigbee `WSN_CMD_SET_CONFIG` / `WSN_CMD_PING_REQ` gửi xuyên qua Relay xuống tới tận Leaf, rồi trả kết quả qua `cmd_acks[]` ở lần sync kế tiếp!
2. **Tại sao BẮT BUỘC nên dùng Database MySQL?**
   - Đề bài EE4552 yêu cầu: **lưu lịch sử theo thời gian của tất cả các nút, truy vấn/vẽ đồ thị lịch sử, lưu cảnh báo ngưỡng & sự kiện đứt Relay, tính thống kê PDR từ ≥ 100 bản tin mỗi cấu hình, và xuất toàn bộ dữ liệu ra CSV / Excel**. Nếu chỉ giữ trên RAM của Server thì mất điện/khởi động lại sẽ mất sạch dữ liệu thực nghiệm 13 tuần.
   - Sử dụng **MySQL 8.0 (InnoDB)** cho phép đánh chỉ mục kép `INDEX (node_id, id DESC)` để phục vụ **Cursor Pagination (Lazy Loading cuộn vô tận)** với tốc độ $O(\log N)$ kể cả khi có hàng triệu bản ghi, đồng thời đảm bảo chống trùng lặp nguyên tử bằng `UNIQUE KEY (node_id, boot_id, seq)`.
