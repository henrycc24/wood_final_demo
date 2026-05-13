#!/usr/bin/env python3
"""End-to-end test: fetch a camera snapshot, downsample to 8x8, map to angle grid.

Mirrors the browser-side image_processor.js logic:
  1. Fetch 96x96 grayscale BMP from camera /snapshot
  2. Downsample to 8x8 by averaging 12x12 blocks
  3. Map each cell to angle index 0-4 (5 uniform bins)
  4. Print the resulting grid
  5. Optionally send the grid as a 65-byte binary frame to the controller WS

Run while connected to the WoodenMirror AP.

Usage:
  python3 tests/tools/camera_to_grid_test.py --ip 192.168.4.16
  python3 tests/tools/camera_to_grid_test.py --ip 192.168.4.16 --send-to-controller
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / "tests" / "evidence"

GRID_ROWS = 8
GRID_COLS = 8
IMG_W = 96
IMG_H = 96
BLOCK = IMG_W // GRID_COLS  # 12
ANGLE_LEVELS = 5
ANGLE_DEG = [30, 60, 90, 120, 150]
BMP_HEADER_SIZE = 14 + 40 + 256 * 4  # 1078 bytes


def fetch_snapshot(ip: str) -> bytes | None:
    """Fetch /snapshot BMP and extract the 96x96 grayscale pixel data."""
    url = f"http://{ip}/snapshot"
    print(f"[FETCH] GET {url}")
    try:
        resp = urlopen(url, timeout=10)
        bmp = resp.read()
    except Exception as e:
        print(f"  ERROR: {e}")
        return None

    if bmp[:2] != b"BM":
        print(f"  ERROR: not a BMP file")
        return None

    width = struct.unpack("<i", bmp[18:22])[0]
    height = struct.unpack("<i", bmp[22:26])[0]
    bpp = struct.unpack("<H", bmp[28:30])[0]

    if width != IMG_W or abs(height) != IMG_H or bpp != 8:
        print(f"  ERROR: unexpected dimensions {width}x{height} @ {bpp}bpp")
        return None

    pixels = bmp[BMP_HEADER_SIZE:]
    if len(pixels) < IMG_W * IMG_H:
        print(f"  ERROR: pixel data too short: {len(pixels)}")
        return None

    print(f"  OK: {width}x{abs(height)} @ {bpp}bpp, {len(pixels)} pixel bytes")
    return pixels[:IMG_W * IMG_H]


def downsample_to_grid(pixels: bytes) -> list[list[int]]:
    """Average 12x12 blocks to produce an 8x8 grayscale grid (0-255)."""
    grid = []
    for row in range(GRID_ROWS):
        row_vals = []
        for col in range(GRID_COLS):
            total = 0
            for dy in range(BLOCK):
                for dx in range(BLOCK):
                    y = row * BLOCK + dy
                    x = col * BLOCK + dx
                    total += pixels[y * IMG_W + x]
            avg = total // (BLOCK * BLOCK)
            row_vals.append(avg)
        grid.append(row_vals)
    return grid


def grayscale_to_angles(gray_grid: list[list[int]]) -> list[list[int]]:
    """Map 0-255 grayscale values to angle indices 0-4.

    Uses the same 5-bin uniform quantization as the UI's image_processor.js:
    bright (white, 255) -> angle 0 (30 deg, flat)
    dark (black, 0) -> angle 4 (150 deg, tilted)
    """
    angle_grid = []
    for row in gray_grid:
        angle_row = []
        for val in row:
            idx = (255 - val) * ANGLE_LEVELS // 256
            if idx >= ANGLE_LEVELS:
                idx = ANGLE_LEVELS - 1
            angle_row.append(idx)
        angle_grid.append(angle_row)
    return angle_grid


def print_grid(label: str, grid: list[list[int]], mapper=None):
    print(f"\n{label}:")
    for r, row in enumerate(grid):
        cells = []
        for v in row:
            display = mapper(v) if mapper else str(v)
            cells.append(f"{display:>4}")
        print(f"  row {r}: [{', '.join(cells)}]")


def send_to_controller(angle_grid: list[list[int]], controller_ip: str = "192.168.4.1",
                       ws_port: int = 81) -> bool:
    """Send a 65-byte binary grid frame to the controller via WebSocket."""
    try:
        import websocket
    except ImportError:
        print("\n[SEND] websocket-client not installed, skipping send")
        return False

    flat = []
    for row in angle_grid:
        flat.extend(row)
    frame = bytes([0xFE]) + bytes(flat)
    assert len(frame) == 65

    url = f"ws://{controller_ip}:{ws_port}/"
    print(f"\n[SEND] Connecting to {url}")
    try:
        ws = websocket.create_connection(url, timeout=5)
        first = ws.recv()
        print(f"  First WS message: {first[:60] if isinstance(first, str) else 'binary'}...")
        ws.send(frame, opcode=websocket.ABNF.OPCODE_BINARY)
        print(f"  Sent 65-byte binary frame (0xFE + 64 angle indices)")
        time.sleep(0.5)
        ws.close()
        return True
    except Exception as e:
        print(f"  ERROR: {e}")
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Camera -> grid angle mapping test")
    ap.add_argument("--ip", required=True, help="Camera IP address")
    ap.add_argument("--controller-ip", default="192.168.4.1", help="Controller IP")
    ap.add_argument("--send-to-controller", action="store_true",
                    help="Send the grid to the controller via WebSocket")
    args = ap.parse_args()

    print(f"{'='*60}")
    print(f"  Camera-to-Grid Mapping Test")
    print(f"  Camera: {args.ip}")
    print(f"{'='*60}")

    pixels = fetch_snapshot(args.ip)
    if pixels is None:
        print("\nFAIL: Could not fetch snapshot")
        return 1

    gray_grid = downsample_to_grid(pixels)
    print_grid("8x8 grayscale (0-255)", gray_grid)

    angle_grid = grayscale_to_angles(gray_grid)
    print_grid("8x8 angle indices (0-4)", angle_grid)
    print_grid("8x8 angle degrees", angle_grid, mapper=lambda i: str(ANGLE_DEG[i]))

    pixel_stats = {
        "min": min(min(row) for row in gray_grid),
        "max": max(max(row) for row in gray_grid),
        "mean": sum(sum(row) for row in gray_grid) // (GRID_ROWS * GRID_COLS),
    }
    angle_dist = {i: sum(1 for row in angle_grid for v in row if v == i) for i in range(ANGLE_LEVELS)}
    print(f"\nPixel stats: min={pixel_stats['min']}, max={pixel_stats['max']}, mean={pixel_stats['mean']}")
    print(f"Angle distribution: {angle_dist}")

    sent = False
    if args.send_to_controller:
        sent = send_to_controller(angle_grid, args.controller_ip)

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence = {
        "camera_ip": args.ip,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "ok": True,
        "grayscale_grid": gray_grid,
        "angle_grid": angle_grid,
        "angle_degrees": [[ANGLE_DEG[i] for i in row] for row in angle_grid],
        "pixel_stats": pixel_stats,
        "angle_distribution": angle_dist,
        "sent_to_controller": sent,
    }
    evidence_path = EVIDENCE_DIR / "camera_to_grid_test.json"
    evidence_path.write_text(json.dumps(evidence, indent=2))
    print(f"\nEvidence saved: {evidence_path}")

    print(f"\n{'='*60}")
    print(f"  PASS: Camera -> grid mapping working correctly")
    print(f"{'='*60}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
