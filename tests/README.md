# Tests

Python unit + simulated end-to-end tests live in this directory. Hardware-in-loop
helpers live under `tools/`.

## Install

```
pip install -r tests/requirements.txt
```

## Run unit tests (no hardware needed)

```
pytest -v tests/
```

These cover:

- `test_protocol.py` — checksum, frame layouts, palette, grid -> worker payload
- `test_image_to_angles.py` — grayscale -> 5-level (30..150°) mapping
- `test_patterns.py` — wave/gradient/checker/sweep on `ControllerSim`
- `test_e2e_simulated.py` — UI command -> 4 `WorkerSim`s, panel state
- `test_camera_assets.py` — `controller/ui_assets.h` is generated, BMP layout matches the C encoder

Each suite writes JSON evidence to `tests/evidence/`.

## Hardware-in-loop (controller + 1 worker on USB)

After flashing the controller and worker 0:

```
# Find your serial ports
python3 tests/tools/list_serial_ports.py

# Run the HIL scenario
python3 tests/tools/hil_test.py --worker-port /dev/tty.usbmodem1234 --worker-id 0
```

The script joins `ws://192.168.4.1:81/`, drives `default`, `set`, `fill`,
binary-frame, and `blink` commands, and reads the worker's USB serial to
assert that the worker actually moved its servos to the expected angles.

A `tests/tools/i2c_loopback_test.ino` is provided for raw wire-level
debugging — flash it onto a worker temporarily and it will print every byte
the controller sends.
