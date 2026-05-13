# Pico W Camera Firmware

This firmware handles real-time image capture from the Arducam HM01B0 and streams it over WiFi via UDP.

## 🛠️ Build Instructions

1.  **Initialize Environment**: Ensure you have the [Pico SDK](https://github.com/raspberrypi/pico-sdk) installed and `PICO_SDK_PATH` set.
2.  **Configure**:
    ```bash
    mkdir build
    cd build
    cmake ..
    ```
3.  **Compile**:
    ```bash
    make -j4
    ```
4.  **Flash**: Hold the **BOOTSEL** button on the Pico W, plug it in, and copy `arducam_firmware.uf2` to the `RPI-RP2` drive.

## 🔬 Technical Details

### Image Pipeline
*   **Resolution**: 324x244 raw grayscale.
*   **DMA/PIO**: The HM01B0 sends data via a parallel interface. We use PIO to sample the clock and data lines, and DMA to move data into memory without CPU intervention.
*   **Downsampling**: We perform a 2x downsample (162x122) by skipping every other pixel and line.
*   **Cropping**: A 96x96 center crop is performed to reduce the payload to 9216 bytes.

### 📡 Wireless Protocol (UDP)
*   **SSID/Target**: Configuration is hardcoded in `main.c` (WIFI_SSID, TARGET_IP).
*   **Chunking**: To stay under the MTU (typically 1500 bytes), the image is split into **7 chunks** of 1400 bytes each.
*   **Header (4 bytes)**:
    1.  `0x55` (Sync 1)
    2.  `0xAA` (Sync 2)
    3.  `Frame ID`: Sequence number.
    4.  `Chunk Index`: 0-6.
*   **Reliability**: Between chunks, a small delay (`sleep_us(100)`) is used to prevent overrunning the CYW43439 buffer.

## 📌 Pinout
Refer to `main.c` and the `pico_sdk` configurations for the Arducam HM01B0 header connections.
