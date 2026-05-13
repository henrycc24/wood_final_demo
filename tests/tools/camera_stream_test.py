#!/usr/bin/env python3
"""Test the camera Pico's HTTP endpoints: /info, /snapshot, /stream.

Run this while the laptop is connected to the WoodenMirror AP.
The camera's IP is auto-detected from its USB serial, or pass --ip.

Usage:
  python3 tests/tools/camera_stream_test.py
  python3 tests/tools/camera_stream_test.py --ip 192.168.4.16
  python3 tests/tools/camera_stream_test.py --ip 192.168.4.16 --serial-port /dev/cu.usbmodem21301
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / "tests" / "evidence"

BMP_EXPECTED_SIZE = 10294  # 14 + 40 + 256*4 + 96*96


def detect_camera_ip(serial_port: str | None) -> str | None:
    """Try to read the camera IP from its USB serial output."""
    if not serial_port:
        import glob
        ports = sorted(glob.glob("/dev/cu.usbmodem*"))
        serial_port = ports[0] if ports else None
    if not serial_port:
        return None
    try:
        import serial as pyserial
        s = pyserial.Serial(serial_port, 115200, timeout=0.5)
        time.sleep(0.3)
        s.reset_input_buffer()
        data = b""
        deadline = time.time() + 8
        while time.time() < deadline:
            chunk = s.read(1024)
            if chunk:
                data += chunk
        s.close()
        text = data.decode("utf-8", "replace")
        m = re.search(r"ip=(\d+\.\d+\.\d+\.\d+)", text)
        if m:
            return m.group(1)
        m = re.search(r"IP:\s*(\d+\.\d+\.\d+\.\d+)", text)
        if m:
            return m.group(1)
    except Exception as e:
        print(f"  serial detection failed: {e}")
    return None


def test_info(ip: str) -> dict:
    """GET /info and validate JSON response."""
    url = f"http://{ip}/info"
    print(f"\n[TEST] GET {url}")
    result = {"endpoint": "/info", "ok": False, "url": url}
    try:
        resp = urlopen(url, timeout=5)
        body = resp.read()
        result["status"] = resp.status
        result["body"] = body.decode("utf-8", "replace")
        data = json.loads(body)
        result["json"] = data
        ok = (
            resp.status == 200
            and "resolution" in data
            and "frame_id" in data
            and data["resolution"] == [96, 96]
        )
        result["ok"] = ok
        print(f"  Status: {resp.status}")
        print(f"  Body:   {result['body']}")
        print(f"  Resolution: {data.get('resolution')}")
        print(f"  Frame ID:   {data.get('frame_id')}")
        print(f"  Result:     {'PASS' if ok else 'FAIL'}")
    except Exception as e:
        result["error"] = str(e)
        print(f"  ERROR: {e}")
    return result


def test_snapshot(ip: str) -> dict:
    """GET /snapshot and validate BMP header."""
    url = f"http://{ip}/snapshot"
    print(f"\n[TEST] GET {url}")
    result = {"endpoint": "/snapshot", "ok": False, "url": url}
    try:
        resp = urlopen(url, timeout=10)
        bmp = resp.read()
        result["status"] = resp.status
        result["size"] = len(bmp)

        checks = {}
        checks["magic"] = bmp[:2] == b"BM"
        if len(bmp) >= 6:
            file_size = struct.unpack("<I", bmp[2:6])[0]
            checks["file_size_field"] = file_size
            checks["file_size_matches"] = file_size == len(bmp)
        if len(bmp) >= 30:
            width = struct.unpack("<i", bmp[18:22])[0]
            height = struct.unpack("<i", bmp[22:26])[0]
            bpp = struct.unpack("<H", bmp[28:30])[0]
            checks["width"] = width
            checks["height"] = height
            checks["bpp"] = bpp
            checks["dimensions_correct"] = width == 96 and abs(height) == 96
            checks["bpp_correct"] = bpp == 8

        result["checks"] = checks
        ok = (
            resp.status == 200
            and len(bmp) == BMP_EXPECTED_SIZE
            and checks.get("magic", False)
            and checks.get("dimensions_correct", False)
            and checks.get("bpp_correct", False)
        )
        result["ok"] = ok

        print(f"  Status: {resp.status}")
        print(f"  Size:   {len(bmp)} bytes (expected {BMP_EXPECTED_SIZE})")
        print(f"  Magic:  {bmp[:2]}")
        if "width" in checks:
            print(f"  Dims:   {checks['width']}x{abs(checks['height'])} @ {checks['bpp']}bpp")
        print(f"  Result: {'PASS' if ok else 'FAIL'}")

        if ok:
            snap_path = EVIDENCE_DIR / "camera_snapshot.bmp"
            snap_path.write_bytes(bmp)
            result["saved_to"] = str(snap_path)
            print(f"  Saved:  {snap_path}")

    except Exception as e:
        result["error"] = str(e)
        print(f"  ERROR: {e}")
    return result


def test_stream(ip: str, num_frames: int = 5) -> dict:
    """GET /stream, read a few multipart BMP frames, measure timing."""
    url = f"http://{ip}/stream"
    print(f"\n[TEST] GET {url} (reading {num_frames} frames)")
    result = {"endpoint": "/stream", "ok": False, "url": url, "frames": []}
    try:
        req = Request(url)
        resp = urlopen(req, timeout=15)
        result["status"] = resp.status
        result["content_type"] = resp.headers.get("Content-Type", "")

        buf = b""
        frames_collected = 0
        t0 = time.time()
        deadline = t0 + 30

        while frames_collected < num_frames and time.time() < deadline:
            chunk = resp.read(4096)
            if not chunk:
                break
            buf += chunk

            while True:
                bm_pos = buf.find(b"BM")
                if bm_pos < 0 or bm_pos + 6 > len(buf):
                    break
                file_size = struct.unpack("<I", buf[bm_pos + 2 : bm_pos + 6])[0]
                if file_size < 100 or file_size > 100000:
                    buf = buf[bm_pos + 2:]
                    continue
                if bm_pos + file_size > len(buf):
                    break
                frame_data = buf[bm_pos : bm_pos + file_size]
                buf = buf[bm_pos + file_size:]

                elapsed = time.time() - t0
                frame_info = {
                    "index": frames_collected,
                    "size": len(frame_data),
                    "time_s": round(elapsed, 3),
                    "valid_bmp": (
                        frame_data[:2] == b"BM"
                        and len(frame_data) == BMP_EXPECTED_SIZE
                    ),
                }
                result["frames"].append(frame_info)
                frames_collected += 1
                print(f"  Frame {frames_collected}: {len(frame_data)} bytes at {elapsed:.2f}s"
                      f" {'OK' if frame_info['valid_bmp'] else 'BAD'}")
                if frames_collected >= num_frames:
                    break

        resp.close()
        total_time = time.time() - t0
        if frames_collected >= 2:
            fps = (frames_collected - 1) / (result["frames"][-1]["time_s"] - result["frames"][0]["time_s"])
            result["fps"] = round(fps, 2)
        result["frames_collected"] = frames_collected
        result["total_time_s"] = round(total_time, 2)

        ok = frames_collected >= num_frames and all(f["valid_bmp"] for f in result["frames"])
        result["ok"] = ok

        print(f"  Collected: {frames_collected}/{num_frames} frames in {total_time:.1f}s")
        if "fps" in result:
            print(f"  FPS:       ~{result['fps']}")
        print(f"  Result:    {'PASS' if ok else 'FAIL'}")

    except Exception as e:
        result["error"] = str(e)
        print(f"  ERROR: {e}")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Camera HTTP endpoint tests")
    ap.add_argument("--ip", default=None, help="Camera IP (auto-detect from serial if omitted)")
    ap.add_argument("--serial-port", default=None, help="Camera USB serial port")
    ap.add_argument("--frames", type=int, default=5, help="Number of stream frames to capture")
    args = ap.parse_args()

    ip = args.ip
    if not ip:
        print("[AUTO] Detecting camera IP from serial output...")
        ip = detect_camera_ip(args.serial_port)
        if ip:
            print(f"[AUTO] Camera IP: {ip}")
        else:
            print("[AUTO] Could not detect IP. Use --ip 192.168.4.X")
            return 1

    print(f"\n{'='*60}")
    print(f"  Camera Stream Test — {ip}")
    print(f"{'='*60}")

    results = {
        "camera_ip": ip,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "tests": {},
    }

    results["tests"]["info"] = test_info(ip)
    results["tests"]["snapshot"] = test_snapshot(ip)
    results["tests"]["stream"] = test_stream(ip, args.frames)

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence_path = EVIDENCE_DIR / "camera_stream_test.json"
    evidence_path.write_text(json.dumps(results, indent=2))

    print(f"\n{'='*60}")
    passed = sum(1 for t in results["tests"].values() if t["ok"])
    total = len(results["tests"])
    print(f"  Results: {passed}/{total} tests passed")
    for name, t in results["tests"].items():
        print(f"    {'PASS' if t['ok'] else 'FAIL'}: {name}")
    print(f"  Evidence: {evidence_path}")
    print(f"{'='*60}")

    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
