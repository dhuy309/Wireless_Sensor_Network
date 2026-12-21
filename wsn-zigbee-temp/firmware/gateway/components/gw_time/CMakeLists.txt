idf_component_register(
    SRCS "gw_time.c"
    INCLUDE_DIRS "include"
    REQUIRES esp_netif esp_timer
)
