idf_component_register(
    SRCS "gw_registry.c"
    INCLUDE_DIRS "include"
    REQUIRES wsn_proto gw_time freertos esp_timer
)
