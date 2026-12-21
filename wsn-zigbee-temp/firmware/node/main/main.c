#include "esp_err.h"
#include "esp_log.h"
#include "nvs_flash.h"
#include "node_app.h"

static const char *TAG = "wsn_node_main";

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

#ifdef CONFIG_ZB_ZED
    const bool is_relay = false;
#else
    const bool is_relay = true;
#endif

    node_app_init_t app_cfg = {
        .node_id = (uint8_t)CONFIG_WSN_NODE_ID,
        .is_relay = is_relay,
        .zb_channel = (uint8_t)CONFIG_WSN_ZB_CHANNEL,
        .zb_tx_power_dbm = (int8_t)CONFIG_WSN_ZB_TX_POWER_DBM,
        .default_report_s = (uint16_t)CONFIG_WSN_DEFAULT_REPORT_PERIOD_S,
        .default_sample_s = (uint16_t)CONFIG_WSN_DEFAULT_SAMPLE_PERIOD_S,
        .default_high_c100 = (int16_t)CONFIG_WSN_DEFAULT_ALERT_HIGH_C100,
        .default_low_c100 = (int16_t)CONFIG_WSN_DEFAULT_ALERT_LOW_C100,
        .max_app_retries = (uint8_t)CONFIG_WSN_MAX_APP_RETRIES,
        .ack_timeout_ms = (uint32_t)CONFIG_WSN_ACK_TIMEOUT_MS,
#ifdef CONFIG_WSN_ALLOW_MOCK_SENSOR
        .allow_mock_sensor = true,
#else
        .allow_mock_sensor = false,
#endif
    };

    ESP_LOGI(TAG, "==========================================================");
    ESP_LOGI(TAG, " EE4552 WSN Node #%u | Role: %s | MCU: ESP32-H2-MINI-1-H4S",
             app_cfg.node_id, is_relay ? "RELAY (Zigbee Router)" : "LEAF (Sleepy End Device)");
    ESP_LOGI(TAG, " Sensor: MCP9808-E/MS (I2C 0x18, SDA=IO10, SCL=IO11, ALERT=IO12)");
    ESP_LOGI(TAG, "==========================================================");

    ESP_ERROR_CHECK(node_app_start(&app_cfg));
}
