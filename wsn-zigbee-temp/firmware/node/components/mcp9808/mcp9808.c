#include "mcp9808.h"
#include "driver/i2c_master.h"
#include "esp_check.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "mcp9808";

/* MCP9808 Register Pointers */
#define MCP9808_REG_CONFIG      0x01U
#define MCP9808_REG_T_UPPER     0x02U
#define MCP9808_REG_T_LOWER     0x03U
#define MCP9808_REG_T_CRIT      0x04U
#define MCP9808_REG_T_A         0x05U
#define MCP9808_REG_MANUF_ID    0x06U
#define MCP9808_REG_DEVICE_ID   0x07U
#define MCP9808_REG_RESOLUTION  0x08U

/* CONFIG register bits */
#define MCP9808_CFG_HYST_1_5C   (0x01U << 9)
#define MCP9808_CFG_SHDN        (1U << 8)
#define MCP9808_CFG_ALERT_STAT  (1U << 4)
#define MCP9808_CFG_ALERT_CNT   (1U << 3) /* Enable Alert output */
#define MCP9808_CFG_ALERT_SEL   (1U << 2) /* 0 = Upper/Lower/Crit */
#define MCP9808_CFG_ALERT_POL   (1U << 1) /* 0 = Active-Low (matches R4 pull-up) */
#define MCP9808_CFG_ALERT_MOD   (1U << 0) /* 0 = Comparator output */

#define MCP9808_EXPECTED_MANUF  0x0054U
#define MCP9808_EXPECTED_DEVID  0x04U

static i2c_master_bus_handle_t s_bus = NULL;
static i2c_master_dev_handle_t s_dev = NULL;
static mcp9808_config_t s_cfg;
static uint16_t s_cached_cfg_reg = MCP9808_CFG_HYST_1_5C;
static bool s_inited = false;

static esp_err_t write_reg16(uint8_t reg, uint16_t val)
{
    uint8_t buf[3] = {
        reg,
        (uint8_t)((val >> 8) & 0xFFU),
        (uint8_t)(val & 0xFFU),
    };
    return i2c_master_transmit(s_dev, buf, sizeof(buf), 100);
}

static esp_err_t write_reg8(uint8_t reg, uint8_t val)
{
    uint8_t buf[2] = { reg, val };
    return i2c_master_transmit(s_dev, buf, sizeof(buf), 100);
}

static esp_err_t read_reg16(uint8_t reg, uint16_t *out)
{
    uint8_t rx[2] = {0};
    esp_err_t err = i2c_master_transmit_receive(s_dev, &reg, 1, rx, 2, 100);
    if (err == ESP_OK && out) {
        *out = (uint16_t)(((uint16_t)rx[0] << 8) | rx[1]);
    }
    return err;
}

/* Encode 0.01 C integer into MCP9808 limit register format (bits 12..2, 0.25 C step) */
static uint16_t encode_limit_reg(int16_t c100)
{
    /* Round to nearest 0.25 C (25 centi-degrees) */
    int32_t q = (c100 >= 0) ? ((c100 + 12) / 25) : ((c100 - 12) / 25);
    if (q > 500) {
        q = 500;   /* +125.0 C */
    } else if (q < -160) {
        q = -160;  /* -40.0 C */
    }
    uint16_t raw11 = (uint16_t)(q & 0x07FF);
    return (uint16_t)(raw11 << 2);
}

static uint32_t conv_time_ms(mcp9808_resolution_t res)
{
    switch (res) {
    case MCP9808_RES_0_5C:    return 35U;
    case MCP9808_RES_0_25C:   return 70U;
    case MCP9808_RES_0_125C:  return 140U;
    case MCP9808_RES_0_0625C:
    default:                  return 260U;
    }
}

esp_err_t mcp9808_init(const mcp9808_config_t *cfg)
{
    ESP_RETURN_ON_FALSE(cfg != NULL, ESP_ERR_INVALID_ARG, TAG, "null cfg");
    s_cfg = *cfg;

    if (!s_bus) {
        i2c_master_bus_config_t bus_cfg = {
            .i2c_port = I2C_NUM_0,
            .sda_io_num = cfg->sda_io,
            .scl_io_num = cfg->scl_io,
            .clk_source = I2C_CLK_SRC_DEFAULT,
            .glitch_ignore_cnt = 7,
            .flags = {
                /* Schematic already provides external R1=R2=10k pull-ups; internal pull-up adds safety */
                .enable_internal_pullup = 1,
#if SOC_I2C_SUPPORT_SLEEP_RETENTION
                .allow_pd = 1,
#endif
            },
        };
        ESP_RETURN_ON_ERROR(i2c_new_master_bus(&bus_cfg, &s_bus), TAG, "i2c bus init failed");
    }

    if (!s_dev) {
        i2c_device_config_t dev_cfg = {
            .dev_addr_length = I2C_ADDR_BIT_LEN_7,
            .device_address = cfg->i2c_addr,
            .scl_speed_hz = (cfg->scl_speed_hz > 0) ? cfg->scl_speed_hz : 100000U,
        };
        ESP_RETURN_ON_ERROR(i2c_master_bus_add_device(s_bus, &dev_cfg, &s_dev), TAG, "i2c add dev failed");
    }

    uint16_t manuf = 0, devid = 0;
    esp_err_t err = read_reg16(MCP9808_REG_MANUF_ID, &manuf);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "MCP9808 not responding at I2C 0x%02X (SDA=IO%d, SCL=IO%d): %s",
                 cfg->i2c_addr, cfg->sda_io, cfg->scl_io, esp_err_to_name(err));
        return err;
    }
    ESP_RETURN_ON_ERROR(read_reg16(MCP9808_REG_DEVICE_ID, &devid), TAG, "read devid failed");

    if (manuf != MCP9808_EXPECTED_MANUF || ((devid >> 8) & 0xFFU) != MCP9808_EXPECTED_DEVID) {
        ESP_LOGW(TAG, "Unexpected IDs: manuf=0x%04X dev=0x%04X (expected 0x0054 / 0x04xx)", manuf, devid);
    }

    /* Wake first so configuration registers are writable */
    s_cached_cfg_reg = MCP9808_CFG_HYST_1_5C;
    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_CONFIG, s_cached_cfg_reg), TAG, "write cfg failed");
    ESP_RETURN_ON_ERROR(write_reg8(MCP9808_REG_RESOLUTION, (uint8_t)cfg->resolution), TAG, "write res failed");

    /* Wait one initial conversion before optional shutdown */
    vTaskDelay(pdMS_TO_TICKS(conv_time_ms(cfg->resolution)));

    if (cfg->low_power_shutdown_between_reads) {
        ESP_RETURN_ON_ERROR(mcp9808_set_shutdown(true), TAG, "enter shdn failed");
    }

    s_inited = true;
    ESP_LOGI(TAG, "MCP9808 ready at 0x%02X (manuf=0x%04X, rev=0x%02X, res=%d, shdn_cycle=%d)",
             cfg->i2c_addr, manuf, (unsigned)(devid & 0xFFU),
             (int)cfg->resolution, (int)cfg->low_power_shutdown_between_reads);
    return ESP_OK;
}

esp_err_t mcp9808_set_shutdown(bool shutdown)
{
    if (!s_dev) {
        return ESP_ERR_INVALID_STATE;
    }
    if (shutdown) {
        s_cached_cfg_reg |= MCP9808_CFG_SHDN;
    } else {
        s_cached_cfg_reg &= (uint16_t)(~MCP9808_CFG_SHDN);
    }
    return write_reg16(MCP9808_REG_CONFIG, s_cached_cfg_reg);
}

esp_err_t mcp9808_set_alert_window(int16_t high_c100, int16_t low_c100, bool enable_alert_pin)
{
    if (!s_dev) {
        return ESP_ERR_INVALID_STATE;
    }
    bool was_shdn = (s_cached_cfg_reg & MCP9808_CFG_SHDN) != 0;
    if (was_shdn) {
        /* Datasheet: limit/config registers cannot be modified while SHDN=1 */
        ESP_RETURN_ON_ERROR(mcp9808_set_shutdown(false), TAG, "wake for threshold write failed");
    }

    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_T_UPPER, encode_limit_reg(high_c100)), TAG, "write T_UPPER");
    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_T_LOWER, encode_limit_reg(low_c100)), TAG, "write T_LOWER");
    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_T_CRIT, encode_limit_reg((int16_t)(high_c100 + 500))), TAG, "write T_CRIT");

    if (enable_alert_pin) {
        /* Comparator mode, Active-Low open-drain (matches R4 10k pull-up on GPIO12) */
        s_cached_cfg_reg |= MCP9808_CFG_ALERT_CNT;
        s_cached_cfg_reg &= (uint16_t)(~(MCP9808_CFG_ALERT_POL | MCP9808_CFG_ALERT_MOD | MCP9808_CFG_ALERT_SEL));
    } else {
        s_cached_cfg_reg &= (uint16_t)(~MCP9808_CFG_ALERT_CNT);
    }
    ESP_RETURN_ON_ERROR(write_reg16(MCP9808_REG_CONFIG, s_cached_cfg_reg), TAG, "write alert cfg");

    if (was_shdn) {
        ESP_RETURN_ON_ERROR(mcp9808_set_shutdown(true), TAG, "restore shdn");
    }
    return ESP_OK;
}

esp_err_t mcp9808_read(mcp9808_sample_t *out)
{
    ESP_RETURN_ON_FALSE(out != NULL, ESP_ERR_INVALID_ARG, TAG, "null out");
    if (!s_inited || !s_dev) {
        return ESP_ERR_INVALID_STATE;
    }

    if (s_cfg.low_power_shutdown_between_reads) {
        ESP_RETURN_ON_ERROR(mcp9808_set_shutdown(false), TAG, "wake failed");
        vTaskDelay(pdMS_TO_TICKS(conv_time_ms(s_cfg.resolution)));
    }

    uint16_t raw = 0;
    esp_err_t err = read_reg16(MCP9808_REG_T_A, &raw);

    if (s_cfg.low_power_shutdown_between_reads) {
        (void)mcp9808_set_shutdown(true);
    }
    ESP_RETURN_ON_ERROR(err, TAG, "read T_A failed");

    out->flag_t_crit  = (raw & 0x8000U) != 0;
    out->flag_t_upper = (raw & 0x4000U) != 0;
    out->flag_t_lower = (raw & 0x2000U) != 0;

    /* Sign-extend 13-bit two's complement value (bit 12 = sign, LSB = 0.0625 C = 1/16 C) */
    int16_t raw13 = (int16_t)(raw & 0x1FFFU);
    if (raw13 & 0x1000) {
        raw13 |= (int16_t)0xE000;
    }

    out->temp_c = (float)raw13 * 0.0625f;
    /* Exact integer centi-degrees: raw13 * 100 / 16 = raw13 * 25 / 4 with rounding */
    int32_t num = (int32_t)raw13 * 25;
    out->temp_c100 = (int16_t)((num >= 0) ? ((num + 2) / 4) : ((num - 2) / 4));
    return ESP_OK;
}
