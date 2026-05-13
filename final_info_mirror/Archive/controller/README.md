# Controller (Pico W)

Hosts the `WoodenMirror` AP, the embedded UI, the WebSocket on port 81, and the
I2C bus to the four worker Picos.

## Files

- `controller.ino` — entry, `setup()` + `loop()`
- `config.h` — pins, AP credentials, command IDs
- `led.{h,cpp}` — heartbeat on `LED_BUILTIN`
- `grid.{h,cpp}` — 8x8 angle-index grid (0..6 = -30..150°, default = 4 = 90°)
- `i2c_master.{h,cpp}` — protocol to workers (CMD_SET_ALL / CMD_SET_ONE / CMD_PING / CMD_BLINK + XOR checksum)
- `patterns.{h,cpp}` — wave / gradient / ripple / checker / sweep
- `ap_server.{h,cpp}` — softAP + HTTP + WebSocket
- `ui_assets.h` — generated from `../ui/` by `python3 ../ui/build.py`

## Build / flash

Requires Earle Philhower's [arduino-pico](https://github.com/earlephilhower/arduino-pico) core and the libraries `WebSockets` (Links2004) and (no NeoPixel needed by this slim controller).

```
arduino-cli compile --fqbn rp2040:rp2040:rpipicow --output-dir build/controller controller/
arduino-cli upload  --fqbn rp2040:rp2040:rpipicow -p /dev/cu.usbmodemXXXX controller/
```

Or use `./scripts/upload_controller.sh` from the repo root (auto-picks a single `/dev/cu.usbmodem*`, or set `CONTROLLER_PORT`).

After flashing, connect a phone/laptop to the `WoodenMirror` AP (password `woodenmirror`) and open <http://192.168.4.1>.
