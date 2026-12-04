set(MTB_PROTOCOL_DIR "${CMAKE_CURRENT_LIST_DIR}/../../protocol")

idf_component_register(
    SRCS
        "mtb_main.c"
        "mtb_shared_state.c"
        "mtb_task_serial.c"
        "mtb_task_sensors.c"
        "mtb_task_esc.c"
        "mtb_task_safety.c"
        "${MTB_PROTOCOL_DIR}/mtb_protocol.c"
        "${MTB_PROTOCOL_DIR}/mtb_messages.c"
        "${MTB_PROTOCOL_DIR}/mtb_safety_policy.c"
    INCLUDE_DIRS
        "include"
        "${MTB_PROTOCOL_DIR}"
    REQUIRES
        esp_common
        esp_driver_uart
        esp_system
        esp_timer
        freertos
        log
)
