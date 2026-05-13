# Build & test evidence

Captured on the developer's macOS workstation.

## Toolchain

- `arduino-cli 1.4.1` with core `rp2040:rp2040` 5.5.1
- `cmake 4.3.2` + Pico SDK at `~/.pico-sdk/sdk/2.2.0`
- `python3` (pytest 8.4.2)

## UI bundle

`python3 ui/build.py` -> `controller/ui_assets.h` (52 325 bytes header,
8 366 bytes of gzipped UI embedded in PROGMEM).

## Firmware compile results

| Target                | FQBN                       | Flash usage      | Static RAM      | Output                             |
|-----------------------|----------------------------|------------------|-----------------|------------------------------------|
| Controller (Pico W)   | `rp2040:rp2040:rpipicow`   | 447 752 / 2 093 056 (21%) | 73 716 / 262 144 (28%) | `build/controller/controller.ino.uf2` (~909 KB) |
| Worker 0 (Pico W)     | `rp2040:rp2040:rpipicow` `-DWORKER_ID=0` | 333 448 / 2 093 056 (15%) | 71 232 / 262 144 (27%) | `build/worker0/worker.ino.uf2` (~685 KB) |
| Worker 1 (Pico W)     | `rp2040:rp2040:rpipicow` `-DWORKER_ID=1` | 333 448 / 2 093 056 (15%) | 71 232 / 262 144 (27%) | `build/worker1/worker.ino.uf2` (~685 KB) |
| Worker 2 (Pico W)     | `rp2040:rp2040:rpipicow` `-DWORKER_ID=2` | 333 448 / 2 093 056 (15%) | 71 232 / 262 144 (27%) | `build/worker2/worker.ino.uf2` (~685 KB) |
| Worker 3 (Pico W)     | `rp2040:rp2040:rpipicow` `-DWORKER_ID=3` | 333 448 / 2 093 056 (15%) | 71 232 / 262 144 (27%) | `build/worker3/worker.ino.uf2` (~685 KB) |
| Camera (Pico W)       | Pico SDK 2.2.0, `pico_w`   | 206 link steps clean | (lwIP + cyw43) | `camera/build/camera_firmware.uf2` (679K) |
| Loopback sniffer      | `rp2040:rp2040:rpipico`    | 68 668 / 2 093 056 (3%) | 9 152 / 262 144 (3%) | `build/loopback/loopback.ino.uf2` (~167 KB; plain Pico) |
| Loopback sniffer      | `rp2040:rp2040:rpipicow`   | 335 300 / 2 093 056 (16%) | 71 160 / 262 144 (27%) | same sketch; ~689 KB UF2 (Pico W; CYW43 LED) |

All compiles produced **0 errors / 0 warnings** that block the build.

## Pytest

`python3 -m pytest tests/` -> **43 passed in 0.09s**

Tests:

- `test_protocol.py` (10) — palette, XOR checksum, all four command encodings, grid -> worker payload, grid -> binary frame, grayscale -> angle mapping
- `test_image_to_angles.py` (4) — white/black/gradient image -> grid; only 5 levels used by camera
- `test_patterns.py` (4) — wave palette, gradient diagonal, checker alternation, sweep visits 64 cells × 7 angles = 448 unique combos
- `test_e2e_simulated.py` (7) — controller WS commands -> 4 worker simulators -> reconstruct panel; tx counts; binary frame dispatch; sweep one-cell-at-a-time
- `test_camera_assets.py` (5) — `controller/ui_assets.h` exists & contains every route; BMP layout matches the C encoder; firmware constants match Python palette

Evidence files written by tests:

- `tests/evidence/grayscale_palette.json`
- `tests/evidence/horizontal_gradient.json`
- `tests/evidence/pattern_wave.json`
- `tests/evidence/sweep_coverage.json`
- `tests/evidence/e2e_simulation.json`
