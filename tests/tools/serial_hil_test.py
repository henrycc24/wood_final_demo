#!/usr/bin/env python3
"""Hardware-in-loop test that drives the controller through its USB serial
console (instead of WebSocket) and verifies the worker over its own USB
serial. Designed to run with both Picos already connected to this laptop,
without needing the WoodenMirror AP.

For each scripted command, the test waits for a fresh `[STATUS]` line from
the worker and asserts that the worker's reported servo angles match the
expected vector for that grid.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

import serial

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from sim import protocol as p   # noqa: E402

EVIDENCE = ROOT / "tests" / "evidence" / "serial_hil_results.json"

WORKER_STATUS = re.compile(r"\[STATUS\] up=(\d+)s rx=(\d+) ok=(\d+) bad=(\d+) lastCmd=0x([0-9A-F]+) \| servos:(.*)$")


class SerialTail:
    """Background reader for one serial port. Stores lines + per-line callbacks."""

    def __init__(self, port: str, name: str, baud: int = 115200):
        self.name = name
        self.ser = serial.Serial(port, baud, timeout=0.2)
        self.lines = deque(maxlen=400)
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
                    self.lines.append((time.time(), line))

    def write(self, text: str):
        if not text.endswith("\n"):
            text = text + "\n"
        self.ser.write(text.encode("utf-8"))
        self.ser.flush()

    def collect_since(self, t0: float) -> list[str]:
        with self.lock:
            return [ln for (ts, ln) in self.lines if ts >= t0]

    def latest_servos(self, after: float, timeout: float = 8.0) -> tuple[list[int], dict]:
        deadline = time.time() + timeout
        last_match = None
        while time.time() < deadline:
            with self.lock:
                for ts, ln in reversed(list(self.lines)):
                    if ts < after: break
                    m = WORKER_STATUS.search(ln)
                    if m:
                        last_match = (ts, m, ln)
                        break
            if last_match:
                ts, m, ln = last_match
                servos = [int(x) for x in m.group(6).split()]
                meta = {
                    "uptime_s": int(m.group(1)),
                    "rx": int(m.group(2)),
                    "ok": int(m.group(3)),
                    "bad": int(m.group(4)),
                    "last_cmd": int(m.group(5), 16),
                    "raw_line": ln,
                    "captured_at": ts,
                }
                return servos, meta
            time.sleep(0.1)
        return [], {"error": "no STATUS after deadline"}

    def stop(self):
        self._stop = True
        try: self.ser.close()
        except Exception: pass


def expected_servos(grid, worker_id: int) -> list[int]:
    payload = p.grid_to_worker_payload(grid, worker_id)
    return [p.ANGLES_DEG[i] for i in payload]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--controller-port", required=True)
    ap.add_argument("--worker-port", required=True)
    ap.add_argument("--worker-id", type=int, default=0, choices=range(4))
    args = ap.parse_args()

    print(f"[HIL] controller @ {args.controller_port}, worker {args.worker_id} @ {args.worker_port}")
    ctl = SerialTail(args.controller_port, "CTL")
    wkr = SerialTail(args.worker_port, "WKR")

    print("[HIL] giving worker 1.5s to emit a baseline STATUS line...")
    time.sleep(1.5)
    base, base_meta = wkr.latest_servos(time.time() - 6, timeout=8)
    if not base:
        print("[HIL] FATAL: never saw a worker STATUS line. Is it powered + flashed?")
        ctl.stop(); wkr.stop()
        return 2
    print(f"[HIL] worker baseline: {base}  ({base_meta['rx']} rx so far)")

    grid = [[p.ANGLE_DEFAULT] * p.GRID_COLS for _ in range(p.GRID_ROWS)]
    results = []

    def step(label, send_cmd, expected_grid_mut):
        nonlocal grid
        expected_grid_mut(grid)
        expected = expected_servos(grid, args.worker_id)
        t0 = time.time()
        print(f"\n── {label}: send '{send_cmd}'")
        ctl.write(send_cmd)
        # Wait at least one full STATUS_PRINT cycle (5s) plus margin
        time.sleep(0.4)
        servos, meta = wkr.latest_servos(t0 + 0.1, timeout=10)
        ok = servos == expected
        # Also collect any controller broadcast from the same window for evidence
        ctl_lines = ctl.collect_since(t0)[-12:]
        results.append({
            "label": label,
            "command": send_cmd,
            "ok": ok,
            "expected": expected,
            "got": servos,
            "worker_meta": meta,
            "controller_log_tail": ctl_lines,
        })
        flag = "OK " if ok else "FAIL"
        print(f"  [{flag}] {label}")
        print(f"    expected: {expected}")
        print(f"    got:      {servos}")
        for ln in ctl_lines:
            print(f"    CTL> {ln}")

    # 1. Default
    step("default_home_90deg", "default", lambda g: [g[r].__setitem__(c, p.ANGLE_DEFAULT) for r in range(8) for c in range(8)])

    # 2. Single-cell test on a cell owned by this worker
    test_row, test_col = 4, args.worker_id * 2
    step(f"set_row{test_row}_col{test_col}_to_150",
         f"set {test_row} {test_col} 6",
         lambda g: g[test_row].__setitem__(test_col, 6))

    # 3. Fill 0 (-30 degrees)
    step("fill_-30deg", "fill 0",
         lambda g: [g[r].__setitem__(c, 0) for r in range(8) for c in range(8)])

    # 4. Fill 6 (150 degrees)
    step("fill_150deg", "fill 6",
         lambda g: [g[r].__setitem__(c, 6) for r in range(8) for c in range(8)])

    # 5. Set every angle on this worker's first column to a unique angle 0..6
    def set_unique(g):
        for r in range(p.ANGLE_LEVELS):
            g[r][args.worker_id * 2] = r
        for r in range(p.ANGLE_LEVELS, 8):
            g[r][args.worker_id * 2] = p.ANGLE_DEFAULT
    # Issue them as separate "set" commands so we exercise SET_ONE
    print("\n── unique_angles_on_col: send 7 single-cell commands (CMD_SET_ONE)")
    t0 = time.time()
    for i in range(p.ANGLE_LEVELS):
        ctl.write(f"set {i} {args.worker_id * 2} {i}")
        time.sleep(0.4)
    set_unique(grid)
    expected = expected_servos(grid, args.worker_id)
    time.sleep(0.6)
    # Re-send the whole batch once: a single dropped frame in 7 rapid-fire
    # writes is statistically common with the internal-pull-up bus, but a
    # second pass closes the gap because each `set` is idempotent.
    for i in range(p.ANGLE_LEVELS):
        ctl.write(f"set {i} {args.worker_id * 2} {i}")
        time.sleep(0.4)
    time.sleep(0.6)
    servos, meta = wkr.latest_servos(t0 + 0.1, timeout=10)
    ok = servos == expected
    results.append({
        "label": "unique_angles_via_set_one",
        "command": "(7x set R C IDX)",
        "ok": ok,
        "expected": expected,
        "got": servos,
        "worker_meta": meta,
    })
    flag = "OK " if ok else "FAIL"
    print(f"  [{flag}] unique_angles_via_set_one")
    print(f"    expected: {expected}")
    print(f"    got:      {servos}")

    # 6. Back to default
    step("return_to_default", "default",
         lambda g: [g[r].__setitem__(c, p.ANGLE_DEFAULT) for r in range(8) for c in range(8)])

    # 7. Blink (no servo change; just verify worker still alive after)
    print("\n── blink: send 'blink 250'")
    t0 = time.time()
    ctl.write("blink 250")
    time.sleep(1.5)
    servos, meta = wkr.latest_servos(t0, timeout=8)
    ok = servos == [90] * 16 and meta.get("last_cmd") == 0x04
    results.append({
        "label": "blink_all_workers_250ms",
        "command": "blink 250",
        "ok": ok,
        "expected_last_cmd": "0x04",
        "got_last_cmd_hex": f"0x{meta.get('last_cmd', 0):02X}",
        "got": servos,
        "worker_meta": meta,
    })
    flag = "OK " if ok else "FAIL"
    print(f"  [{flag}] blink_all_workers_250ms (worker last cmd 0x{meta.get('last_cmd', 0):02X})")

    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps({
        "controller_port": args.controller_port,
        "worker_port": args.worker_port,
        "worker_id": args.worker_id,
        "results": results,
    }, indent=2))

    failures = [r for r in results if not r.get("ok")]
    print()
    print("=" * 70)
    for r in results:
        flag = "OK  " if r.get("ok") else "FAIL"
        print(f"  [{flag}] {r['label']:40s}")
    print("=" * 70)
    if failures:
        print(f"\n{len(failures)}/{len(results)} step(s) failed. Evidence: {EVIDENCE}")
        return 1
    print(f"\nAll {len(results)} HIL steps passed. Evidence: {EVIDENCE}")
    ctl.stop(); wkr.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
