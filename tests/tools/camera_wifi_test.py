#!/usr/bin/env python3
"""Test that the camera Pico W can join the controller's WoodenMirror AP.

Prerequisites:
  - Controller Pico W powered on and running (hosting WoodenMirror AP).
  - Camera Pico W plugged in via USB (running camera_firmware).
  - Both Picos within Wi-Fi range of each other.

Usage:
  python3 tests/tools/camera_wifi_test.py [--port /dev/cu.usbmodem21301] [--timeout 60]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import serial

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / "tests" / "evidence"


def find_camera_port() -> str | None:
    import glob
    ports = sorted(glob.glob("/dev/cu.usbmodem*"))
    return ports[0] if ports else None


def run_wifi_test(port: str, baud: int, timeout: float) -> dict:
    print(f"[WIFI-TEST] Opening {port} at {baud} baud...")
    try:
        ser = serial.Serial(port, baud, timeout=0.5)
    except Exception as e:
        print(f"ERROR: cannot open port: {e}")
        return {"ok": False, "error": str(e), "phase": "serial_open"}

    time.sleep(0.5)
    ser.reset_input_buffer()
    print(f"[WIFI-TEST] Monitoring for up to {timeout:.0f}s for WiFi connection...")
    print(f"[WIFI-TEST] Expecting: [WIFI] connected. IP: x.x.x.x")
    print("─" * 60)

    lines: list[dict] = []
    result = {
        "ok": False,
        "port": port,
        "timeout_s": timeout,
        "ip_address": None,
        "connected_at_s": None,
        "http_listening": False,
        "cam_init": False,
        "retry_count": 0,
        "lines": [],
    }

    t0 = time.time()
    while time.time() - t0 < timeout:
        chunk = ser.read(1024)
        if not chunk:
            continue
        text = chunk.decode("utf-8", "replace")
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            elapsed = time.time() - t0
            entry = {"t": round(elapsed, 2), "line": line}
            lines.append(entry)
            print(f"[{elapsed:6.1f}s] {line}")

            if "retry" in line:
                result["retry_count"] += 1

            m = re.search(r"\[WIFI\] connected.*IP:\s*(\S+)", line)
            if m:
                result["ok"] = True
                result["ip_address"] = m.group(1)
                result["connected_at_s"] = round(elapsed, 2)
                print(f"\n>>> WiFi CONNECTED! IP = {result['ip_address']} <<<")

            if "[HTTP] listening" in line:
                result["http_listening"] = True

            if "[CAM] init" in line:
                result["cam_init"] = True

            if "[STATUS]" in line:
                pass

        if result["ok"] and result["http_listening"] and result["cam_init"]:
            # Wait 2 more seconds for any additional status lines
            time.sleep(2)
            extra = ser.read(2048)
            if extra:
                for line in extra.decode("utf-8", "replace").split("\n"):
                    line = line.strip()
                    if line:
                        elapsed = time.time() - t0
                        lines.append({"t": round(elapsed, 2), "line": line})
                        print(f"[{elapsed:6.1f}s] {line}")
            break

    ser.close()
    print("─" * 60)

    result["lines"] = lines
    result["total_lines"] = len(lines)

    if result["ok"]:
        print(f"\n[PASS] Camera connected to WoodenMirror AP")
        print(f"  IP address:   {result['ip_address']}")
        print(f"  Connected at: {result['connected_at_s']}s")
        print(f"  Retries:      {result['retry_count']}")
        print(f"  HTTP server:  {'up' if result['http_listening'] else 'not confirmed'}")
        print(f"  Camera init:  {'done' if result['cam_init'] else 'not confirmed'}")
    else:
        print(f"\n[FAIL] Camera did NOT connect within {timeout}s")
        print(f"  Retries seen: {result['retry_count']}")
        print(f"  Possible causes:")
        print(f"    - Controller Pico not powered / AP not running")
        print(f"    - Out of WiFi range")
        print(f"    - SSID/password mismatch")

    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Camera WiFi connectivity test")
    ap.add_argument("--port", default=None, help="Camera serial port (auto-detect)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--timeout", type=float, default=60,
                    help="Max seconds to wait for WiFi connection")
    args = ap.parse_args()

    port = args.port or find_camera_port()
    if not port:
        print("ERROR: no USB serial port found. Is the camera Pico plugged in?")
        return 1

    result = run_wifi_test(port, args.baud, args.timeout)

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence_path = EVIDENCE_DIR / "camera_wifi_test.json"
    evidence_path.write_text(json.dumps(result, indent=2))
    print(f"\nEvidence saved: {evidence_path}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
