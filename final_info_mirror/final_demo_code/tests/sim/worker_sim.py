"""Pure-Python model of the worker firmware (worker/worker.ino + i2c_slave.cpp).

Useful for unit testing because we can drive it with raw I2C bytes and inspect
the resulting servo state without flashing hardware.
"""

from __future__ import annotations

from . import protocol as p


class WorkerSim:
    def __init__(self, worker_id: int):
        if worker_id < 0 or worker_id >= p.NUM_WORKERS:
            raise ValueError("worker_id out of range")
        self.id = worker_id
        self.address = p.WORKER_ADDRS[worker_id]
        # 16 servo angle indices; default 4 (= 90 deg) — matches servo_bank::begin().
        self.angles_idx = [p.ANGLE_DEFAULT] * 16
        self.messages = 0
        self.good = 0
        self.bad = 0
        self.last_cmd = 0
        self.blink_request = None  # last requested blink duration in ms, or None

    # ── public helpers (mirror the C API) ─────────────────────────────────
    def cell_index(self, col_in_worker: int, row: int) -> int:
        return col_in_worker * 8 + row   # col0->0..7, col1->8..15

    def angle_deg(self, servo_index: int) -> int:
        return p.ANGLES_DEG[self.angles_idx[servo_index]]

    def reset(self):
        self.angles_idx = [p.ANGLE_DEFAULT] * 16
        self.messages = self.good = self.bad = 0
        self.last_cmd = 0
        self.blink_request = None

    # ── wire-level entrypoint ─────────────────────────────────────────────
    def deliver(self, frame: bytes) -> bool:
        """Apply a single I2C transaction. Returns True if accepted."""
        self.messages += 1
        if len(frame) < 2:
            self.bad += 1
            return False
        cmd = frame[0]
        body = frame[:-1]
        recv_cs = frame[-1]
        want_cs = p.xor_checksum(body)
        if recv_cs != want_cs:
            self.bad += 1
            return False
        self.last_cmd = cmd

        if cmd == p.CMD_SET_COL:
            # 11 bytes: cmd, colInWorker, 8 angles, cs
            if len(frame) != 11:
                self.bad += 1
                return False
            col_in_worker = frame[1] & 0x01
            base = col_in_worker * 8
            for r in range(8):
                idx = frame[2 + r] & 0x07
                if idx >= p.ANGLE_LEVELS:
                    idx = p.ANGLE_DEFAULT
                self.angles_idx[base + r] = idx
            self.good += 1
            return True

        if cmd == p.CMD_SET_ONE:
            if len(frame) != 5:
                self.bad += 1
                return False
            col, row, ang = frame[1] & 1, frame[2] & 0x07, frame[3] & 0x07
            i = self.cell_index(col, row)
            self.angles_idx[i] = ang
            self.good += 1
            return True

        if cmd == p.CMD_PING:
            if len(frame) != 2:
                self.bad += 1
                return False
            self.good += 1
            return True

        if cmd == p.CMD_BLINK:
            if len(frame) != 4:
                self.bad += 1
                return False
            ms = (frame[1] << 8) | frame[2]
            self.blink_request = ms
            self.good += 1
            return True

        self.bad += 1
        return False
