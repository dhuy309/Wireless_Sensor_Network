#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Start SNTP client (pool.ntp.org / time.google.com) once IP is up.
 */
void gw_time_start_sntp(void);

/**
 * @brief Discipline UTC epoch clock using server_epoch_ms returned by FastAPI
 *        (works even on isolated lab LANs without Internet/NTP access).
 */
void gw_time_sync_from_server(int64_t server_epoch_ms);

/**
 * @brief Return current UTC epoch in milliseconds (or monotonic uptime ms if not yet synced).
 */
int64_t gw_time_now_ms(void);

/**
 * @brief Return true if wall-clock UTC (> 2024-01-01) is synchronized.
 */
bool gw_time_is_synced(void);

#ifdef __cplusplus
}
#endif
