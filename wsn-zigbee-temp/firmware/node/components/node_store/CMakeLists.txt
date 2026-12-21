idf_component_register(
    SRCS "node_store.c"
    INCLUDE_DIRS "include"
    REQUIRES nvs_flash wsn_proto
)
