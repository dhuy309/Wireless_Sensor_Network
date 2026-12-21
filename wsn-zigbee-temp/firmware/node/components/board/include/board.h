#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "driver/gpio.h"
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* =========================================================================
 * Custom PCB Pinout: ESP32-H2-MINI-1-H4S + MCP9808-E/MS (Altium Schematic)
 * =========================================================================
 * Page 1 & 2: IO0  -> J_LED -> R3 (1k) -> D2 (LedRed) -> GND (Active HIGH)
 * Page 1:     IO9  -> SW2 (BOOT) -> GND with R9 (10k) pull-up (Active LOW)
 * Page 1 & 3: IO10 -> I2C_SDA_IO10 with R1 (10k) pull-up to 3V3
 * Page 1 & 3: IO11 -> I2C_SCL_IO11 with R2 (10k) pull-up to 3V3
 * Page 1 & 3: IO12 -> IO12_Alert <- MCP9808 Pin 3 (ALERT) + R4 (10k) pull-up
 * Page 1 & 4: IO2..IO5 -> J4 Expansion Header (Pin1..Pin4)
 * Page 3:     MCP9808 A2=A1=A0=GND -> 7-bit I2C address 0x18
 * Page 4:     J5 -> Current Measurement Jumper (V_IN_BUS -> LDO_IN RT9080-33G)
 */

#define BOARD_PIN_LED_RED       GPIO_NUM_0
#define BOARD_PIN_BTN_BOOT      GPIO_NUM_9
#define BOARD_PIN_I2C_SDA       GPIO_NUM_10
#define BOARD_PIN_I2C_SCL       GPIO_NUM_11
#define BOARD_PIN_MCP_ALERT     GPIO_NUM_12

/* J4 Expansion Header pins (GPIO2 used as TX timing marker for Test T2/T3/T7) */
#define BOARD_PIN_HDR_P1        GPIO_NUM_2
#define BOARD_PIN_HDR_P2        GPIO_NUM_3
#define BOARD_PIN_HDR_P3        GPIO_NUM_4
#define BOARD_PIN_HDR_P4        GPIO_NUM_5

#define BOARD_MCP9808_I2C_ADDR  0x18U

typedef enum {
    BOARD_BTN_SHORT_PRESS = 1,
    BOARD_BTN_LONG_PRESS  = 2,
} board_btn_event_t;

typedef void (*board_btn_cb_t)(board_btn_event_t ev, void *ctx);

/**
 * @brief Initialize LED, BOOT button, ALERT input, and TX marker pin.
 */
esp_err_t board_init(board_btn_cb_t btn_cb, void *btn_ctx);

/**
 * @brief Set Red LED state directly (true = ON, false = OFF).
 */
void board_led_set(bool on);

/**
 * @brief Pulse Red LED once for duration_ms (non-blocking).
 */
void board_led_pulse(uint32_t duration_ms);

/**
 * @brief Blink Red LED at 4 Hz for seconds (ZCL Identify / visual locate).
 */
void board_led_identify(uint16_t seconds);

/**
 * @brief Read hardware MCP9808 ALERT pin state (true = active/low asserted).
 */
bool board_mcp_alert_is_active(void);

/**
 * @brief Set J4 Header Pin 1 (GPIO2) level for oscilloscope TX/ACK timing measurement.
 */
void board_tx_marker_set(bool high);

/**
 * @brief Poll button state (safe to call from app loop, including wake from light sleep).
 */
void board_poll_button(void);

#ifdef __cplusplus
}
#endif
