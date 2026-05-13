"""Pure-Python model of the controller firmware (controller/*).

Replicates:
  - the angle grid (grid::*)
  - the I2C dispatch (i2c_master::*) with a sync cache
  - the WebSocket text/binary command parser (ap_server::handle*)
  - the pattern engine (patterns::*)

Couples to a list of WorkerSim instances so an end-to-end test can drive a
realistic full pipeline (UI command -> grid -> I2C bytes -> 4 workers).
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from . import protocol as p
from .worker_sim import WorkerSim


class ControllerSim:
    def __init__(self, workers: Optional[List[WorkerSim]] = None):
        self.workers = workers or [WorkerSim(i) for i in range(p.NUM_WORKERS)]
        self.grid = [[p.ANGLE_DEFAULT for _ in range(p.GRID_COLS)] for _ in range(p.GRID_ROWS)]
        self.last_payload = [None] * p.NUM_WORKERS
        self.frames_sent = 0
        self.frames_failed = 0
        self.tx_log = []          # list of (worker_id, bytes)
        self.broadcast_log = []   # list of text strings the controller would broadcast

        self.mode = "stop"
        self.speed_ms = 200
        self.tick_idx = 0
        self.sweep_col = 0
        self.sweep_row = 0
        self.sweep_ang = 0

    # ── grid ─────────────────────────────────────────────────────────────
    def grid_fill(self, idx: int):
        v = idx if 0 <= idx < p.ANGLE_LEVELS else p.ANGLE_DEFAULT
        for r in range(p.GRID_ROWS):
            for c in range(p.GRID_COLS):
                self.grid[r][c] = v

    def grid_set(self, row: int, col: int, idx: int) -> bool:
        if not (0 <= row < p.GRID_ROWS and 0 <= col < p.GRID_COLS):
            return False
        if not (0 <= idx < p.ANGLE_LEVELS):
            return False
        if self.grid[row][col] == idx:
            return False
        self.grid[row][col] = idx
        return True

    def grid_serialize_text(self) -> str:
        flat = ",".join(str(self.grid[r][c]) for r in range(p.GRID_ROWS) for c in range(p.GRID_COLS))
        return "grid:" + flat

    # ── I2C ──────────────────────────────────────────────────────────────
    def _send(self, worker_id: int, frame: bytes):
        self.tx_log.append((worker_id, frame))
        ok = self.workers[worker_id].deliver(frame)
        if ok:
            self.frames_sent += 1
        else:
            self.frames_failed += 1
        return ok

    def sync_all(self, force: bool = False):
        for w in range(p.NUM_WORKERS):
            payload = p.grid_to_worker_payload(self.grid, w)
            if not force and self.last_payload[w] == payload:
                continue
            frame_col0, frame_col1 = p.encode_set_all(payload)
            self._send(w, frame_col0)
            self._send(w, frame_col1)
            self.last_payload[w] = payload

    def send_one(self, row: int, col: int, idx: int) -> bool:
        worker_id = col // p.COLS_PER_WORKER
        col_in_worker = col % p.COLS_PER_WORKER
        frame = p.encode_set_one(col_in_worker, row, idx)
        ok = self._send(worker_id, frame)
        # Update the dispatch cache so the next sync_all doesn't resend.
        if ok and self.last_payload[worker_id] is not None:
            buf = bytearray(self.last_payload[worker_id])
            off = row if col_in_worker == 0 else 8 + row
            buf[off] = idx & 0x07
            self.last_payload[worker_id] = bytes(buf)
        return ok

    def ping(self, worker_id: int) -> bool:
        return self._send(worker_id, p.encode_ping())

    def blink_all(self, duration_ms: int):
        frame = p.encode_blink(duration_ms)
        for w in range(p.NUM_WORKERS):
            self._send(w, frame)

    # ── WebSocket text command parser (mirrors ap_server.cpp::handleText) ─
    def ws_text(self, cmd: str):
        cmd = cmd.strip()
        if cmd == "ping":
            self.broadcast_log.append("pong"); return
        if cmd == "default":
            self.mode = "stop"
            self.grid_fill(p.ANGLE_DEFAULT)
            self.sync_all(force=True)
            self.broadcast_log.append(self.grid_serialize_text()); return
        if cmd.startswith("fill "):
            v = int(cmd.split()[1])
            self.mode = "stop"
            self.grid_fill(v)
            self.sync_all(force=True)
            self.broadcast_log.append(self.grid_serialize_text()); return
        if cmd.startswith("set "):
            _, r, c, a = cmd.split()
            r, c, a = int(r), int(c), int(a)
            self.mode = "stop"
            if self.grid_set(r, c, a):
                self.send_one(r, c, a)
            self.broadcast_log.append(self.grid_serialize_text()); return
        if cmd.startswith("speed "):
            self.speed_ms = max(20, min(5000, int(cmd.split()[1]))); return
        if cmd.startswith("pattern "):
            name = cmd.split()[1]
            if name in ("wave", "gradient", "gradwave", "ripple", "checker", "march", "march-row", "march-diag"):
                self.mode = name
                self.tick_idx = 0
            elif name == "stop":
                self.mode = "stop"
            else:
                self.broadcast_log.append("err:unknown pattern")
            return
        if cmd.startswith("sweep "):
            on = cmd.split()[1] == "on"
            self.mode = "sweep" if on else "stop"
            self.sweep_col = self.sweep_row = self.sweep_ang = 0
            return
        if cmd.startswith("blink "):
            ms = max(20, min(5000, int(cmd.split()[1])))
            self.blink_all(ms); return
        self.broadcast_log.append("err:unknown")

    # ── WebSocket binary frame ───────────────────────────────────────────
    def ws_binary(self, frame: bytes):
        if len(frame) != 65 or frame[0] != 0xFE:
            return
        self.mode = "stop"
        for r in range(p.GRID_ROWS):
            for c in range(p.GRID_COLS):
                v = frame[1 + r * p.GRID_COLS + c] & 0x07
                if v >= p.ANGLE_LEVELS:
                    v = p.ANGLE_DEFAULT
                self.grid[r][c] = v
        self.sync_all()
        self.broadcast_log.append(self.grid_serialize_text())

    # ── pattern tick (call repeatedly to advance) ─────────────────────────
    def render_pattern_step(self):
        TRI = [2, 3, 4, 5, 6, 5, 4, 3]
        if self.mode == "wave":
            cx = p.GRID_COLS // 2
            cy = p.GRID_ROWS // 2
            for r in range(p.GRID_ROWS):
                for c in range(p.GRID_COLS):
                    md = abs(r - cy) + abs(c - cx)
                    self.grid[r][c] = TRI[(md + 2 * self.tick_idx) & 7]
        elif self.mode == "gradient":
            for r in range(p.GRID_ROWS):
                for c in range(p.GRID_COLS):
                    self.grid[r][c] = ((r + c + self.tick_idx) % 5) + 2
        elif self.mode == "gradwave":
            for r in range(p.GRID_ROWS):
                for c in range(p.GRID_COLS):
                    self.grid[r][c] = TRI[(self.tick_idx + 3 * c + r) & 7]
        elif self.mode == "ripple":
            for r in range(p.GRID_ROWS):
                for c in range(p.GRID_COLS):
                    d = (c - 4) ** 2 + (r - 4) ** 2
                    self.grid[r][c] = TRI[(d + self.tick_idx) & 7]
        elif self.mode == "checker":
            for r in range(p.GRID_ROWS):
                for c in range(p.GRID_COLS):
                    self.grid[r][c] = 6 if ((r + c + self.tick_idx) & 1) else 2
        elif self.mode == "march":
            front_col = self.tick_idx % p.GRID_COLS
            for r in range(p.GRID_ROWS):
                for c in range(p.GRID_COLS):
                    dist = c - front_col
                    if dist < 0:
                        dist += p.GRID_COLS
                    if dist == 0:
                        self.grid[r][c] = 2
                    elif dist == 1:
                        self.grid[r][c] = 3
                    elif dist == 2:
                        self.grid[r][c] = 4
                    else:
                        self.grid[r][c] = 6
        elif self.mode == "march-row":
            front_row = self.tick_idx % p.GRID_ROWS
            for r in range(p.GRID_ROWS):
                for c in range(p.GRID_COLS):
                    dist = r - front_row
                    if dist < 0:
                        dist += p.GRID_ROWS
                    if dist == 0:
                        self.grid[r][c] = 2
                    elif dist == 1:
                        self.grid[r][c] = 3
                    elif dist == 2:
                        self.grid[r][c] = 4
                    else:
                        self.grid[r][c] = 6
        elif self.mode == "march-diag":
            n_diag = p.GRID_ROWS + p.GRID_COLS - 1
            front = self.tick_idx % n_diag
            for r in range(p.GRID_ROWS):
                for c in range(p.GRID_COLS):
                    d = r + c
                    dist = d - front
                    if dist < 0:
                        dist += n_diag
                    if dist == 0:
                        self.grid[r][c] = 2
                    elif dist == 1:
                        self.grid[r][c] = 3
                    elif dist == 2:
                        self.grid[r][c] = 4
                    else:
                        self.grid[r][c] = 6
        elif self.mode == "sweep":
            self.grid_fill(p.ANGLE_DEFAULT)
            self.grid[self.sweep_row][self.sweep_col] = self.sweep_ang
        else:
            return False
        self.tick_idx += 1
        if self.mode == "sweep":
            self.sweep_ang += 1
            if self.sweep_ang >= p.ANGLE_LEVELS:
                self.sweep_ang = 0
                self.sweep_row += 1
                if self.sweep_row >= p.GRID_ROWS:
                    self.sweep_row = 0
                    self.sweep_col += 1
                    if self.sweep_col >= p.GRID_COLS:
                        self.sweep_col = 0
        self.sync_all()
        return True
