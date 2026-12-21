idf_component_register(
    SRCS "gw_zb.c"
    INCLUDE_DIRS "include"
    REQUIRES wsn_proto gw_registry gw_time freertos esp_timer nvs_flash
)
