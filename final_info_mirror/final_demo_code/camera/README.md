# Camera (Pico W)

Joins the `WoodenMirror` AP as a Wi-Fi station and serves the Arducam HM01B0
frames as 96x96 grayscale BMP over HTTP. The phone (also connected to the
WoodenMirror AP) talks **directly** to the camera — the controller is not in
the data path.

## Endpoints

| Path        | Content                                                              |
|-------------|----------------------------------------------------------------------|
| `/`         | tiny HTML viewer with `<img src="/stream">`                          |
| `/snapshot` | one 8-bpp grayscale BMP                                              |
| `/stream`   | `multipart/x-mixed-replace` BMP frames (used by the wooden mirror UI)|
| `/info`     | JSON with resolution, frame id, current stream clients               |

## Build

Requires the Pico SDK (`PICO_SDK_PATH` exported).

```
cd camera
mkdir -p build
cmake -B build .
make -C build -j4
```

Flash `build/camera_firmware.uf2` by holding BOOTSEL on the camera Pico W and
copying the file to the `RPI-RP2` mass storage volume.

## What it does at runtime

1. Boots, connects to `WoodenMirror`/`woodenmirror`.
2. Starts an HTTP server on port 80 (raw lwIP `tcp_*` API; BMP encoder built
   in `bmp.c`).
3. Continuously captures from the HM01B0, downsamples 324x244 -> 162x122,
   crops the 96x96 center, and publishes the buffer to the HTTP server.
4. Heartbeat LED blinks ~500 ms; turns solid while a `/stream` client is
   connected.
