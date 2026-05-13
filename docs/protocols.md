# Protocols

Three protocols are in play. They are kept deliberately simple so each layer
can be unit-tested in pure Python (`tests/sim/`).

## 1. Angle palette (shared by everyone)

Servo angles are SG90 **hardware degrees** referenced by index `0..4`:

```
0 = 30°   (palette “white” / brightest camera bin)
1 = 60°
2 = 90°   (default / neutral)
3 = 120°
4 = 150°  (palette “black” / darkest camera bin)
```

The UI, patterns, and serial/WebSocket commands use these indices. The
camera grayscale mapping fills the full palette (indices 0 through 4).

**PWM (workers):** pulses are derived from the SG90 datasheet window
**1000 µs = 0°, 2000 µs = 180°**, linear in degree. For this palette the
nominal pulse widths are 1167 / 1333 / 1500 / 1667 / 1833 µs at 50 Hz; see
`tests/test_servo_bank_pwm.py` and `tests/evidence/servo_bank_pwm_mapping.json`.

## 2. Controller <-> worker (I2C)

Bus: **SDA = GP16, SCL = GP17** on the controller **and** each worker (shared
breakout). Default 100 kHz. Worker addresses are `0x10 + WORKER_ID` for
`WORKER_ID` in `0..3`.

Every write from the controller ends with an 8-bit XOR checksum over all
preceding bytes in the frame.

| CMD     | Length (bytes) | Payload |
|---------|----------------|---------|
| `0x01` SET_COL | 11 | `col_in_worker (0/1)`, eight `angle_idx` bytes, checksum |
| `0x02` SET_ONE |  5 | `col_in_worker`, `row`, `angle_idx`, checksum |
| `0x03` PING    |  2 | (checksum byte equals CMD) |
| `0x04` BLINK   |  4 | `duration_ms` high/low, checksum |

Worker -> controller: when read during a ping, the worker returns `0x01`
(alive).

## 3. UI <-> controller (HTTP + WebSocket on port 81)

The controller serves **one inlined HTML document** over HTTP (:80): there are
no separate `/app.js` fetches — the phone loads `/` once and executes embedded
scripts.

### Text commands the UI sends (WS or `/api/cmd?c=` fallback)

| Command | Effect |
|---------|--------|
| `ping` | `pong` |
| `default` | all cells index 2 → 90° |
| `fill N` | fill with index `N` (`0..4`) |
| `set R C IDX` | one cell |
| `pattern …` / `sweep …` | as before |
| `blink N` | workers hold LED on for N ms |

### Binary frame from camera processing

`0xFE` + 64 angle indices (65 bytes), WS-only.

### Text broadcasts

Unchanged: `grid:…`, `status:…`, `workers:…`, `sweep:…`.

## 4. Camera (Pico W) HTTP server (port 80)

Unchanged from prior docs: `/stream` MJPEG/BMP, `/info`, etc.
