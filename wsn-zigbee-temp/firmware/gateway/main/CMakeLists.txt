idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES nvs_flash esp_driver_gpio freertos esp_timer gw_wifi gw_time gw_registry gw_zb gw_uplink
)
