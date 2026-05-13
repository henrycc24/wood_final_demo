# Wooden Mirror

A 64-cell mechanical "mirror": each cell is an SG90 servo at one of **five**
hardware angles (**30°, 60°, 90°, 120°, 150°**, indices `0..4`). A controller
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
small UI bundle (~25 KB inlined HTML/CSS/JS in one `/` GET) plus tiny WebSocket
traffic, so a phone can connect quickly even on weak hardware.

## Repo layout

```
wood_mirror_final/
├── controller/   Arduino sketch (Pico W) — AP + UI + WebSocket + I2C master
├── worker/       Arduino sketch (Pico W)  — 16 servos + I2C slave
├── camera/       Pico SDK C (Pico W)      — HM01B0 + HTTP/MJPEG server
├── ui/           HTML/JS/CSS sources; `python3 ui/build.py` → `controller/ui_assets.h`
├── tests/        Python unit + simulated end-to-end + HIL tools
├── scripts/      build_all.sh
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
3. **Power up.** On every **Pico W** (controller and workers): three short boot
   blinks, then roughly **once-per-second heartbeat** (~100 ms on per second).
   The **CYW43** must be initialized first — on the controller that happens when
   the SoftAP comes up (`ap_server::begin()` before `led::begin()`); on workers,
   firmware calls `WiFi.mode(WIFI_OFF)` before the LED heartbeat starts.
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
```

These cover protocol encoding, SG90 PWM math, inlined UI bundles, grayscale
mapping, patterns, and a simulated UI → controller → four-worker pipeline.
Each run refreshes evidence JSON under `tests/evidence/`.

**Wi‑Fi hardware-in-loop** — controller hosts AP, laptop joins:

```
python3 tests/tools/list_serial_ports.py
python3 tests/tools/hil_test.py --worker-port /dev/tty.usbmodem... --worker-id 0
```

**Bench / USB‑serial checks** — I2C test controller + worker (`two_pico_*` sketches)
and no AP required:

```
python3 tests/tools/two_pico_smoketest.py \\
  --controller-port /dev/tty.usbmodem... --worker-port /dev/tty.usbmodem... --worker-id 0
python3 tests/tools/i2c_evidence.py --controller-port ... --worker-port ...
python3 tests/tools/verify_servo_pwm.py \\
  --controller-port ... --worker-port ... --worker-id 0   # writes servo_pwm_hil.json
```

For wire-level debugging, you can temporarily flash
[`tests/tools/i2c_loopback_test.ino`](tests/tools/i2c_loopback_test.ino) on a
worker — it simply prints every I2C byte it receives.

## Protocols

See [docs/protocols.md](docs/protocols.md) for the wire formats:

- 5-level SG90 palette (indices 0..4) plus camera grayscale bins 0..4
- Controller → worker I2C commands (`CMD_SET_COL` / `CMD_SET_ONE` / `CMD_PING`
  / `CMD_BLINK`) with XOR checksum
- WebSocket text + binary commands the UI uses
- Camera HTTP endpoints (`/snapshot`, `/stream`, `/info`)

## Troubleshooting

- **Phone can't load <http://192.168.4.1>**: confirm you're connected to
  `WoodenMirror` (not your home Wi-Fi); reload after a few seconds; check
  the controller's USB serial for the `[AP] IP:` line.
- **UI header loads but Cells grid stays black**: firmware now serves JS/CSS
  inlined in one page — reload. If `/api/status` works in Safari/Chrome but
  the canvas is empty, inspect the JS console once on desktop.
- **Status tab says "Worker N OFFLINE"**: pull-ups in place? GND shared?
  power on the worker? Re-flash the right `worker$ID` binary. Use the loopback
  sniffer sketch to confirm raw bytes.
- **Camera tab is black**: open <http://CAM_IP/info> directly in the browser
  to confirm the camera is up. Often the camera takes a few seconds to join
  the AP.
- **Servos jitter**: pulses use **1000–2000 µs ↔ 0–180°** (SG90 datasheet);
  firmware only spans **30–150°** (narrower pulse range). Narrow further by
  editing `SERVO_PULSE_*` macros in `worker/config.h`.

## Credits

Camera capture path (Arducam HM01B0 + DMA + PIO) is from Raspberry Pi's
`pico-rp2040-cam` reference, repackaged under `camera/arducam/`. Everything
else is original to this repo.
