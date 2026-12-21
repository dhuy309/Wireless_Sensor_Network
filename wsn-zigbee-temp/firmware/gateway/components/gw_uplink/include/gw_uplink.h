#pragma once

#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    const char *gw_id;          /* e.g. "GW-C6-01" */
    const char *sync_url;       /* e.g. "http://192.168.1.100:8000/api/v1/gateway/sync" */
    const char *api_key;        /* Header X-Gateway-Key */
    uint32_t    sync_period_ms; /* Default 5000 ms */
} gw_uplink_cfg_t;

/**
 * @brief Start background HTTP Sync & Liveness Monitor task.
 */
esp_err_t gw_uplink_start(const gw_uplink_cfg_t *cfg);

#ifdef __cplusplus
}
#endif
