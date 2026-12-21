#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint8_t  node_id;               /* 1..5 */
    bool     is_relay;              /* true = Relay Router, false = Leaf Sleepy End Device */
    uint8_t  zb_channel;            /* Default 25 */
    int8_t   zb_tx_power_dbm;       /* Default 8 dBm */
    uint16_t default_report_s;      /* Default 30 s */
    uint16_t default_sample_s;      /* Default 10 s */
    int16_t  default_high_c100;     /* Default 3500 (35.00 C) */
    int16_t  default_low_c100;      /* Default 1000 (10.00 C) */
    uint8_t  max_app_retries;       /* Default 3 */
    uint32_t ack_timeout_ms;        /* Default 1800 ms */
    bool     allow_mock_sensor;     /* If true and MCP9808 absent on devkit, synthesize temperature */
} node_app_init_t;

/**
 * @brief Initialize board, MCP9808 sensor, NVS config store, Zigbee stack,
 *        and start the WSN application state-machine task.
 */
esp_err_t node_app_start(const node_app_init_t *init);

#ifdef __cplusplus
}
#endif
