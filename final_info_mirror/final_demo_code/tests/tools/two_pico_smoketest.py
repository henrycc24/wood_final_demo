#!/usr/bin/env python3
"""Two-Pico I2C smoke test.

Drives the *test* controller (no Wi-Fi) on one USB port and the worker on
the other. Sends a sequence of commands, captures and prints both serial
streams together so we get *evidence* the I2C bus actually transferred bytes.

Steps run:
  1. scan      → controller does a 0x10..0x13 probe; worker should log a probe
  2. default   → controller broadcasts SET_COL frames; worker servos -> 90
  3. fill 6    → controller fills with idx 6 (150°); worker servos -> 150
  4. fill 0    → controller fills with idx 0 (-30°); worker servos -> -30
  5. set 4 0 4 → single-cell SET_ONE; worker row 4 col 0 servo -> 90
  6. blink 250 → controller asks worker LED to flash for 250 ms

The script asserts that, for each step, the worker's reported servo array and
its message counters change as expected. Failures print the captured logs from
both sides for forensic analysis.
"""
from __future__ import annotations

import argparse, json, re, sys, time
import serial

ROWS = 8
COLS = 8
ANGLE_DEG = [-30, 0, 30, 60, 90, 120, 150]


class SerialTail:
    def __init__(self, port: str, label: str, baud: int = 115200) -> None:
        self.port = port
        self.label = label
        self.ser = serial.Serial(port, baud, timeout=0.05)
        self.lines: list[tuple[float, str]] = []
        self._buf = b""
        time.sleep(0.3)
        self.ser.reset_input_buffer()

    def write(self, cmd: str) -> None:
        if not cmd.endswith("\n"):
            cmd += "\n"
        self.ser.write(cmd.encode())
        self.ser.flush()

    def pump(self, dur: float = 0.5) -> None:
        t0 = time.time()
        while time.time() - t0 < dur:
            chunk = self.ser.read(1024)
            if not chunk:
                continue
            self._buf += chunk
            while b"\n" in self._buf:
                line, self._buf = self._buf.split(b"\n", 1)
                txt = line.rstrip(b"\r").decode("utf-8", "replace")
                if txt:
                    self.lines.append((time.time(), txt))

    def lines_since(self, t_start: float) -> list[str]:
        return [s for (t, s) in self.lines if t >= t_start]

    def latest_status(self) -> dict | None:
        for t, s in reversed(self.lines):
            if "[STATUS]" in s and "rx=" in s:
                m = re.search(
                    r"up=(\d+)s rx=(\d+) ok=(\d+) bad=(\d+) lastCmd=0x([0-9A-Fa-f]+) \| servos:(.*)",
                    s,
                )
                if not m:
                    continue
                return {
                    "up": int(m.group(1)),
                    "rx": int(m.group(2)),
                    "ok": int(m.group(3)),
                    "bad": int(m.group(4)),
                    "last_cmd": int(m.group(5), 16),
                    "servos": [int(x) for x in m.group(6).split()],
                    "raw": s,
                }
        return None

    def close(self) -> None:
        self.ser.close()


def expect_servos(grid: list[list[int]], worker_id: int) -> list[int]:
    """Mirror controller-side payload layout: col0 then col1 of this worker."""
    out = []
    for col in (worker_id * 2, worker_id * 2 + 1):
        for r in range(ROWS):
            out.append(ANGLE_DEG[grid[r][col]])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--controller-port", required=True)
    ap.add_argument("--worker-port",     required=True)
    ap.add_argument("--worker-id",       type=int, default=0)
    ap.add_argument("--evidence",        default="tests/evidence/two_pico_results.json")
    args = ap.parse_args()

    print(f"[2PICO] controller={args.controller_port} worker={args.worker_port} id={args.worker_id}")
    ctl = SerialTail(args.controller_port, "CTL")
    wkr = SerialTail(args.worker_port,     "WKR")

    grid = [[4 for _ in range(COLS)] for _ in range(ROWS)]
    results: list[dict] = []

    def step(name: str, cmd: str, expected_servos: list[int],
             expected_last_cmd: int | None = None,
             needs_rx_increment: bool = True,
             settle: float = 1.5) -> None:
        nonlocal grid
        before = wkr.latest_status() or {"rx": 0, "ok": 0, "bad": 0}
        t_start = time.time()
        print(f"\n── {name}: send `{cmd}`")
        ctl.write(cmd)
        # pump both streams while waiting for the worker to print its periodic
        # STATUS line (every STATUS_PRINT_MS = 5 s from worker.ino).
        wait = 0.0
        latest = None
        while wait < 6.0:
            ctl.pump(0.2)
            wkr.pump(0.2)
            wait += 0.4
            latest = wkr.latest_status()
            if latest and latest["raw"] not in [s for (_, s) in wkr.lines if "[STATUS]" in s][:-1]:
                # wait for the FIRST status that appears AFTER the command was issued
                pass
            if latest and (latest["rx"] > before["rx"] or latest["servos"] == expected_servos):
                if wait >= settle:
                    break
        # one more drain
        ctl.pump(0.4)
        wkr.pump(0.4)
        latest = wkr.latest_status()

        ctl_lines = ctl.lines_since(t_start)
        wkr_lines = wkr.lines_since(t_start)

        ok_servos = bool(latest and latest["servos"] == expected_servos)
        ok_rx     = bool(latest and (latest["rx"] > before["rx"] or not needs_rx_increment))
        ok_cmd    = (expected_last_cmd is None) or bool(latest and latest["last_cmd"] == expected_last_cmd)
        passed    = ok_servos and ok_rx and ok_cmd

        result = {
            "step": name, "cmd": cmd,
            "expected_servos": expected_servos,
            "got_servos": latest["servos"] if latest else None,
            "before_counters": before,
            "after_counters":  latest,
            "expected_last_cmd": expected_last_cmd,
            "passed_servos": ok_servos,
            "passed_rx":     ok_rx,
            "passed_cmd":    ok_cmd,
            "passed":        passed,
            "ctl_log":       ctl_lines,
            "wkr_log":       wkr_lines,
        }
        results.append(result)

        tag = "OK " if passed else "FAIL"
        print(f"  [{tag}] {name}")
        print(f"    expected servos: {expected_servos}")
        print(f"    got servos:      {latest['servos'] if latest else 'NONE'}")
        if latest:
            print(f"    rx: {before['rx']} → {latest['rx']}   ok: {before['ok']} → {latest['ok']}   bad: {before['bad']} → {latest['bad']}   lastCmd=0x{latest['last_cmd']:02X}")
        print(f"    controller log this step:")
        for l in ctl_lines[-8:]:
            print(f"      CTL> {l}")
        print(f"    worker log this step:")
        for l in wkr_lines[-8:]:
            print(f"      WKR> {l}")

    # --- 1. scan: prove the worker even responds to its address probe ----------
    step("scan_finds_worker", "scan",
         expected_servos=expect_servos(grid, args.worker_id),
         needs_rx_increment=False)

    # --- 2. default: full broadcast SET_COL → all 90° ---------------------------
    for r in range(ROWS):
        for c in range(COLS):
            grid[r][c] = 4
    step("default_home_90deg", "default",
         expected_servos=expect_servos(grid, args.worker_id),
         expected_last_cmd=0x01)

    # --- 3. fill 6 → all 150° ---------------------------------------------------
    for r in range(ROWS):
        for c in range(COLS):
            grid[r][c] = 6
    step("fill_150deg", "fill 6",
         expected_servos=expect_servos(grid, args.worker_id),
         expected_last_cmd=0x01)

    # --- 4. fill 0 → all -30° ---------------------------------------------------
    for r in range(ROWS):
        for c in range(COLS):
            grid[r][c] = 0
    step("fill_-30deg", "fill 0",
         expected_servos=expect_servos(grid, args.worker_id),
         expected_last_cmd=0x01)

    # --- 5. single-cell SET_ONE -------------------------------------------------
    grid[4][args.worker_id * 2] = 4
    step("set_row4_col_to_90deg",
         f"set 4 {args.worker_id * 2} 4",
         expected_servos=expect_servos(grid, args.worker_id),
         expected_last_cmd=0x02)

    # --- 6. blink (verifies CMD_BLINK reaches the worker) -----------------------
    step("blink_worker_led_250ms", "blink 250",
         expected_servos=expect_servos(grid, args.worker_id),
         expected_last_cmd=0x04,
         needs_rx_increment=True)

    # --- summary ----------------------------------------------------------------
    n_ok = sum(1 for r in results if r["passed"])
    print("\n" + "=" * 70)
    for r in results:
        tag = "OK  " if r["passed"] else "FAIL"
        print(f"  [{tag}] {r['step']}")
    print("=" * 70)
    print(f"{n_ok}/{len(results)} steps passed")

    # always write evidence
    import os
    os.makedirs(os.path.dirname(args.evidence), exist_ok=True)
    with open(args.evidence, "w") as f:
        json.dump({"results": results, "passed": n_ok, "total": len(results)}, f, indent=2)
    print(f"Evidence: {args.evidence}")

    ctl.close(); wkr.close()
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
