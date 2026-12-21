idf_component_register(
    SRCS "gw_wifi.c"
    INCLUDE_DIRS "include"
    REQUIRES esp_wifi esp_netif esp_event esp_coex gw_time freertos
)
