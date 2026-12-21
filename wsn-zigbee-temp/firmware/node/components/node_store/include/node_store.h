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
