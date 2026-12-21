#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "driver/gpio.h"
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @file mcp9808.h
 * @brief Microchip MCP9808-E/MS Digital Temperature Sensor Driver (ESP-IDF i2c_master)
 *
 * Key Datasheet Specs (DS25095A):
 *  - Accuracy: +/-0.25 C (typical) from -40 C to +125 C, +/-0.5 C (max)
 *  - Resolution: programmable 0.5 C, 0.25 C, 0.125 C, 0.0625 C (12-bit + sign)
 *  - Operating current: 200 uA (typical active), 0.1 uA (typical shutdown SHDN=1)
 *  - I2C address: 0x18 when A2=A1=A0=GND (as wired on custom PCB Page 3)
 */

typedef enum {
    MCP9808_RES_0_5C    = 0x00, /* t_conv = 30 ms  */
    MCP9808_RES_0_25C   = 0x01, /* t_conv = 65 ms  */
    MCP9808_RES_0_125C  = 0x02, /* t_conv = 130 ms */
    MCP9808_RES_0_0625C = 0x03, /* t_conv = 250 ms */
} mcp9808_resolution_t;

typedef struct {
    gpio_num_t sda_io;
    gpio_num_t scl_io;
    uint8_t    i2c_addr;        /* 0x18 on schematic */
    uint32_t   scl_speed_hz;    /* e.g. 100000 (100 kHz) */
    mcp9808_resolution_t resolution;
    bool       low_power_shutdown_between_reads; /* Set SHDN=1 (0.1 uA) when idle */
} mcp9808_config_t;

typedef struct {
    int16_t temp_c100;          /* Ambient temperature in 0.01 degC */
    float   temp_c;             /* Ambient temperature in degC */
    bool    flag_t_crit;        /* T_A >= T_CRIT */
    bool    flag_t_upper;       /* T_A >  T_UPPER */
    bool    flag_t_lower;       /* T_A <  T_LOWER */
} mcp9808_sample_t;

/**
 * @brief Initialize I2C master bus (with sleep allow_pd support), verify
 *        Manufacturer ID (0x0054) & Device ID (0x04xx), and configure resolution.
 */
esp_err_t mcp9808_init(const mcp9808_config_t *cfg);

/**
 * @brief Program hardware comparator thresholds T_UPPER, T_LOWER, T_CRIT
 *        and enable active-low open-drain ALERT output (connected to GPIO12).
 */
esp_err_t mcp9808_set_alert_window(int16_t high_c100, int16_t low_c100, bool enable_alert_pin);

/**
 * @brief Perform temperature reading. If low_power_shutdown_between_reads is true,
 *        wakes sensor from SHDN, waits conversion period (allowing FreeRTOS tickless
 *        light sleep), reads T_A, and puts sensor back to 0.1 uA shutdown.
 */
esp_err_t mcp9808_read(mcp9808_sample_t *out);

/**
 * @brief Explicitly enter or exit MCP9808 0.1 uA shutdown mode.
 */
esp_err_t mcp9808_set_shutdown(bool shutdown);

#ifdef __cplusplus
}
#endif
