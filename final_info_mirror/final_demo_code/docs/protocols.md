# Protocols

Three protocols are in play. They are kept deliberately simple so each layer
can be unit-tested in pure Python (`tests/sim/`).

## 1. Angle palette (shared by everyone)

Servo angles are stored as an index 0..6 into:

```
0 = -30°
1 =   0°
2 =  30°  (white)
3 =  60°
4 =  90°  (default)
5 = 120°
6 = 150°  (black)
```

The whole palette is used by the testing UI ("set" + "fill" + "sweep").
The camera-derived grid only ever uses indices 2..6 (white..black).

## 2. Controller <-> worker (I2C)

Bus: **SDA = GP16, SCL = GP17 on the controller** (same pins on each worker).
100 kHz default (bumpable to 400 kHz). Worker addresses are
`0x10 + WORKER_ID` for `WORKER_ID` in 0..3.

Every transaction is `[CMD][...payload][XOR_CHECKSUM_OF_BODY]`.

| CMD     | Length (bytes) | Payload                                                       |
|---------|----------------|----------------------------------------------------------------|
| `0x01` SET_ALL  | 18 | 16 angle indices: `col0_row0..7` then `col1_row0..7`        |
| `0x02` SET_ONE  |  5 | `col_in_worker (0/1)`, `row (0..7)`, `angle_idx (0..6)`     |
| `0x03` PING     |  2 | (none — checksum byte equals the command byte)              |
| `0x04` BLINK    |  4 | duration_ms_high, duration_ms_low                           |

Worker -> controller: when read, the worker returns one byte (`0x01` if alive).
Bad checksum or wrong length -> message dropped and `bad++`.

## 3. UI <-> controller (WebSocket on port 81)

### Text commands the UI sends

| Command           | Effect                                                                |
|-------------------|------------------------------------------------------------------------|
| `ping`            | controller replies `pong`                                              |
| `default`         | grid filled with index 4 (90°), broadcast updated grid                 |
| `fill N`          | grid filled with angle index `N` (0..6)                                |
| `set R C IDX`     | one cell test: row `R`, col `C`, angle index `IDX`                     |
| `pattern wave\|gradient\|ripple\|checker\|stop` | live pattern                  |
| `sweep on\|off`   | start / stop one-servo-at-a-time full-range sweep                      |
| `speed N`         | pattern step interval in ms (20..5000)                                 |
| `scan`            | re-probe the four workers                                              |
| `status`          | reply with stats (frames, fails, mode, speed, clients, workers)        |
| `blink N`         | every worker briefly turns its LED solid for N ms                      |

### Binary frame from camera processing

`0xFE` followed by 64 angle indices in row-major order (65 bytes total).
Sent only when the camera tab is actively pulling frames.

### Text broadcasts from controller

- `grid:r0c0,r0c1,...,r7c7` — full 64-value snapshot whenever the grid changes
- `status:frames=...,fails=...,mode=...,speed=...,clients=...`
- `workers:0=1,1=1,2=0,3=1` — per-worker liveness
- `sweep:col=...,row=...,angle=...` — current sweep position

## 4. Camera (Pico W) HTTP server (port 80)

Joins the WoodenMirror AP as a station, gets a DHCP IP. Endpoints:

- `GET /` — tiny HTML viewer
- `GET /snapshot` — single 8-bpp grayscale BMP (96 × 96)
- `GET /stream` — `multipart/x-mixed-replace; boundary=mjpg` BMP frames (used
  by the wooden mirror UI)
- `GET /info` — JSON `{resolution, frame_id, clients_stream}`

Browsers natively render multipart BMP streams via `<img src="/stream">` —
that is exactly what the UI does when you press "Connect Camera".
