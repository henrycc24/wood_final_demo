#!/usr/bin/env python3
"""Single-Pico hardware verification for the GPIO 8..15 servo fix.

What this proves
================
After flashing one of `build/worker{0..3}/worker.ino.uf2` onto a Pico W,
`servos::begin()` prints one line per GPIO it has just set up via the RP2040
hardware PWM peripheral:

    [SERVOS] init gpio=00 slice=0 chan=A pulse_us=1833
    [SERVOS] init gpio=01 slice=0 chan=B pulse_us=1833
    ...
    [SERVOS] init gpio=15 slice=7 chan=B pulse_us=1833

Under the old PIO-Servo code only 8 lines could ever appear (after the 9th
attach() returned -1). Seeing all 16 is the on-device evidence that the
rewrite actually drives GPIO 8..15.

This helper:
  1. Opens the worker's USB serial port.
  2. Pulses DTR to force a soft-reset so we always catch a fresh boot.
  3. Captures lines until either all 16 [SERVOS] init lines are seen or a
     timeout elapses.
  4. Asserts every GPIO 0..15 was initialized, with each slice 0..7 owning
     both an A and a B channel and no two GPIOs colliding.
  5. Writes the captured banner + parsed table to
     tests/evidence/servo_init_banner.json and exits 0 on pass / 1 on fail.

Usage:
    # Find the port:
    python3 tests/tools/list_serial_ports.py
    # Run the check (typical port name on macOS):
    python3 tests/tools/capture_servo_init_banner.py --port /dev/cu.usbmodem2101
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

import serial

INIT_RE = re.compile(
    r"\[SERVOS\] init gpio=(\d{1,2}) slice=(\d) chan=([AB]) pulse_us=(\d+)"
)
NUM_SERVOS = 16
DEFAULT_EVIDENCE = "tests/evidence/servo_init_banner.json"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", required=True, help="serial port (e.g. /dev/cu.usbmodem2101)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--timeout", type=float, default=10.0,
                    help="seconds to wait for all 16 [SERVOS] init lines")
    ap.add_argument("--evidence", default=DEFAULT_EVIDENCE)
    args = ap.parse_args()

    print(f"[servo-init] opening {args.port} @ {args.baud}")
    s = serial.Serial(args.port, args.baud, timeout=0.2)

    # Pulse DTR to reset the board so we get a fresh boot banner. arduino-pico
    # ties USB DTR to chip-reset on most stock boards.
    try:
        s.setDTR(False); time.sleep(0.05); s.setDTR(True)
    except Exception:
        pass
    time.sleep(0.3)
    s.reset_input_buffer()

    print("[servo-init] capturing boot banner...")
    raw = b""
    seen: dict[int, dict] = {}
    deadline = time.time() + args.timeout
    while time.time() < deadline and len(seen) < NUM_SERVOS:
        chunk = s.read(2048)
        if chunk:
            raw += chunk
            for line in raw.splitlines():
                m = INIT_RE.search(line.decode("utf-8", "replace"))
                if not m:
                    continue
                gpio = int(m.group(1))
                seen[gpio] = {
                    "gpio": gpio,
                    "slice": int(m.group(2)),
                    "channel": m.group(3),
                    "pulse_us": int(m.group(4)),
                }
    s.close()

    text = raw.decode("utf-8", "replace")
    captured_lines = [l for l in text.splitlines() if l.strip()]

    # ---- assertions -------------------------------------------------------
    missing = sorted(set(range(NUM_SERVOS)) - set(seen.keys()))
    pairs = [(v["slice"], v["channel"]) for v in seen.values()]
    duplicate_pairs = sorted({p for p in pairs if pairs.count(p) > 1})
    slices_used = sorted({v["slice"] for v in seen.values()})

    ok_all_16   = not missing
    ok_unique   = not duplicate_pairs
    ok_slices   = slices_used == list(range(8)) if ok_all_16 else False
    passed      = ok_all_16 and ok_unique and ok_slices

    payload = {
        "port": args.port,
        "passed": passed,
        "captured_lines": captured_lines,
        "init_lines_parsed": [seen[g] for g in sorted(seen)],
        "missing_gpios": missing,
        "duplicate_slice_channel_pairs": duplicate_pairs,
        "slices_used": slices_used,
        "checks": {
            "all_16_gpios_initialized": ok_all_16,
            "no_slice_channel_collisions": ok_unique,
            "all_8_slices_used": ok_slices,
        },
    }
    os.makedirs(os.path.dirname(args.evidence), exist_ok=True)
    with open(args.evidence, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"[servo-init] evidence written: {args.evidence}")

    print()
    print("=" * 70)
    print(f"  GPIOs initialized:        {len(seen)} / {NUM_SERVOS}")
    print(f"  Slices used:              {slices_used}")
    if missing:
        print(f"  MISSING gpios:            {missing}")
    if duplicate_pairs:
        print(f"  COLLIDING (slice,chan):   {duplicate_pairs}")
    print("=" * 70)
    if passed:
        print("PASS — all 16 servo channels were configured at boot.")
        print("       (Old PIO-Servo build could only do 8 — fix is verified.)")
    else:
        print("FAIL — see captured_lines in the evidence JSON for the boot log.")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
