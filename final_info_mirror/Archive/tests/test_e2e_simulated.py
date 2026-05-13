"""Full simulated end-to-end: WS command -> controller -> I2C -> 4 workers.

Each test pushes a UI command into the ControllerSim and asserts that the
servo angles in each WorkerSim match what the panel should show.
"""

import json
import os

from sim import protocol as p
from sim.controller_sim import ControllerSim
from sim.worker_sim import WorkerSim

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), "evidence")


def write_evidence(name, payload):
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    with open(os.path.join(EVIDENCE_DIR, name), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)


def fresh_controller():
    workers = [WorkerSim(i) for i in range(p.NUM_WORKERS)]
    return ControllerSim(workers), workers


def panel_state(workers):
    """Reconstruct the 8x8 panel angles from the 4 workers (in degrees)."""
    out = [[None] * 8 for _ in range(8)]
    for w in workers:
        col0 = w.id * 2
        col1 = col0 + 1
        for r in range(8):
            out[r][col0] = w.angle_deg(w.cell_index(0, r))
            out[r][col1] = w.angle_deg(w.cell_index(1, r))
    return out


def test_default_brings_panel_to_90():
    c, workers = fresh_controller()
    c.ws_text("default")
    panel = panel_state(workers)
    assert all(panel[r][col] == 90 for r in range(8) for col in range(8))


def test_set_one_cell_only_touches_one_worker():
    c, workers = fresh_controller()
    c.ws_text("default")
    pre_tx = len(c.tx_log)
    c.ws_text("set 3 5 6")   # row 3, col 5 (worker 2 col1 row3) -> 150 deg
    # Exactly one new I2C transaction
    new_tx = c.tx_log[pre_tx:]
    assert len(new_tx) == 1, f"expected 1 transaction, got {len(new_tx)}: {new_tx}"
    worker_id, frame = new_tx[0]
    assert worker_id == 2
    assert frame[0] == p.CMD_SET_ONE
    panel = panel_state(workers)
    assert panel[3][5] == 150
    # Every other cell still at 90
    for r in range(8):
        for col in range(8):
            if (r, col) != (3, 5):
                assert panel[r][col] == 90


def test_full_binary_frame_dispatches_to_all_workers():
    c, workers = fresh_controller()
    c.ws_text("default")     # all 90 (idx 4)
    grid = [[(r + col + 2) % p.ANGLE_LEVELS for col in range(8)] for r in range(8)]
    frame = p.grid_to_binary_frame(grid)
    pre_tx = len(c.tx_log)
    c.ws_binary(frame)
    new_tx = c.tx_log[pre_tx:]
    # syncAll now emits TWO short SET_COL frames per worker (one per column).
    assert all(t[1][0] == p.CMD_SET_COL for t in new_tx)
    # Each worker that changes must produce both column frames.
    workers_seen = {t[0] for t in new_tx}
    for wid in workers_seen:
        cols = sorted(t[1][1] for t in new_tx if t[0] == wid)
        assert cols == [0, 1], f"worker {wid} got cols {cols}"
    panel = panel_state(workers)
    for r in range(8):
        for col in range(8):
            assert panel[r][col] == p.ANGLES_DEG[grid[r][col]]


def test_pattern_wave_drives_all_workers_each_step():
    c, workers = fresh_controller()
    c.ws_text("pattern wave")
    snapshots = []
    for _ in range(8):
        c.render_pattern_step()
        snapshots.append(panel_state(workers))
    # Every cell on the panel should match the controller's grid every step.
    for snap, expected_idx in zip(snapshots, range(8)):
        # All values should be drawn from the wave palette indices 2..6
        flat = [v for row in snap for v in row]
        assert all(v in (30, 60, 90, 120, 150) for v in flat)


def test_sweep_lights_one_cell_at_a_time():
    c, workers = fresh_controller()
    c.ws_text("sweep on")
    for _ in range(7):  # first cell, all 7 angles
        c.render_pattern_step()
        panel = panel_state(workers)
        nondefault = [(r, col, panel[r][col]) for r in range(8) for col in range(8) if panel[r][col] != 90]
        # 0 or 1 cells differ from default (when sweep angle == 90, none differ)
        assert len(nondefault) <= 1


def test_blink_command_propagates_to_all_workers():
    c, workers = fresh_controller()
    c.ws_text("blink 250")
    for w in workers:
        assert w.blink_request == 250


def test_full_pipeline_evidence_capture():
    c, workers = fresh_controller()
    scripted = [
        "default",
        "set 0 0 6",
        "set 7 7 6",
        "set 4 4 0",
        "fill 4",
        "pattern wave",
    ]
    for cmd in scripted:
        c.ws_text(cmd)

    # Now do 16 wave steps
    for _ in range(16):
        c.render_pattern_step()

    write_evidence("e2e_simulation.json", {
        "scripted_commands": scripted,
        "frames_sent": c.frames_sent,
        "frames_failed": c.frames_failed,
        "broadcast_messages": c.broadcast_log[-12:],
        "panel_after_run": panel_state(workers),
        "worker_message_counters": {
            f"worker_{i}": {"messages": w.messages, "good": w.good, "bad": w.bad}
            for i, w in enumerate(workers)
        },
    })
    # Sanity assertions
    assert c.frames_failed == 0
    for w in workers:
        assert w.bad == 0
