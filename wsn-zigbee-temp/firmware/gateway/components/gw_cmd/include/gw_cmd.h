#pragma once

#include "cJSON.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Dispatch downlink commands[] JSON array returned by FastAPI /api/v1/gateway/sync.
 */
void gw_cmd_dispatch_array(const cJSON *commands_arr);

#ifdef __cplusplus
}
#endif
