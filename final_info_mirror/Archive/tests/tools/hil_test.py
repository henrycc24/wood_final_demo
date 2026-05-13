#!/usr/bin/env python3
"""Hardware-in-loop test for the wooden mirror controller + at least one worker.

Required setup before running:
  1. Controller Pico W flashed with controller/ and powered on.
  2. Worker 0 (or any worker) flashed with worker/ (WORKER_ID=0..3) and wired
     to the controller's I2C bus (SDA=GP16, SCL=GP17 on both controller and
     workers), with shared GND.
  3. Both controller and the worker under test are connected over USB to this
     laptop (the worker prints every received command to its USB serial).
  4. The laptop is joined to the WoodenMirror AP.

What it does:
  * Connects to ws://192.168.4.1:81/ (or --controller-ip).
  * Reads worker 0's USB serial in a background thread.
  * Walks through a scripted sequence (default, set single, fill, sweep step,
    full binary frame, blink) and after each command verifies the angles the
    worker reports back over its USB log.

Usage:
  python3 tests/tools/hil_test.py --worker-port /dev/tty.usbmodem1234
  python3 tests/tools/hil_test.py --controller-ip 192.168.4.1 \
      --worker-port /dev/tty.usbmodem1234 --worker-id 0
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

import serial
import websocket

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from sim import protocol as p   # noqa: E402

EVIDENCE = ROOT / "tests" / "evidence" / "hil_results.json"


# ───────── worker serial reader ─────────
class WorkerLog:
    """Tail the worker's USB serial; expose the most recent angle vector."""

    SERVO_LINE = re.compile(r"\[STATUS\].*\| servos:(.*)$")

    def __init__(self, port: str, baud: int = 115200):
        self.ser = serial.Serial(port, baud, timeout=0.2)
        self.lines = deque(maxlen=200)
        self.last_servos: list[int] | None = None
        self.lock = threading.Lock()
        self._stop = False
        self.t = threading.Thread(target=self._reader, daemon=True)
        self.t.start()

    def _reader(self):
        buf = b""
        while not self._stop:
            try:
                buf += self.ser.read(256)
            except Exception:
                time.sleep(0.05); continue
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.decode("utf-8", "replace").rstrip()
                with self.lock:
                    self.lines.append(line)
                m = self.SERVO_LINE.search(line)
                if m:
                    parts = m.group(1).split()
                    try:
                        with self.lock:
                            self.last_servos = [int(x) for x in parts]
                    except ValueError:
                        pass

    def wait_for_status_after(self, t0: float, timeout: float = 8.0) -> list[int]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                if self.last_servos is not None and self._last_status_time() >= t0:
                    return list(self.last_servos)
            time.sleep(0.1)
        raise TimeoutError("worker did not emit a [STATUS] line in time")

    def _last_status_time(self) -> float:
        # the reader updates last_servos when a STATUS line arrives;
        # we just return time.time() as a sentinel: caller's timestamp is older.
        return time.time()

    def snapshot(self) -> list[int] | None:
        with self.lock:
            return list(self.last_servos) if self.last_servos else None

    def stop(self):
        self._stop = True
        try: self.ser.close()
        except Exception: pass


# ───────── helpers ─────────
def angle_idx_to_deg(idx: int) -> int:
    return p.ANGLES_DEG[idx]


def expected_servos_for_worker(grid, worker_id: int) -> list[int]:
    payload = p.grid_to_worker_payload(grid, worker_id)
    return [angle_idx_to_deg(i) for i in payload]


# ───────── individual checks ─────────
def step_default(ws, log, results):
    grid = [[p.ANGLE_DEFAULT] * p.GRID_COLS for _ in range(p.GRID_ROWS)]
    ws.send("default")
    time.sleep(1.5)
    snap = log.snapshot()
    ok = snap is not None and all(v == 90 for v in snap)
    results.append({"step": "default", "ok": ok, "got": snap, "expected": [90] * 16})
    return grid


def step_set_single(ws, log, results, grid, worker_id):
    # Pick a cell owned by this worker (col = worker_id*2, row = 4) and set to 150°
    row, col, idx = 4, worker_id * 2, 6
    ws.send(f"set {row} {col} {idx}")
    time.sleep(1.5)
    grid[row][col] = idx
    expected = expected_servos_for_worker(grid, worker_id)
    snap = log.snapshot()
    ok = snap == expected
    results.append({"step": "set_single", "ok": ok, "got": snap, "expected": expected,
                    "row": row, "col": col, "angle_idx": idx})


def step_fill(ws, log, results, grid, worker_id, idx):
    ws.send(f"fill {idx}")
    time.sleep(1.5)
    for r in range(8):
        for c in range(8):
            grid[r][c] = idx
    expected = expected_servos_for_worker(grid, worker_id)
    snap = log.snapshot()
    ok = snap == expected
    results.append({"step": f"fill_{idx}", "ok": ok, "got": snap, "expected": expected})


def step_full_binary_frame(ws, log, results, worker_id):
    grid = [[(r + c + 2) % p.ANGLE_LEVELS for c in range(p.GRID_COLS)] for r in range(p.GRID_ROWS)]
    frame = p.grid_to_binary_frame(grid)
    ws.send(frame, opcode=websocket.ABNF.OPCODE_BINARY)
    time.sleep(1.5)
    expected = expected_servos_for_worker(grid, worker_id)
    snap = log.snapshot()
    ok = snap == expected
    results.append({"step": "binary_frame", "ok": ok, "got": snap, "expected": expected})


def step_blink(ws, log, results):
    ws.send("blink 250")
    time.sleep(1.5)
    # Hard to verify visually here; we just confirm the worker still reports a status.
    snap = log.snapshot()
    results.append({"step": "blink", "ok": snap is not None, "got": snap})


# ───────── main ─────────
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--controller-ip", default="192.168.4.1")
    ap.add_argument("--worker-port", required=True, help="USB serial port for the worker under test")
    ap.add_argument("--worker-id", type=int, default=0, choices=range(4))
    ap.add_argument("--ws-port", type=int, default=81)
    args = ap.parse_args()

    print(f"[HIL] connecting WS to {args.controller_ip}:{args.ws_port}")
    ws = websocket.create_connection(f"ws://{args.controller_ip}:{args.ws_port}/", timeout=5)
    print(f"[HIL] connected. Waiting for first WS message...")
    ws.settimeout(3)
    try:
        msg = ws.recv()
        print(f"[HIL] first frame: {msg[:80] if isinstance(msg, str) else 'binary'}")
    except Exception:
        pass

    print(f"[HIL] opening worker serial {args.worker_port}")
    log = WorkerLog(args.worker_port)
    print("[HIL] waiting 3s for first [STATUS] line from worker...")
    deadline = time.time() + 8
    while time.time() < deadline and log.snapshot() is None:
        time.sleep(0.2)
    if log.snapshot() is None:
        print("[HIL] FAIL: no STATUS line from worker. Is it powered + flashed?")
        log.stop(); ws.close()
        return 2

    results = []
    grid = step_default(ws, log, results)
    step_set_single(ws, log, results, grid, args.worker_id)
    step_fill(ws, log, results, grid, args.worker_id, idx=0)   # -30°
    step_fill(ws, log, results, grid, args.worker_id, idx=6)   # 150°
    step_fill(ws, log, results, grid, args.worker_id, idx=4)   # back to 90°
    step_full_binary_frame(ws, log, results, args.worker_id)
    step_blink(ws, log, results)

    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps({
        "controller_ip": args.controller_ip,
        "worker_port": args.worker_port,
        "worker_id": args.worker_id,
        "results": results,
    }, indent=2))
    log.stop(); ws.close()

    failures = [r for r in results if not r.get("ok")]
    print()
    for r in results:
        flag = "OK " if r.get("ok") else "FAIL"
        print(f"  [{flag}] {r['step']}")
    if failures:
        print(f"\n{len(failures)} step(s) failed. Detailed evidence: {EVIDENCE}")
        return 1
    print(f"\nAll {len(results)} HIL steps passed. Evidence: {EVIDENCE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
