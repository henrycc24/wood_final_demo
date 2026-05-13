#!/usr/bin/env python3
"""Full system test: controller UI + camera HTTP endpoints.

Connects the laptop to the WoodenMirror AP, tests the controller at
192.168.4.1 (UI HTML, WebSocket, /api/status) and the camera at its
detected IP (/info, /snapshot, /stream), then saves evidence.

Usage:
    python3 tests/tools/full_system_test.py --camera-ip 192.168.4.16
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / "tests" / "evidence"
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

CONTROLLER_IP = "192.168.4.1"
BMP_EXPECTED_SIZE = 10294  # 14 + 40 + 256*4 + 96*96


def log(msg: str):
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")


def test_controller_ui() -> dict:
    """GET http://192.168.4.1/ and validate the HTML response."""
    url = f"http://{CONTROLLER_IP}/"
    log(f"TEST controller UI: GET {url}")
    result = {"endpoint": "/", "ok": False, "url": url}
    try:
        resp = urlopen(url, timeout=10)
        body = resp.read()
        result["status"] = resp.status
        result["size"] = len(body)
        text = body.decode("utf-8", "replace")
        result["has_title"] = "Wooden Mirror" in text
        result["has_grid"] = 'id="grid"' in text
        result["has_ws_code"] = "WebSocket" in text
        result["has_styles"] = "<style>" in text
        result["has_script"] = "<script>" in text

        ok = (
            resp.status == 200
            and len(body) > 5000
            and result["has_title"]
            and result["has_grid"]
            and result["has_styles"]
            and result["has_script"]
        )
        result["ok"] = ok
        log(f"  Status: {resp.status}, Size: {len(body)} bytes")
        log(f"  Has title: {result['has_title']}, grid: {result['has_grid']}")
        log(f"  Has styles: {result['has_styles']}, script: {result['has_script']}")
        log(f"  Result: {'PASS' if ok else 'FAIL'}")
    except Exception as e:
        result["error"] = str(e)
        log(f"  ERROR: {e}")
    return result


def test_controller_api_status() -> dict:
    """GET /api/status and validate JSON."""
    url = f"http://{CONTROLLER_IP}/api/status"
    log(f"TEST controller API: GET {url}")
    result = {"endpoint": "/api/status", "ok": False, "url": url}
    try:
        resp = urlopen(url, timeout=5)
        body = resp.read()
        result["status"] = resp.status
        data = json.loads(body)
        result["json"] = data
        ok = resp.status == 200 and "grid" in data and "mode" in data
        result["ok"] = ok
        log(f"  Status: {resp.status}")
        log(f"  Mode: {data.get('mode')}, Frames: {data.get('frames')}, "
            f"Workers: {data.get('workers')}")
        log(f"  Grid: {len(data.get('grid', []))} rows")
        log(f"  Result: {'PASS' if ok else 'FAIL'}")
    except Exception as e:
        result["error"] = str(e)
        log(f"  ERROR: {e}")
    return result


def test_camera_info(ip: str) -> dict:
    """GET /info from camera."""
    url = f"http://{ip}/info"
    log(f"TEST camera info: GET {url}")
    result = {"endpoint": "/info", "ok": False, "url": url}
    try:
        resp = urlopen(url, timeout=5)
        body = resp.read()
        result["status"] = resp.status
        data = json.loads(body)
        result["json"] = data
        ok = (
            resp.status == 200
            and data.get("resolution") == [96, 96]
            and "frame_id" in data
        )
        result["ok"] = ok
        log(f"  Status: {resp.status}, Body: {body.decode()}")
        log(f"  Result: {'PASS' if ok else 'FAIL'}")
    except Exception as e:
        result["error"] = str(e)
        log(f"  ERROR: {e}")
    return result


def test_camera_snapshot(ip: str) -> dict:
    """GET /snapshot from camera, validate BMP."""
    url = f"http://{ip}/snapshot"
    log(f"TEST camera snapshot: GET {url}")
    result = {"endpoint": "/snapshot", "ok": False, "url": url}
    try:
        resp = urlopen(url, timeout=10)
        bmp = resp.read()
        result["status"] = resp.status
        result["size"] = len(bmp)
        result["magic"] = bmp[:2].hex() if len(bmp) >= 2 else ""

        ok = (
            resp.status == 200
            and len(bmp) == BMP_EXPECTED_SIZE
            and bmp[:2] == b"BM"
        )
        if len(bmp) >= 30:
            w = struct.unpack("<i", bmp[18:22])[0]
            h = struct.unpack("<i", bmp[22:26])[0]
            bpp = struct.unpack("<H", bmp[28:30])[0]
            result["width"] = w
            result["height"] = h
            result["bpp"] = bpp
            ok = ok and w == 96 and abs(h) == 96 and bpp == 8

        result["ok"] = ok
        log(f"  Status: {resp.status}, Size: {len(bmp)} bytes")
        if "width" in result:
            log(f"  Dims: {result['width']}x{abs(result['height'])} @ {result['bpp']}bpp")
        log(f"  Result: {'PASS' if ok else 'FAIL'}")

        if ok:
            snap_path = EVIDENCE_DIR / "camera_snapshot.bmp"
            snap_path.write_bytes(bmp)
            result["saved_to"] = str(snap_path)
            log(f"  Saved: {snap_path}")
    except Exception as e:
        result["error"] = str(e)
        log(f"  ERROR: {e}")
    return result


def test_camera_stream(ip: str, num_frames: int = 3) -> dict:
    """GET /stream from camera, capture a few BMP frames."""
    url = f"http://{ip}/stream"
    log(f"TEST camera stream: GET {url} ({num_frames} frames)")
    result = {"endpoint": "/stream", "ok": False, "url": url, "frames": []}
    try:
        resp = urlopen(Request(url), timeout=15)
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
                file_size = struct.unpack("<I", buf[bm_pos + 2:bm_pos + 6])[0]
                if file_size < 100 or file_size > 100000:
                    buf = buf[bm_pos + 2:]
                    continue
                if bm_pos + file_size > len(buf):
                    break
                frame_data = buf[bm_pos:bm_pos + file_size]
                buf = buf[bm_pos + file_size:]
                elapsed = time.time() - t0
                frame_info = {
                    "index": frames_collected,
                    "size": len(frame_data),
                    "time_s": round(elapsed, 3),
                    "valid_bmp": frame_data[:2] == b"BM" and len(frame_data) == BMP_EXPECTED_SIZE,
                }
                result["frames"].append(frame_info)
                frames_collected += 1
                log(f"  Frame {frames_collected}: {len(frame_data)} bytes at {elapsed:.2f}s "
                    f"{'OK' if frame_info['valid_bmp'] else 'BAD'}")
                if frames_collected >= num_frames:
                    break

        resp.close()
        total_time = time.time() - t0
        result["frames_collected"] = frames_collected
        result["total_time_s"] = round(total_time, 2)
        if frames_collected >= 2:
            result["fps"] = round(
                (frames_collected - 1) /
                (result["frames"][-1]["time_s"] - result["frames"][0]["time_s"]), 2
            )

        ok = frames_collected >= num_frames and all(f["valid_bmp"] for f in result["frames"])
        result["ok"] = ok
        log(f"  Collected: {frames_collected}/{num_frames} in {total_time:.1f}s")
        if "fps" in result:
            log(f"  FPS: ~{result['fps']}")
        log(f"  Result: {'PASS' if ok else 'FAIL'}")
    except Exception as e:
        result["error"] = str(e)
        log(f"  ERROR: {e}")
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera-ip", default="192.168.4.16")
    ap.add_argument("--frames", type=int, default=3)
    args = ap.parse_args()

    log("=" * 60)
    log("  FULL SYSTEM TEST — Wooden Mirror")
    log("=" * 60)

    results = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "controller_ip": CONTROLLER_IP,
        "camera_ip": args.camera_ip,
        "tests": {},
    }

    log("\n--- Controller Tests ---")
    results["tests"]["controller_ui"] = test_controller_ui()
    results["tests"]["controller_api"] = test_controller_api_status()

    log("\n--- Camera Tests ---")
    results["tests"]["camera_info"] = test_camera_info(args.camera_ip)
    results["tests"]["camera_snapshot"] = test_camera_snapshot(args.camera_ip)
    results["tests"]["camera_stream"] = test_camera_stream(args.camera_ip, args.frames)

    evidence_path = EVIDENCE_DIR / "full_system_test.json"
    evidence_path.write_text(json.dumps(results, indent=2))

    log("\n" + "=" * 60)
    passed = sum(1 for t in results["tests"].values() if t["ok"])
    total = len(results["tests"])
    log(f"  RESULTS: {passed}/{total} tests passed")
    for name, t in results["tests"].items():
        log(f"    {'PASS' if t['ok'] else 'FAIL'}: {name}")
    log(f"  Evidence: {evidence_path}")
    log("=" * 60)

    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
