# controller_i2c_test — minimal I2C-only controller

Stripped-down version of `controller/` with **no Wi-Fi, no AP, no WebSocket, no
embedded UI**. Boots straight into the same I2C protocol the full controller
uses and exposes a USB-serial CLI so the host can drive the bus directly.

This sketch exists to prove I2C correctness on a 2-Pico bench (one controller
+ one worker), independent of the full firmware's networking stack.

## Hardware

| signal | controller pin | worker pin |
|--------|---------------:|-----------:|
| SDA    | GP16           | GP16       |
| SCL    | GP17           | GP17       |
| GND    | GND            | GND        |

Pull-ups: 4.7 kΩ from each of SDA / SCL up to 3V3 at the controller end. With
external pull-ups the bus runs at 100 kHz; if you only have the Pico's
internal pull-ups, drop `I2C_CLOCK_HZ` in `config.h` to 10000 (10 kHz).

## Build / flash

```sh
# Plain Pico (no Wi-Fi, single sketch directory)
arduino-cli compile --fqbn rp2040:rp2040:rpipico \
    --output-dir build/controller_i2c_test controller_i2c_test/

# Pico W (needs the cyw43 driver linked, hence the IPv4 stack option)
arduino-cli compile --fqbn rp2040:rp2040:rpipicow:ipbtstack=ipv4only \
    --output-dir build/controller_i2c_test_picow controller_i2c_test/

# Drag-and-drop the .uf2 onto the RPI-RP2 mass-storage drive while the Pico
# is held in BOOTSEL.
```

## Serial CLI

Open the controller's serial port at 115200 baud. Commands:

| command           | effect                                                       |
|-------------------|--------------------------------------------------------------|
| `ping`            | reply `pong`                                                 |
| `status`          | print `frames`, `fails`, alive workers                       |
| `scan`            | re-probe the bus (workers 0x10..0x13)                        |
| `default`         | grid → all 90°, broadcast `SET_COL` to all alive workers     |
| `fill N`          | grid → all `ANGLE_DEG[N]`, broadcast                         |
| `set R C IDX`     | single cell, send `SET_ONE`                                  |
| `pattern NAME`    | run `wave`, `gradient`, `ripple`, `checker`, or `stop`       |
| `sweep on` / `off`| one-cell-at-a-time full-range sweep                          |
| `blink MS`        | broadcast `CMD_BLINK` so all workers flash their LED         |
| `speed MS`        | pattern step interval                                        |

## Verification

`tests/tools/i2c_evidence.py` drives this sketch + a worker over USB serial,
runs 8 deterministic steps, and asserts the worker reports the expected:

- `rx` counter increment (a frame arrived)
- `bad` counter staying flat (no checksum errors / truncations)
- `lastCmd` matching the expected opcode (correct command parsed)
- `servos[]` matching the expected angles (correct payload applied)

Latest passing run: `tests/evidence/i2c_evidence.json` — 8/8 steps, 0 bad
frames over ~120 transactions at 100 kHz with 4.7 kΩ pull-ups.
