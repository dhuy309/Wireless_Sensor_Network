#include "node_store.h"
#include "esp_log.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "wsn_proto.h"

static const char *TAG = "node_store";
#define NVS_NS "wsn_node"

esp_err_t node_store_init_and_load(node_runtime_cfg_t *inout_cfg)
{
    if (!inout_cfg) {
        return ESP_ERR_INVALID_ARG;
    }

    nvs_handle_t h;
    esp_err_t err = nvs_open(NVS_NS, NVS_READWRITE, &h);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "nvs_open failed: %s", esp_err_to_name(err));
        return err;
    }

    uint16_t boot_id = 0;
    if (nvs_get_u16(h, "boot_id", &boot_id) != ESP_OK) {
        boot_id = 0;
    }
    boot_id++;
    if (boot_id == 0) {
        boot_id = 1;
    }
    ESP_ERROR_CHECK(nvs_set_u16(h, "boot_id", boot_id));
    inout_cfg->boot_id = boot_id;

    uint16_t u16_val = 0;
    int16_t i16_val = 0;

    if (nvs_get_u16(h, "rep_s", &u16_val) == ESP_OK &&
        u16_val >= WSN_REPORT_PERIOD_MIN_S && u16_val <= WSN_REPORT_PERIOD_MAX_S) {
        inout_cfg->report_period_s = u16_val;
    }
    if (nvs_get_u16(h, "smp_s", &u16_val) == ESP_OK &&
        u16_val >= WSN_SAMPLE_PERIOD_MIN_S && u16_val <= WSN_SAMPLE_PERIOD_MAX_S) {
        inout_cfg->sample_period_s = u16_val;
    }
    if (nvs_get_i16(h, "hi_c100", &i16_val) == ESP_OK) {
        inout_cfg->alert_high_c100 = i16_val;
    }
    if (nvs_get_i16(h, "lo_c100", &i16_val) == ESP_OK) {
        inout_cfg->alert_low_c100 = i16_val;
    }

    ESP_ERROR_CHECK(nvs_commit(h));
    nvs_close(h);

    ESP_LOGI(TAG, "Loaded NVS: boot_id=%u, report=%us, sample=%us, high=%.2fC, low=%.2fC",
             inout_cfg->boot_id, inout_cfg->report_period_s, inout_cfg->sample_period_s,
             inout_cfg->alert_high_c100 / 100.0f, inout_cfg->alert_low_c100 / 100.0f);
    return ESP_OK;
}

esp_err_t node_store_save_cfg(const node_runtime_cfg_t *cfg)
{
    if (!cfg) {
        return ESP_ERR_INVALID_ARG;
    }
    nvs_handle_t h;
    esp_err_t err = nvs_open(NVS_NS, NVS_READWRITE, &h);
    if (err != ESP_OK) {
        return err;
    }
    nvs_set_u16(h, "rep_s", cfg->report_period_s);
    nvs_set_u16(h, "smp_s", cfg->sample_period_s);
    nvs_set_i16(h, "hi_c100", cfg->alert_high_c100);
    nvs_set_i16(h, "lo_c100", cfg->alert_low_c100);
    err = nvs_commit(h);
    nvs_close(h);
    return err;
}
