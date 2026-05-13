# Flashing the boards

Six binaries total: 1 controller + 4 workers + 1 camera. The build system
emits `.uf2` files; flash by holding **BOOTSEL** while plugging the Pico in,
then drag the `.uf2` to the `RPI-RP2` USB volume.

## 1. Build everything

```
./scripts/build_all.sh
```

(or do the steps individually as below)

### Controller (Pico W)

```
python3 ui/build.py
arduino-cli compile --fqbn rp2040:rp2040:rpipicow --output-dir build/controller controller/
# Optional: USB upload (board running firmware, not BOOTSEL)
./scripts/upload_controller.sh
# Or manually (use /dev/cu.usbmodem* on macOS — see `arduino-cli board list`)
arduino-cli upload --fqbn rp2040:rp2040:rpipicow -p /dev/cu.usbmodemXXXX controller/
```

### Workers (4 separate Pico binaries)

```
for ID in 0 1 2 3; do
  arduino-cli compile --fqbn rp2040:rp2040:rpipicow \
    --build-property "compiler.cpp.extra_flags=-DWORKER_ID=$ID" \
    --output-dir build/worker$ID worker/
done

# Hold BOOTSEL on each worker in turn and copy the right uf2 by hand:
cp build/worker0/worker.ino.uf2 /Volumes/RPI-RP2/   # worker 0 -> I2C 0x10, cols 0,1
cp build/worker1/worker.ino.uf2 /Volumes/RPI-RP2/   # worker 1 -> I2C 0x11, cols 2,3
cp build/worker2/worker.ino.uf2 /Volumes/RPI-RP2/   # worker 2 -> I2C 0x12, cols 4,5
cp build/worker3/worker.ino.uf2 /Volumes/RPI-RP2/   # worker 3 -> I2C 0x13, cols 6,7
```

### Camera (Pico W)

Requires the Pico SDK:

```
export PICO_SDK_PATH=~/.pico-sdk/sdk/2.2.0   # adjust to your install
cmake -B camera/build -G Ninja -DPICO_BOARD=pico_w camera/
cmake --build camera/build
cp camera/build/camera_firmware.uf2 /Volumes/RPI-RP2/
```

## 2. Verify boards by USB serial

While each board is connected via USB, open its serial port at 115200 baud
to confirm boot and see the heartbeat banner:

```
python3 tests/tools/serial_grid_sniffer.py --port /dev/tty.usbmodem...
```

Controller prints something like:

```
══════════════════════════════════════════
  Wooden Mirror — Controller (Pico W)
  AP: WoodenMirror / woodenmirror    angles: -30..150 step 30
══════════════════════════════════════════
[I2C] worker 0 ONLINE
[I2C] worker 1 ONLINE
[I2C] worker 2 ONLINE
[I2C] worker 3 ONLINE
[AP] softAP "WoodenMirror"/"woodenmirror" -> OK
[AP] IP: 192.168.4.1
[HTTP] http://192.168.4.1:80/  | [WS] ws://192.168.4.1:81/
[READY]
```

Workers print:

```
══════════════════════════════════════════
  Wooden Mirror — Worker 0  (I2C 0x10)
  Cols owned: 0, 1   Pins: 0..15
══════════════════════════════════════════
[READY] listening for I2C commands
[STATUS] up=5s rx=12 ok=12 bad=0 lastCmd=0x01 | servos: 90 90 90 90 90 90 90 90 90 90 90 90 90 90 90 90
```

Camera prints:

```
=== Wooden Mirror Camera Pico ===
[WIFI] joining WoodenMirror ...
[WIFI] connected. IP: 192.168.4.2
[HTTP] listening on :80 (BMP frame size 10294 bytes)
[CAM] init done; entering main loop
```
