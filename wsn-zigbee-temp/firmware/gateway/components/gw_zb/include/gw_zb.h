#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"
#include "wsn_proto.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Initialize Zigbee 3.0 Coordinator (ZC, short address 0x0000) on ESP32-C6.
 */
esp_err_t gw_zb_start(uint8_t primary_channel, int8_t tx_power_dbm, uint8_t boot_permit_join_s);

/**
 * @brief Send remote reconfiguration command (WSN_CMD_SET_CONFIG) to target node.
 */
esp_err_t gw_zb_send_set_config(uint16_t dst_short, const wsn_cfg_pkt_t *cfg_pkt);

/**
 * @brief Launch an asynchronous RTT ping burst (count probes) to target node,
 *        recording RTT & loss into gw_registry and pushing cmd_ack on completion.
 */
esp_err_t gw_zb_start_ping_burst(uint32_t cmd_id, uint8_t node_id, uint16_t dst_short, uint8_t count);

/**
 * @brief Send LED identify command (WSN_CMD_IDENTIFY) to target node.
 */
esp_err_t gw_zb_send_identify(uint16_t dst_short, const wsn_identify_pkt_t *id_pkt);

/**
 * @brief Control Permit-Joining window:
 *        - target_only_relay = false: open/close entire network via Coordinator
 *        - target_only_relay = true: close Coordinator's own MAC association while
 *          opening Permit-Join exclusively on relay_short so Leaf nodes join >= 2-hop!
 */
esp_err_t gw_zb_set_permit_join(bool target_only_relay, uint16_t relay_short, uint8_t duration_s);

/**
 * @brief Erase Coordinator Zigbee NVRAM and restart.
 */
void gw_zb_factory_reset(void);

#ifdef __cplusplus
}
#endif
