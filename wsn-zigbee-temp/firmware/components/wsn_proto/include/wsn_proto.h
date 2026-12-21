#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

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

/* 9-byte command execution ACK: Node -> Gateway */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint32_t cmd_id;
    uint8_t  node_id;
    uint8_t  status;            /* 0 = OK, non-zero = error code */
    uint8_t  crc8;
} wsn_cmd_ack_pkt_t;

/* 13-byte RTT ping request: Gateway -> Node */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint32_t cmd_id;            /* Server command ID (0 if periodic/local) */
    uint16_t token;             /* Unique probe token */
    uint32_t gw_tx_us_low;      /* Lower 32 bits of esp_timer_get_time() at Gateway TX */
    uint8_t  crc8;
} wsn_ping_pkt_t;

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

/* 10-byte LED identify command: Gateway -> Node */
typedef struct __attribute__((packed)) {
    uint8_t  magic;
    uint8_t  version;
    uint32_t cmd_id;
    uint8_t  node_id;
    uint16_t seconds;
    uint8_t  crc8;
} wsn_identify_pkt_t;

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
