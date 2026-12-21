idf_component_register(
    SRCS "gw_cmd.c"
    INCLUDE_DIRS "include"
    REQUIRES json wsn_proto gw_registry gw_zb
)
