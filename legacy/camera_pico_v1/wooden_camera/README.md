# 🪵 Wooden Mirror Wireless

A high-performance wireless bridge between a Raspberry Pi Pico W + Arducam HM01B0 and an 8x8 servo-controlled "Wooden Mirror".

---

## 🚀 Overview

This project enables real-time video streaming from a standalone battery-powered camera to a web-based GUI and a physical mechanical mirror. It uses a custom **UDP Chunking Protocol** to stream 96x96 grayscale video over WiFi with high stability and minimal latency, bypassing the limitations of restricted university networks.

## 🏗️ System Architecture

The data flows through four distinct stages:

1.  **Capture (Pico W Camera)**: Captures 324x244 raw grayscale data, downsamples it to 96x96, and transmits it via UDP.
2.  **Bridge (Python Server)**: Receives UDP chunks, reassembles frames, and hosts a Flask server for MJPEG streaming and API control.
3.  **UI (Web Browser)**: Displays the live video, processes each frame into an 8x8 grid, and sends control data back to the bridge.
4.  **Mirror (Pico W Controller)**: Receives 8x8 grid data via USB Serial and moves 64 servos to match the image.

```mermaid
graph LR
    A[Pico W Camera] -- UDP Chunks --> B[Python Bridge]
    B -- MJPEG Stream --> C[Web Dashboard]
    C -- 8x8 Grid API --> B
    B -- USB Serial --> D[Mirror Controller]
```

---

## 📡 How It Works

### 1. Camera Firmware (`firmware/camera/`)
*   **DMA Capture**: Uses the Pico's DMA and PIO to capture raw parallel data from the HM01B0 sensor at 324x244 resolution.
*   **Processing**:
    *   **Downsampling**: The image is reduced to 162x122 by skipping alternate pixels/lines.
    *   **Cropping**: A 96x96 center region is extracted to minimize transmission overhead.
*   **UDP Chunking**: To fit within the 1500-byte MTU, the 9216-byte frame is split into **7 chunks** (~1400 bytes each).
*   **Packet Header**: Each UDP packet starts with a 4-byte header:
    *   `0x55, 0xAA`: Sync bytes.
    *   `Frame ID`: Increments per full frame.
    *   `Chunk Index`: 0 to 6.

### 2. Bridge Server (`bridge.py`)
*   **Asynchronous Reassembly**: A background thread listens for UDP packets. It uses a bitmask to track which chunks of a specific `Frame ID` have arrived. Only once all 7 chunks are present is the frame decoded.
*   **MJPEG Encoder**: Reassembled frames are converted to JPEG on-the-fly and streamed to the browser via an HTTP multipart response.
*   **Serial Gateway**: Acts as a middleman, receiving 8x8 grid updates from the UI via JSON and relaying them to the hardware via a binary serial protocol (`0xFF` followed by 8 bytes of row data).

### 3. Web Dashboard (`index.html` + `app.js`)
*   **Vision Pipeline**: Instead of processing on the Pico, the browser uses an **offscreen canvas** to downscale the 96x96 video to exactly 8x8.
*   **Luminance Thresholding**: Each of the 64 pixels is converted to grayscale (ITU-R BT.601) and compared against a user-adjustable threshold to determine if the tile should be "Black" (180°) or "White" (0°).
*   **Control Loop**: The UI sends these 8x8 updates back to the bridge at a configurable interval (default 5-10 FPS).

---

## 📂 Project Structure

```text
wooden_camera/
├── firmware/
│   ├── camera/      # Pico W Camera Firmware (C/Pico SDK)
│   └── mirror/      # Pico W Servo Controller (Arduino/C++)
├── bridge.py        # Python Flask + UDP Bridge Server
├── index.html       # Web Dashboard
├── app.js           # Frontend Logic & Image Processing
├── style.css        # Premium UI Styling
└── image_processor.js # 8x8 Grid Processing Engine
```

---

## 🛠️ Setup & Usage

### 1. Camera Setup
1.  Navigate to `firmware/camera/`.
2.  Update `WIFI_SSID` and `TARGET_IP` (your computer's IP) in `main.c`.
3.  Build and flash the firmware to the Pico W.
4.  The onboard LED will blink while connecting and stay solid when connected.

### 2. Bridge Setup
1.  Install dependencies: `pip install flask flask-cors numpy opencv-python pyserial`.
2.  Run the bridge: `python3 bridge.py`.
3.  The bridge listens on UDP port `8888` for the camera and HTTP port `5123` for the UI.

### 3. Web Dashboard
1.  Open `index.html` in a modern browser.
2.  Ensure the **Bridge URL** matches your bridge's location (default `localhost:5123`).
3.  Click **Connect** to initialize the serial link to the Mirror.
4.  Click **Start Camera** to see the live feed and begin the 8x8 mechanical reflection.

---

## 🛡️ License
MIT License. Created for the Blink / Research project.
