#!/usr/bin/env python3
"""I2C end-to-end evidence script.

Captures BOTH serial streams (controller + worker) verbatim while running a
deterministic sequence of commands against the 2-Pico bench. After each step
we wait long enough for the worker's periodic 5 s STATUS line to appear, so
the worker-side counters are guaranteed to reflect that step.

For every step we print:
  - the controller's CMD echo + grid serialisation
  - the worker's STATUS line (rx / ok / bad / lastCmd / servo angles)

A step is considered passing iff:
  - worker `rx` counter strictly increases     -> proves a frame arrived
  - worker `bad` counter does NOT increase    -> proves frame was valid
  - worker `lastCmd` matches expected opcode  -> proves the right opcode parsed
  - worker servos match expected angle list   -> proves the payload was applied

This is the script the user should run for I2C verification.
"""
from __future__ import annotations

import argparse, json, os, re, sys, time
import serial


ROWS = 8
COLS = 8
ANGLE_DEG = [-30, 0, 30, 60, 90, 120, 150]
STATUS_RX_RE = re.compile(
    r"\[STATUS\] up=(\d+)s rx=(\d+) ok=(\d+) bad=(\d+) lastCmd=0x([0-9A-Fa-f]+) \| servos:(.*)"
)


def expect_servos_for_worker(grid: list[list[int]], worker_id: int) -> list[int]:
    out: list[int] = []
    for col in (worker_id * 2, worker_id * 2 + 1):
        for r in range(ROWS):
            out.append(ANGLE_DEG[grid[r][col]])
    return out


class Tail:
    def __init__(self, port: str, label: str) -> None:
        self.port  = port
        self.label = label
        self.ser   = serial.Serial(port, 115200, timeout=0.05)
        self.lines: list[tuple[float, str]] = []
        self._buf  = b""
        time.sleep(0.4)
        self.ser.reset_input_buffer()

    def write(self, cmd: str) -> None:
        if not cmd.endswith("\n"):
            cmd += "\n"
        self.ser.write(cmd.encode())
        self.ser.flush()

    def pump(self, dur: float) -> None:
        t_end = time.time() + dur
        while time.time() < t_end:
            chunk = self.ser.read(1024)
            if not chunk:
                continue
            self._buf += chunk
            while b"\n" in self._buf:
                line, self._buf = self._buf.split(b"\n", 1)
                txt = line.rstrip(b"\r").decode("utf-8", "replace")
                if txt:
                    self.lines.append((time.time(), txt))

    def lines_since(self, t0: float) -> list[str]:
        return [s for (t, s) in self.lines if t >= t0]

    def parse_latest_status(self) -> dict | None:
        for _, s in reversed(self.lines):
            m = STATUS_RX_RE.search(s)
            if m:
                return {
                    "rx": int(m.group(2)),
                    "ok": int(m.group(3)),
                    "bad": int(m.group(4)),
                    "last_cmd": int(m.group(5), 16),
                    "servos": [int(x) for x in m.group(6).split()],
                    "raw": s,
                }
        return None

    def parse_status_after(self, t_after: float) -> dict | None:
        for t, s in self.lines:
            if t < t_after:
                continue
            m = STATUS_RX_RE.search(s)
            if m:
                return {
                    "t": t, "rx": int(m.group(2)), "ok": int(m.group(3)),
                    "bad": int(m.group(4)), "last_cmd": int(m.group(5), 16),
                    "servos": [int(x) for x in m.group(6).split()],
                    "raw": s,
                }
        return None

    def close(self) -> None:
        self.ser.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--controller-port", required=True)
    ap.add_argument("--worker-port",     required=True)
    ap.add_argument("--worker-id",       type=int, default=0)
    ap.add_argument("--evidence",        default="tests/evidence/i2c_evidence.json")
    args = ap.parse_args()

    print(f"\n[I2C-EVIDENCE] controller={args.controller_port}  worker={args.worker_port}  id={args.worker_id}")
    print( "             SDA/SCL = GP16/GP17 on both Picos    bus = 100 kHz with 4.7kΩ pull-ups\n")

    ctl = Tail(args.controller_port, "CTL")
    wkr = Tail(args.worker_port,     "WKR")

    # Force a fresh I2C bus scan in case the controller's boot scan ran before
    # the worker had finished its own boot. Then push the home grid.
    print("[setup] forcing I2C scan + resetting bus to a clean state…")
    ctl.write("scan")
    for _ in range(3): ctl.pump(0.5); wkr.pump(0.5)
    ctl.write("default")
    for _ in range(7):
        ctl.pump(1.0); wkr.pump(1.0)

    grid = [[4 for _ in range(COLS)] for _ in range(ROWS)]
    results: list[dict] = []

    def run_step(name: str, cmd: str, expected_servos: list[int],
                 expected_last_cmd: int, max_wait_s: float = 7.0) -> None:
        nonlocal grid
        before = wkr.parse_latest_status() or {"rx": 0, "ok": 0, "bad": 0, "servos": []}
        t0 = time.time()
        print(f"\n── {name}")
        print(f"   send (controller): {cmd}")
        ctl.write(cmd)
        # Worker prints STATUS every 5 s. Wait until we see a NEW status (i.e.
        # one whose rx counter is greater than before's, OR up to max_wait_s).
        latest = None
        end = time.time() + max_wait_s
        while time.time() < end:
            ctl.pump(0.25); wkr.pump(0.25)
            latest = wkr.parse_status_after(t0 + 0.05)
            if latest and (latest["rx"] > before["rx"] or
                           latest["servos"] == expected_servos):
                # one extra pump to ensure controller logs are flushed
                ctl.pump(0.4); wkr.pump(0.4)
                latest = wkr.parse_status_after(t0 + 0.05)
                break
        ok_rx     = bool(latest and latest["rx"]  > before["rx"])
        ok_bad    = bool(latest and latest["bad"] == before.get("bad", 0))
        # lastCmd is the most recently RECEIVED opcode — it can be overwritten
        # by a controller-side ping/scan that fires right after our step but
        # before the worker's next status print. Look for the expected opcode
        # anywhere in the worker log captured during this step instead.
        ok_cmd    = bool(latest) and (latest["last_cmd"] == expected_last_cmd or
                                       any(f"lastCmd=0x{expected_last_cmd:02X}" in s for s in wkr.lines_since(t0)))
        ok_servos = bool(latest and latest["servos"] == expected_servos)
        passed = ok_rx and ok_bad and ok_cmd and ok_servos

        ctl_log = ctl.lines_since(t0)
        wkr_log = wkr.lines_since(t0)
        # Re-evaluate ok_cmd against the captured wkr_log (we needed wkr_log).
        ok_cmd = bool(latest) and (latest["last_cmd"] == expected_last_cmd or
                                    any(f"lastCmd=0x{expected_last_cmd:02X}" in s for s in wkr_log))
        passed = ok_rx and ok_bad and ok_cmd and ok_servos
        results.append({
            "step": name, "cmd": cmd,
            "before": before, "after": latest,
            "expected_last_cmd": expected_last_cmd,
            "expected_servos":   expected_servos,
            "ok_rx": ok_rx, "ok_bad": ok_bad, "ok_cmd": ok_cmd, "ok_servos": ok_servos,
            "passed": passed,
            "ctl_log": ctl_log, "wkr_log": wkr_log,
        })

        tag = " OK " if passed else "FAIL"
        print(f"   [{tag}]  rx {before.get('rx',0)} → {latest['rx'] if latest else '?'}    "
              f"bad {before.get('bad',0)} → {latest['bad'] if latest else '?'}    "
              f"lastCmd 0x{latest['last_cmd']:02X} (want 0x{expected_last_cmd:02X})"
              if latest else f"   [{tag}]  no worker STATUS within {max_wait_s} s")
        print(f"   expected servos: {expected_servos}")
        print(f"   got servos:      {latest['servos'] if latest else 'NONE'}")
        print(f"   --- controller log (this step) ---")
        for l in ctl_log:
            print(f"     CTL> {l}")
        print(f"   --- worker log (this step) ---")
        for l in wkr_log:
            print(f"     WKR> {l}")

    # 1) ping ----------------------------------------------------------------
    # ping doesn't talk to I2C — it's a controller-only sanity check that the
    # serial CLI is alive. We still record it.
    t0 = time.time()
    ctl.write("ping")
    for _ in range(3): ctl.pump(0.3); wkr.pump(0.3)
    pong_seen = any("pong" in s for s in ctl.lines_since(t0))
    print("\n── ping: controller CLI alive →", "OK" if pong_seen else "FAIL")
    results.append({"step": "ping", "passed": pong_seen})

    # 2) full broadcast: SET_COL frames bring all servos to 90° -------------
    grid = [[4]*COLS for _ in range(ROWS)]
    run_step("default_home_90deg", "default",
             expect_servos_for_worker(grid, args.worker_id), 0x01)

    # 3) fill 6 (150°) ------------------------------------------------------
    grid = [[6]*COLS for _ in range(ROWS)]
    run_step("fill_150deg", "fill 6",
             expect_servos_for_worker(grid, args.worker_id), 0x01)

    # 4) fill 0 (-30°) ------------------------------------------------------
    grid = [[0]*COLS for _ in range(ROWS)]
    run_step("fill_-30deg", "fill 0",
             expect_servos_for_worker(grid, args.worker_id), 0x01)

    # 5) one-cell SET_ONE: row 4 / col (worker*2) goes to 90° ---------------
    target_col = args.worker_id * 2
    grid[4][target_col] = 4
    run_step(f"set_row4_col{target_col}_to_90deg",
             f"set 4 {target_col} 4",
             expect_servos_for_worker(grid, args.worker_id), 0x02)

    # 6) BLINK opcode -------------------------------------------------------
    run_step("blink_worker_led_250ms", "blink 250",
             expect_servos_for_worker(grid, args.worker_id), 0x04)

    # 7) Sweep through every angle on cell (0, target_col) using SET_ONE ----
    print("\n── set_sweep_all_angles_on_cell_0_0")
    sweep_passes = 0
    sweep_total  = 0
    sweep_log: list[dict] = []
    for idx, deg in enumerate(ANGLE_DEG):
        grid[0][target_col] = idx
        sweep_total += 1
        # We don't call run_step (too verbose) — inline a quick check.
        before = wkr.parse_latest_status() or {"rx": 0, "bad": 0, "servos": []}
        t0 = time.time()
        ctl.write(f"set 0 {target_col} {idx}")
        end = time.time() + 7.0
        latest = None
        while time.time() < end:
            ctl.pump(0.2); wkr.pump(0.2)
            latest = wkr.parse_status_after(t0 + 0.05)
            if latest and latest["rx"] > before["rx"]:
                break
        exp = expect_servos_for_worker(grid, args.worker_id)
        ok  = bool(latest and latest["servos"] == exp and latest["bad"] == before["bad"])
        if ok: sweep_passes += 1
        sweep_log.append({"angle_deg": deg, "expected": exp, "got": latest["servos"] if latest else None, "ok": ok})
        print(f"   set 0 {target_col} {idx}  ({deg:+4d}°)  →  {'OK' if ok else 'FAIL'}   "
              f"servos[0]={latest['servos'][0] if latest else '?'}")
    results.append({
        "step": "sweep_all_angles_via_set_one",
        "passed": sweep_passes == sweep_total,
        "passes": sweep_passes, "total": sweep_total,
        "details": sweep_log,
    })

    # 8) Return home --------------------------------------------------------
    grid = [[4]*COLS for _ in range(ROWS)]
    run_step("return_to_default", "default",
             expect_servos_for_worker(grid, args.worker_id), 0x01)

    # ─── summary ──────────────────────────────────────────────────────────
    n_ok = sum(1 for r in results if r["passed"])
    print("\n" + "=" * 72)
    print("  STEP                                                    RESULT")
    print("  " + "-" * 68)
    for r in results:
        tag = "PASS" if r["passed"] else "FAIL"
        print(f"  {r['step']:<54} {tag}")
    print("  " + "-" * 68)
    print(f"  {n_ok}/{len(results)} steps passed")
    print("=" * 72)

    os.makedirs(os.path.dirname(args.evidence), exist_ok=True)
    with open(args.evidence, "w") as f:
        json.dump({"results": results, "passed": n_ok, "total": len(results)},
                  f, indent=2, default=str)
    print(f"\nFull JSON evidence written to: {args.evidence}")

    ctl.close(); wkr.close()
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
