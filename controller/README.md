# Controller (Raspberry Pi Pico W)

Hosts the `WoodenMirror` AP, the embedded UI, the WebSocket on port 81, and the
I2C bus to the four worker Pico W boards.

## Files

- `controller.ino` — entry, `setup()` + `loop()`
- `config.h` — pins, AP credentials, command IDs
- `led.{h,cpp}` — heartbeat on `LED_BUILTIN`
- `grid.{h,cpp}` — 8×8 angle-index grid (indices `0..4` → 30..150°, default idx `2` = 90°)
- `i2c_master.{h,cpp}` — protocol to workers (CMD_SET_ALL / CMD_SET_ONE / CMD_PING / CMD_BLINK + XOR checksum)
- `patterns.{h,cpp}` — wave / gradient / ripple / checker / sweep
- `ap_server.{h,cpp}` — softAP + HTTP + WebSocket
- `ui_assets.h` — generated from `../ui/` by `python3 ../ui/build.py`

## Build / flash

Requires Earle Philhower's [arduino-pico](https://github.com/earlephilhower/arduino-pico) core and the libraries `WebSockets` (Links2004) and (no NeoPixel needed by this slim controller).

```
arduino-cli compile --fqbn rp2040:rp2040:rpipicow controller/
arduino-cli upload  --fqbn rp2040:rp2040:rpipicow -p /dev/tty.usbmodem* controller/
```

After flashing, connect a phone/laptop to the `WoodenMirror` AP (password `woodenmirror`) and open <http://192.168.4.1>.
