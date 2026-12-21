#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Start non-blocking Wi-Fi STA connection and enable ESP32-C6
 *        Wi-Fi + IEEE 802.15.4 RF Time-Division Coexistence.
 */
esp_err_t gw_wifi_start(const char *ssid, const char *password);

/**
 * @brief Return true when Wi-Fi STA is associated and holds an IPv4 address.
 */
bool gw_wifi_is_connected(void);

/**
 * @brief Return current AP RSSI in dBm (or -127 if disconnected).
 */
int8_t gw_wifi_get_rssi(void);

#ifdef __cplusplus
}
#endif
