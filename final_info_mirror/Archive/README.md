# Wooden Mirror

A 64-cell mechanical "mirror": each cell is a hobby servo whose angle (from
-30° to 150° in 30° steps) determines what the cell shows. A controller
Pico W hosts its own Wi-Fi access point and serves a web UI; the user (phone
or laptop) joins that AP, opens the UI, and either drives cells manually,
plays back a built-in pattern, or hooks up the camera Pico for live
video-to-mirror translation.

## Hardware

| Role          | Board               | Count | Notes                                 |
|---------------|---------------------|------:|---------------------------------------|
| Controller    | Raspberry Pi Pico W | 1     | hosts AP, UI, WebSocket, I2C master   |
| Worker        | Raspberry Pi Pico W | 4     | each drives 16 servos via I2C slave   |
| Camera        | Raspberry Pi Pico W | 1     | Arducam HM01B0; joins AP, serves MJPEG|
| Servos (SG90) | —                   | 64    | 8 rows × 8 cols                       |

Wiring details, pin maps, and power notes live in
[docs/wiring.md](docs/wiring.md).

## Architecture

```mermaid
graph LR
  Phone[Phone or Laptop] -- HTTP / WebSocket --> Controller[Controller Pico W AP 192.168.4.1]
  Phone -- HTTP MJPEG --> Camera[Camera Pico W]
  Camera -- joins AP --> Controller
  Controller -- I2C --> W0[Worker 0 cols 0,1]
  Controller -- I2C --> W1[Worker 1 cols 2,3]
  Controller -- I2C --> W2[Worker 2 cols 4,5]
  Controller -- I2C --> W3[Worker 3 cols 6,7]
  W0 --> Servos0[16 servos GPIO 0..15]
  W1 --> Servos1[16 servos GPIO 0..15]
  W2 --> Servos2[16 servos GPIO 0..15]
  W3 --> Servos3[16 servos GPIO 0..15]
```

Key idea: heavy data (camera frames) flows **directly** from the camera Pico
to the phone, peer-to-peer over the AP. The controller AP only carries the
small UI bundle (~8 KB gzipped) and tiny WebSocket commands, so a phone can
connect and load the UI in well under a second even on weak hardware.

## Repo layout

```
wood_mirror_final/
├── controller/   Arduino sketch (Pico W) — AP + UI + WebSocket + I2C master
├── worker/       Arduino sketch (Pico W) — 16 servos + I2C slave
├── camera/       Pico SDK C (Pico W)      — HM01B0 + HTTP/MJPEG server
├── ui/           HTML/JS/CSS sources + build.py (gzips into controller)
├── tests/        Python unit + simulated end-to-end + HIL tools
├── scripts/      build_all.sh, upload_controller.sh
├── docs/         wiring.md, protocols.md, flashing.md
└── legacy/       Previous code, kept for reference
```

## Quick start

1. **Build everything:**
   ```
   ./scripts/build_all.sh
   ```
   ([docs/flashing.md](docs/flashing.md) walks through the individual steps.)
2. **Flash the boards** (Pico BOOTSEL + drag .uf2):
   - `build/controller/controller.ino.uf2` -> Controller (Pico W)
   - `build/workerN/worker.ino.uf2`        -> Worker N (Pico W)
   - `camera/build/camera_firmware.uf2`    -> Camera (Pico W)
3. **Power up.** All five Picos blink their on-board LEDs.
4. **Join the Wi-Fi:** SSID `WoodenMirror`, password `woodenmirror`.
5. **Open the UI:** <http://192.168.4.1>.
6. **Use it:**
   - **Cells** tab — pick an angle, click any cell. Each click sends a
     `set R C ANGLE_IDX` command to the controller, which dispatches a single
     `CMD_SET_ONE` over I2C to one worker.
   - **Patterns** tab — wave / gradient / ripple / checker run on the
     controller (no per-frame WebSocket traffic).
   - **Sweep** tab — walk through every cell × every angle, one servo at a
     time. Useful for verifying every servo is wired and behaving.
   - **Camera** tab — enter the camera Pico's IP (printed on its USB serial
     during boot, typically `192.168.4.2`), press **Connect Camera**. The UI
     pulls MJPEG directly from the camera, downsamples each frame to 8×8 in
     the browser, maps grayscale to angles 30..150° (white..black), and
     streams 64-byte frames to the controller.
   - **Status** tab — `Scan Workers`, `Refresh Status`, `Blink All Workers`.

## Testing

Pure-Python tests (no hardware) live in `tests/`:

```
pip install -r tests/requirements.txt
pytest -v tests/
# 30 passed in 0.07s
```

These cover protocol encoding, palette + grayscale mapping, pattern
generators, and a full simulated UI -> controller -> 4 workers pipeline.
Each test writes JSON evidence to `tests/evidence/`.

When you have at least the controller + one worker on USB, run the
hardware-in-loop scenario:

```
python3 tests/tools/list_serial_ports.py
python3 tests/tools/hil_test.py --worker-port /dev/tty.usbmodem... --worker-id 0
```

This drives the live controller over WebSocket and checks that the worker's
USB-printed servo angles match what the controller asked for, after every
command (`default`, `set`, `fill`, binary frame, `blink`).

For wire-level debugging, you can temporarily flash
[`tests/tools/i2c_loopback_test.ino`](tests/tools/i2c_loopback_test.ino) on a
worker — it simply prints every I2C byte it receives.

## Protocols

See [docs/protocols.md](docs/protocols.md) for the wire formats:

- 7-step angle palette and the camera-side 5-step grayscale mapping
- Controller -> worker I2C commands (`CMD_SET_ALL` / `CMD_SET_ONE` / `CMD_PING`
  / `CMD_BLINK`) with XOR checksum
- WebSocket text + binary commands the UI uses
- Camera HTTP endpoints (`/snapshot`, `/stream`, `/info`)

## Troubleshooting

- **Phone can't load <http://192.168.4.1>**: confirm you're connected to
  `WoodenMirror` (not your home Wi-Fi); reload after a few seconds; check
  the controller's USB serial for the `[AP] IP:` line.
- **Status tab says "Worker N OFFLINE"**: pull-ups in place? GND shared?
  power on the worker? Re-flash the right `worker$ID` binary. Use the loopback
  sniffer sketch to confirm raw bytes.
- **Camera tab is black**: open <http://CAM_IP/info> directly in the browser
  to confirm the camera is up. Often the camera takes a few seconds to join
  the AP.
- **Servos jitter** at the extreme angles: the SG90 servos can't all reach
  exactly -30°/150° depending on linkage; tune `paletteToHardware()` in
  `worker/servo_bank.cpp` if you need to clamp tighter.

## Credits

Camera capture path (Arducam HM01B0 + DMA + PIO) is from Raspberry Pi's
`pico-rp2040-cam` reference, repackaged under `camera/arducam/`. Everything
else is original to this repo.
