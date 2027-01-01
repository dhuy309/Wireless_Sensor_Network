#include "gw_wifi.h"
#include <string.h>
#include "esp_coexist.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "gw_time.h"

static const char *TAG = "gw_wifi";
static volatile bool s_has_ip = false;

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        s_has_ip = false;
        wifi_event_sta_disconnected_t *d = (wifi_event_sta_disconnected_t *)data;
        ESP_LOGW(TAG, "Wi-Fi disconnected (reason=%d), reconnecting...", d ? d->reason : -1);
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *ev = (ip_event_got_ip_t *)data;
        s_has_ip = true;
        ESP_LOGI(TAG, "Wi-Fi STA Got IP: " IPSTR, IP2STR(&ev->ip_info.ip));
        gw_time_start_sntp();
    }
}

esp_err_t gw_wifi_start(const char *ssid, const char *password)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t init_cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init_cfg));

    ESP_ERROR_CHECK(esp_event_handler_instance_register(
        WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL, NULL));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(
        IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL, NULL));

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));

    if (ssid && strlen(ssid) > 0) {
        wifi_config_t wcfg = {0};
        strncpy((char *)wcfg.sta.ssid, ssid, sizeof(wcfg.sta.ssid) - 1);
        if (password) {
            strncpy((char *)wcfg.sta.password, password, sizeof(wcfg.sta.password) - 1);
        }
        wcfg.sta.threshold.authmode = (password && strlen(password) > 0)
                                          ? WIFI_AUTH_WPA2_PSK
                                          : WIFI_AUTH_OPEN;
        ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wcfg));
        ESP_ERROR_CHECK(esp_wifi_start());

#if CONFIG_ESP_COEX_SW_COEXIST_ENABLE
        /* Critical on single-antenna ESP32-C6: time-slice 2.4 GHz radio between Wi-Fi & 802.15.4 */
        ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_MIN_MODEM));
        esp_coex_wifi_i154_enable();
        ESP_LOGI(TAG, "ESP32-C6 Wi-Fi + IEEE 802.15.4 software RF coexistence enabled");
#endif
        ESP_LOGI(TAG, "Connecting to Wi-Fi SSID '%s'...", ssid);
    } else {
        ESP_LOGW(TAG, "Wi-Fi SSID empty -> running in offline USB-CSV Zigbee Coordinator mode");
    }
    return ESP_OK;
}

bool gw_wifi_is_connected(void)
{
    return s_has_ip;
}

int8_t gw_wifi_get_rssi(void)
{
    if (!s_has_ip) {
        return -127;
    }
    wifi_ap_record_t ap;
    if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
        return ap.rssi;
    }
    return -127;
}
