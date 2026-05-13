# Wiring

## Power

- All Picos: 5V via USB or 3V3 from a regulated rail. **Do not** power 64
  servos from the Pico's 3V3; use a separate 5–6 V supply rated for at least
  ~5 A peak (each SG90 stalls at ~700 mA). Tie the servo supply ground to
  every Pico's GND.

## I2C bus (single shared bus)

```
 controller & workers (each: Pico W)
 ┌──────────────────┐                  ┌──────────────────┐
 │ GP16 SDA   ──────┼──┬───────────────┤ GP16 SDA         │
 │ GP17 SCL   ──────┼──┼─┬─────────────┤ GP17 SCL         │
 │ GND        ──────┼──┼─┼─────────────┤ GND              │
 └──────────────────┘  │ │             └──────────────────┘
                       │ │
                       4.7 kΩ pull-ups to 3V3 (one each on SDA + SCL,
                       at the controller end of the bus). Strongly
                       recommended — without external pull-ups the bus
                       must run at 10 kHz to be reliable.
```

Both controller and workers use **the same I2C pins (GP16 = SDA, GP17 = SCL)**
on i2c0, so a single breakout/PCB can route all picos identically.

I2C addresses: 0x10, 0x11, 0x12, 0x13 (worker IDs 0..3).

## Servos per worker (16 servos × 4 workers = 64 cells)

Each worker drives 16 hobby servos on GPIO 0..15:

| servo index | column (worker-local) | row | GPIO |
|------------:|----------------------:|----:|-----:|
| 0..7        | 0                     | 0..7| 0..7 |
| 8..15       | 1                     | 0..7| 8..15|

Worker N owns panel columns `2N` and `2N+1`:

| Worker | I2C addr | Panel columns |
|-------:|---------:|--------------:|
| 0      | 0x10     | 0, 1          |
| 1      | 0x11     | 2, 3          |
| 2      | 0x12     | 4, 5          |
| 3      | 0x13     | 6, 7          |

Each servo signal pin connects directly to the corresponding GPIO. Servo VCC
goes to the 5–6 V rail, GND to the common ground.

## Camera Pico W

- Joins the `WoodenMirror` Wi-Fi AP wirelessly (no I2C / GPIO link to the
  controller is required).
- Wired to the Arducam HM01B0 per the original Arducam reference (SCCB on I2C0,
  parallel data via PIO0). See `legacy/camera_pico_v1/` for the original
  Pi reference design — this firmware reuses the same arducam driver
  (`camera/arducam/`).

## Status LEDs

Every Pico flashes its on-board `LED_BUILTIN`:

- Three short bursts at boot, then roughly **once-per-second heartbeat** (~100 ms
  ON each second) whenever firmware is idle.
- Controller and workers are **Pico W**: `LED_BUILTIN` is on the **CYW43**. The
  controller runs `led::begin()` **after** SoftAP init; each worker runs
  `WiFi.mode(WIFI_OFF)` before `led::begin()` so the radio stack powers the lamp
  even though Wi-Fi is not used.
- Brief **solid ON (~200 ms)** also occurs on accepted I2C traffic (workers and
  controller).
- **Camera Pico W** briefly holds the LED steady while `/stream` is active.
