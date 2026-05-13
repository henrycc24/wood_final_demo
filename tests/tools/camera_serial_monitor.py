#!/usr/bin/env python3
"""Monitor the camera Pico's USB serial, timestamp each line, and save a transcript.

Usage:
  python3 tests/tools/camera_serial_monitor.py [--port /dev/cu.usbmodem21301] [--duration 15]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import serial

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / "tests" / "evidence"


def find_camera_port() -> str | None:
    """Return the first /dev/cu.usbmodem* port, or None."""
    import glob
    ports = sorted(glob.glob("/dev/cu.usbmodem*"))
    return ports[0] if ports else None


def monitor(port: str, baud: int, duration: float) -> dict:
    print(f"Opening {port} at {baud} baud...")
    try:
        ser = serial.Serial(port, baud, timeout=0.5)
    except Exception as e:
        print(f"ERROR: cannot open port: {e}")
        return {"ok": False, "error": str(e), "lines": []}

    time.sleep(0.5)
    ser.reset_input_buffer()
    print(f"Listening for {duration:.0f} seconds...")
    print("─" * 60)

    lines: list[dict] = []
    t0 = time.time()
    while time.time() - t0 < duration:
        chunk = ser.read(1024)
        if chunk:
            text = chunk.decode("utf-8", "replace")
            for line in text.split("\n"):
                line = line.strip()
                if not line:
                    continue
                elapsed = time.time() - t0
                ts = datetime.now().isoformat(timespec="milliseconds")
                entry = {"t": round(elapsed, 2), "ts": ts, "line": line}
                lines.append(entry)
                print(f"[{elapsed:6.1f}s] {line}")

    ser.close()
    print("─" * 60)

    keywords = {
        "boot_banner": any("Wooden Mirror Camera" in e["line"] for e in lines),
        "wifi_joining": any("joining" in e["line"] for e in lines),
        "wifi_connected": any("[WIFI] connected" in e["line"] for e in lines),
        "wifi_retry": any("retry" in e["line"] for e in lines),
        "http_listening": any("[HTTP] listening" in e["line"] for e in lines),
        "cam_init": any("[CAM] init" in e["line"] for e in lines),
        "status_line": any("[STATUS]" in e["line"] for e in lines),
    }
    alive = len(lines) > 0
    print(f"\nTotal lines captured: {len(lines)}")
    print(f"Firmware alive: {alive}")
    for k, v in keywords.items():
        print(f"  {k}: {v}")

    return {
        "ok": alive,
        "port": port,
        "duration_s": duration,
        "total_lines": len(lines),
        "keywords": keywords,
        "lines": lines,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Camera Pico serial monitor")
    ap.add_argument("--port", default=None, help="Serial port (auto-detect if omitted)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--duration", type=float, default=15, help="Seconds to listen")
    args = ap.parse_args()

    port = args.port or find_camera_port()
    if not port:
        print("ERROR: no USB serial port found. Is the camera Pico plugged in?")
        return 1

    result = monitor(port, args.baud, args.duration)

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    log_path = EVIDENCE_DIR / "camera_serial_log.json"
    log_path.write_text(json.dumps(result, indent=2))
    print(f"\nEvidence saved: {log_path}")

    txt_path = EVIDENCE_DIR / "camera_serial_log.txt"
    with open(txt_path, "w") as f:
        for e in result["lines"]:
            f.write(f"[{e['t']:6.1f}s] {e['line']}\n")
    print(f"Transcript saved: {txt_path}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
