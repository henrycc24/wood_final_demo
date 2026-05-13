#!/usr/bin/env python3
"""Exercise palette angles via USB-serial CLI and capture worker STATUS evidence.

Drives `set R C ANGLE_IDX` on the controller, reads the worker's `[STATUS]` line,
and checks reported degrees vs `ANGLE_DEG` in firmware (SG90 palette:
30, 60, 90, 120, 150).

Pulse width itself is asserted in-unit by tests/test_servo_bank_pwm.py; this
tool proves the wired path applies the firmware's degree indices.

Example:
  python3 tests/tools/verify_servo_pwm.py \\
      --controller-port /dev/tty.usbmodem1101 \\
      --worker-port /dev/tty.usbmodem1102 \\
      --worker-id 0
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

import serial

ANGLE_DEG = [30, 60, 90, 120, 150]
GRID = 8

SERVO_LINE = re.compile(r"\| servos:(.*)$")


def parse_servos(line: str) -> list[int] | None:
    m = SERVO_LINE.search(line)
    if not m:
        return None
    try:
        return [int(x) for x in m.group(1).split()]
    except ValueError:
        return None


def drain_and_wait_status(wser: serial.Serial, started: float) -> tuple[list[int], str] | None:
    deadline = time.time() + 9.0
    buf = b""
    while time.time() < deadline:
        buf += wser.read(512)
        while b"\n" in buf:
            ln, buf = buf.split(b"\n", 1)
            txt = ln.decode("utf-8", "replace").rstrip("\r")
            if "[STATUS]" in txt and "servos:" in txt:
                pv = parse_servos(txt)
                if pv:
                    # Any status after command start
                    return pv, txt
        time.sleep(0.03)
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--controller-port", required=True)
    ap.add_argument("--worker-port", required=True)
    ap.add_argument("--worker-id", type=int, default=0, choices=range(4))
    ap.add_argument("--evidence", default="tests/evidence/servo_pwm_hil.json")
    args = ap.parse_args()

    cser = serial.Serial(args.controller_port, 115200, timeout=0.05)
    wser = serial.Serial(args.worker_port, 115200, timeout=0.05)
    time.sleep(0.2)
    cser.reset_input_buffer()
    wser.reset_input_buffer()

    def ctl(cmd: str) -> None:
        if not cmd.endswith("\n"):
            cmd += "\n"
        cser.write(cmd.encode())
        cser.flush()

    ctl("default")
    time.sleep(0.8)

    wcol_a = args.worker_id * 2
    cases: list[dict] = []

    def check(name: str, cmd: str, row: int, col: int, idx: int) -> None:
        t0 = time.time()
        ctl(cmd)
        res = drain_and_wait_status(wser, t0)
        col_in_w = col % 2
        row_idx = row if col_in_w == 0 else row + GRID
        exp = ANGLE_DEG[idx]
        if not res:
            cases.append({"name": name, "cmd": cmd, "passed": False, "error": "timeout"})
            return
        got_list, raw = res
        got_deg = got_list[row_idx]
        ok = got_deg == exp
        cases.append({
            "name": name,
            "cmd": cmd,
            "row": row,
            "col": col,
            "angle_idx": idx,
            "expected_deg": exp,
            "got_deg": got_deg,
            "passed": ok,
            "status_raw_tail": raw[-120:],
        })

    # All five palette steps on two cells belonging to this worker
    for idx, deg in enumerate(ANGLE_DEG):
        check(f"r0_c{wcol_a}_{deg}", f"set 0 {wcol_a} {idx}", 0, wcol_a, idx)

    wc1 = wcol_a + 1
    if wc1 < GRID:
        for idx in range(len(ANGLE_DEG)):
            check(f"r1_c{wc1}_idx{idx}", f"set 1 {wc1} {idx}", 1, wc1, idx)

    summary = {
        "worker_id": args.worker_id,
        "passed_steps": sum(1 for x in cases if x.get("passed")),
        "total_steps": len(cases),
        "palette_degrees": ANGLE_DEG,
    }

    os.makedirs(os.path.dirname(args.evidence) or ".", exist_ok=True)
    with open(args.evidence, "w") as f:
        json.dump({"summary": summary, "cases": cases}, f, indent=2)

    cser.close()
    wser.close()

    fail = summary["total_steps"] - summary["passed_steps"]
    print(json.dumps(summary, indent=2))
    print(f"Evidence → {args.evidence}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
