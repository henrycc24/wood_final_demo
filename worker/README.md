# Worker (Raspberry Pi Pico W)

Each worker drives 16 servos (2 columns × 8 rows) via I2C from the controller.
Firmware initializes CYW43 with `WiFi.mode(WIFI_OFF)` so `LED_BUILTIN` (on the
wireless chip) can blink the same heartbeat pattern as the controller.

## Files

- `worker.ino` — entry, status print loop
- `config.h` — `WORKER_ID` (0..3), pin map, command IDs, angle palette
- `led.{h,cpp}` — heartbeat blink + activity flash on `LED_BUILTIN`
- `servo_bank.{h,cpp}` — 16 servos on GPIO 0..15, palette index -> hardware degrees mapping
- `i2c_slave.{h,cpp}` — accepts CMD_SET_ALL / CMD_SET_ONE / CMD_PING / CMD_BLINK with XOR checksum

## Pin map

| servo idx | column | row | GPIO |
|----------:|:------:|:---:|:----:|
| 0..7      | 0      | 0..7| 0..7 |
| 8..15     | 1      | 0..7| 8..15|

I2C SDA = GPIO16, SCL = GPIO17.

## Build / flash 4 separate binaries

```
for ID in 0 1 2 3; do
  arduino-cli compile --fqbn rp2040:rp2040:rpipicow \
    --build-property "compiler.cpp.extra_flags=-DWORKER_ID=$ID" \
    --output-dir build/w$ID worker/
done

# Then for each Pico W, hold BOOTSEL while plugging it in and copy the right .uf2:
cp build/w0/worker.ino.uf2 /Volumes/RPI-RP2/    # worker 0 (I2C 0x10, cols 0,1)
cp build/w1/worker.ino.uf2 /Volumes/RPI-RP2/    # worker 1 (I2C 0x11, cols 2,3)
cp build/w2/worker.ino.uf2 /Volumes/RPI-RP2/    # worker 2 (I2C 0x12, cols 4,5)
cp build/w3/worker.ino.uf2 /Volumes/RPI-RP2/    # worker 3 (I2C 0x13, cols 6,7)
```
