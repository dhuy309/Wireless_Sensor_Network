#include "board.h"
#include "esp_log.h"
#include "esp_sleep.h"
#include "esp_timer.h"

static const char *TAG = "board";

static board_btn_cb_t s_btn_cb = NULL;
static void *s_btn_ctx = NULL;
static esp_timer_handle_t s_led_timer = NULL;
static uint32_t s_identify_ticks_left = 0;
static bool s_led_state = false;

static bool s_btn_pressed = false;
static bool s_btn_long_fired = false;
static int64_t s_btn_press_us = 0;

static void led_timer_cb(void *arg)
{
    (void)arg;
    if (s_identify_ticks_left > 0) {
        s_identify_ticks_left--;
        s_led_state = !s_led_state;
        gpio_set_level(BOARD_PIN_LED_RED, s_led_state ? 1 : 0);
        if (s_identify_ticks_left > 0) {
            esp_timer_start_once(s_led_timer, 125000); /* 125 ms -> 4 Hz blink */
        } else {
            s_led_state = false;
            gpio_set_level(BOARD_PIN_LED_RED, 0);
        }
    } else {
        s_led_state = false;
        gpio_set_level(BOARD_PIN_LED_RED, 0);
    }
}

esp_err_t board_init(board_btn_cb_t btn_cb, void *btn_ctx)
{
    s_btn_cb = btn_cb;
    s_btn_ctx = btn_ctx;

    /* Output pins: LED_RED (GPIO0) and J4 Pin1 TX marker (GPIO2) */
    gpio_config_t out_cfg = {
        .pin_bit_mask = (1ULL << BOARD_PIN_LED_RED) | (1ULL << BOARD_PIN_HDR_P1),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&out_cfg));
    gpio_set_level(BOARD_PIN_LED_RED, 0);
    gpio_set_level(BOARD_PIN_HDR_P1, 0);

    /* Input pins: BOOT button (GPIO9, R9 10k external pull-up) and MCP9808 ALERT (GPIO12, R4 10k pull-up) */
    gpio_config_t in_cfg = {
        .pin_bit_mask = (1ULL << BOARD_PIN_BTN_BOOT) | (1ULL << BOARD_PIN_MCP_ALERT),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&in_cfg));

#ifdef CONFIG_PM_ENABLE
    /* Allow BOOT button or MCP9808 hardware ALERT pin to wake Sleepy End Device from Light Sleep */
    gpio_wakeup_enable(BOARD_PIN_BTN_BOOT, GPIO_INTR_LOW_LEVEL);
    gpio_wakeup_enable(BOARD_PIN_MCP_ALERT, GPIO_INTR_LOW_LEVEL);
    esp_sleep_enable_gpio_wakeup();
#endif

    const esp_timer_create_args_t targs = {
        .callback = led_timer_cb,
        .name = "led_tmr",
    };
    ESP_ERROR_CHECK(esp_timer_create(&targs, &s_led_timer));

    ESP_LOGI(TAG, "PCB init OK (LED=IO%d, BOOT=IO%d, SDA=IO%d, SCL=IO%d, ALERT=IO%d)",
             BOARD_PIN_LED_RED, BOARD_PIN_BTN_BOOT,
             BOARD_PIN_I2C_SDA, BOARD_PIN_I2C_SCL, BOARD_PIN_MCP_ALERT);
    return ESP_OK;
}

void board_led_set(bool on)
{
    s_identify_ticks_left = 0;
    if (s_led_timer) {
        esp_timer_stop(s_led_timer);
    }
    s_led_state = on;
    gpio_set_level(BOARD_PIN_LED_RED, on ? 1 : 0);
}

void board_led_pulse(uint32_t duration_ms)
{
    if (s_identify_ticks_left > 0) {
        return; /* Identify blink takes priority */
    }
    if (s_led_timer) {
        esp_timer_stop(s_led_timer);
        s_led_state = true;
        gpio_set_level(BOARD_PIN_LED_RED, 1);
        esp_timer_start_once(s_led_timer, (uint64_t)duration_ms * 1000ULL);
    }
}

void board_led_identify(uint16_t seconds)
{
    if (!s_led_timer || seconds == 0) {
        board_led_set(false);
        return;
    }
    esp_timer_stop(s_led_timer);
    s_identify_ticks_left = (uint32_t)seconds * 8U;
    s_led_state = true;
    gpio_set_level(BOARD_PIN_LED_RED, 1);
    esp_timer_start_once(s_led_timer, 125000);
}

bool board_mcp_alert_is_active(void)
{
    /* MCP9808 ALERT output is active-low open-drain with R4 10k pull-up */
    return gpio_get_level(BOARD_PIN_MCP_ALERT) == 0;
}

void board_tx_marker_set(bool high)
{
    gpio_set_level(BOARD_PIN_HDR_P1, high ? 1 : 0);
}

void board_poll_button(void)
{
    bool down = (gpio_get_level(BOARD_PIN_BTN_BOOT) == 0);
    int64_t now = esp_timer_get_time();

    if (down && !s_btn_pressed) {
        s_btn_pressed = true;
        s_btn_long_fired = false;
        s_btn_press_us = now;
    } else if (down && s_btn_pressed) {
        if (!s_btn_long_fired && (now - s_btn_press_us) >= 3000000LL) {
            s_btn_long_fired = true;
            if (s_btn_cb) {
                s_btn_cb(BOARD_BTN_LONG_PRESS, s_btn_ctx);
            }
        }
    } else if (!down && s_btn_pressed) {
        int64_t held_us = now - s_btn_press_us;
        s_btn_pressed = false;
        if (!s_btn_long_fired && held_us >= 40000LL) {
            if (s_btn_cb) {
                s_btn_cb(BOARD_BTN_SHORT_PRESS, s_btn_ctx);
            }
        }
    }
}
