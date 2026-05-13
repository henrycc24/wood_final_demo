cmake_minimum_required(VERSION 3.13)

set(PICO_BOARD pico_w)

include(pico_sdk_import.cmake)

project(wooden_mirror_camera C CXX ASM)

pico_sdk_init()

add_executable(camera_firmware
    main.c
    bmp.c
    http_server.c
    arducam/arducam.c
)

pico_generate_pio_header(camera_firmware ${CMAKE_CURRENT_LIST_DIR}/image.pio)

target_include_directories(camera_firmware PUBLIC ${CMAKE_CURRENT_LIST_DIR})

target_link_libraries(camera_firmware
    pico_stdlib
    hardware_dma
    hardware_i2c
    hardware_pio
    hardware_pwm
    pico_cyw43_arch_lwip_threadsafe_background
)

pico_enable_stdio_usb(camera_firmware 1)
pico_enable_stdio_uart(camera_firmware 0)
pico_add_extra_outputs(camera_firmware)
