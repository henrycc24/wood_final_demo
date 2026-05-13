"""Pattern generators produce expected grids and the sweep visits every cell.

The Python ControllerSim::render_pattern_step() mirrors the C patterns.cpp
logic, so these tests pin the expected behavior of the firmware.
"""

import json
import os

from sim import protocol as p
from sim.controller_sim import ControllerSim

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), "evidence")


def write_evidence(name, payload):
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    with open(os.path.join(EVIDENCE_DIR, name), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)


def test_gradwave_uses_only_palette_indices():
    c = ControllerSim()
    c.ws_text("pattern gradwave")
    for _ in range(24):
        c.render_pattern_step()
        for r in range(8):
            for col in range(8):
                assert 0 <= c.grid[r][col] < p.ANGLE_LEVELS


def test_wave_uses_only_palette_indices():
    c = ControllerSim()
    c.ws_text("pattern wave")
    samples = []
    for _ in range(20):
        c.render_pattern_step()
        snap = [row[:] for row in c.grid]
        samples.append(snap)
        for r in range(8):
            for col in range(8):
                assert 0 <= snap[r][col] < p.ANGLE_LEVELS
    write_evidence("pattern_wave.json", {"first_5_steps": samples[:5]})


def test_gradient_diagonal():
    c = ControllerSim()
    c.ws_text("pattern gradient")
    c.render_pattern_step()
    # Cells on the same anti-diagonal (r + c constant) should match.
    for r in range(8):
        for col in range(8):
            assert c.grid[r][col] == c.grid[0][r + col] if (r + col) < 8 else True


def test_checker_alternates():
    c = ControllerSim()
    c.ws_text("pattern checker")
    c.render_pattern_step()
    # All non-equal neighbours
    for r in range(8):
        for col in range(7):
            assert c.grid[r][col] != c.grid[r][col + 1]


def test_march_pattern():
    c = ControllerSim()
    c.ws_text("pattern march")
    
    # Tick 0: front col is 0
    c.render_pattern_step()
    assert c.grid[0][0] == 2
    assert c.grid[0][1] == 3
    assert c.grid[0][2] == 4
    assert c.grid[0][3] == 6
    assert c.grid[0][7] == 6
    
    # Tick 1: front col is 1
    c.render_pattern_step()
    assert c.grid[0][0] == 6
    assert c.grid[0][1] == 2
    assert c.grid[0][2] == 3
    assert c.grid[0][3] == 4
    
    # Write evidence
    write_evidence("pattern_march.json", {"tick_1": c.grid})


def test_march_row_pattern():
    c = ControllerSim()
    c.ws_text("pattern march-row")
    c.render_pattern_step()
    assert c.grid[0][0] == 2
    assert c.grid[1][0] == 3
    assert c.grid[2][0] == 4
    assert c.grid[3][0] == 6


def test_march_diag_pattern():
    c = ControllerSim()
    c.ws_text("pattern march-diag")
    c.render_pattern_step()
    assert c.grid[0][0] == 2
    assert c.grid[0][1] == 3
    assert c.grid[1][0] == 3
    assert c.grid[0][2] == 4


def test_sweep_visits_every_cell_and_every_angle():
    c = ControllerSim()
    c.ws_text("sweep on")
    seen = set()
    # 64 cells * 7 angles = 448 steps to cover everything once.
    for _ in range(64 * 7):
        c.render_pattern_step()
        # Find the single non-default cell
        non_default = [(r, col, c.grid[r][col])
                       for r in range(8) for col in range(8)
                       if c.grid[r][col] != p.ANGLE_DEFAULT]
        if not non_default:
            # Sweep step that happens to write the default angle (idx 4) at the
            # current cell -> grid is all default. Use the controller's
            # exposed sweep state instead of inferring from the grid.
            seen.add((c.sweep_col, c.sweep_row, 4))   # capture in canonical form
        else:
            assert len(non_default) == 1, f"more than one non-default cell: {non_default}"
            r, col, idx = non_default[0]
            seen.add((col, r, idx))
    expected = {(col, r, ang) for col in range(8) for r in range(8) for ang in range(p.ANGLE_LEVELS)}
    missing = expected - seen
    assert not missing, f"sweep missed {len(missing)} (col,row,angle) combos: example {next(iter(missing))}"
    write_evidence("sweep_coverage.json", {
        "total_unique_steps": len(seen),
        "expected": 64 * p.ANGLE_LEVELS,
    })
