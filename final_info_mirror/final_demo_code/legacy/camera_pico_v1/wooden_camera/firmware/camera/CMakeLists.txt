cmake_minimum_required(VERSION 3.12)

# Set board type to Pico W (MUST be before project())
set(PICO_BOARD pico_w)

# Pull in PICO SDK
include(pico_sdk_import.cmake)

project(rp2040_arducam)

pico_sdk_init()

add_executable(arducam_firmware
	arducam/arducam.c
	main.c
)

pico_generate_pio_header(arducam_firmware ${CMAKE_CURRENT_LIST_DIR}/image.pio)

target_link_libraries(arducam_firmware
	pico_stdlib
	hardware_dma
	hardware_i2c
	hardware_pio
	hardware_pwm
	pico_cyw43_arch_lwip_poll
)

target_include_directories(arducam_firmware PUBLIC ${CMAKE_CURRENT_LIST_DIR})
# enable usb output, disable uart output
pico_enable_stdio_usb(arducam_firmware 1)
pico_enable_stdio_uart(arducam_firmware 0)
pico_add_extra_outputs(arducam_firmware)
