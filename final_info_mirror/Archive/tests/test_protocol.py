"""Wire-level protocol checks: angle palette, encoders, checksum, layouts."""

import json
import os

import pytest

from sim import protocol as p

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), "evidence")


def write_evidence(name, payload):
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    with open(os.path.join(EVIDENCE_DIR, name), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)


def test_palette_layout():
    assert p.ANGLES_DEG == [-30, 0, 30, 60, 90, 120, 150]
    assert p.ANGLE_LEVELS == 7
    assert p.ANGLES_DEG[p.ANGLE_DEFAULT] == 90
    assert p.ANGLES_DEG[p.ANGLE_WHITE] == 30
    assert p.ANGLES_DEG[p.ANGLE_BLACK] == 150


def test_xor_checksum_known_values():
    assert p.xor_checksum(b"\x01") == 0x01
    assert p.xor_checksum(b"\x01\x02\x03") == 0x00
    assert p.xor_checksum(b"\xAA\x55") == 0xFF


def test_encode_set_one_round_trip():
    f = p.encode_set_one(col_in_worker=1, row=5, angle_idx=6)
    assert len(f) == 5
    assert f[0] == p.CMD_SET_ONE
    assert f[1] == 1
    assert f[2] == 5
    assert f[3] == 6
    assert f[4] == p.xor_checksum(f[:4])


def test_encode_set_col_length_and_checksum():
    angles = bytes(range(8))
    f = p.encode_set_col(col_in_worker=1, angles8=angles)
    assert len(f) == 11
    assert f[0] == p.CMD_SET_COL
    assert f[1] == 1
    assert f[2:10] == angles
    assert f[10] == p.xor_checksum(f[:10])


def test_encode_set_all_returns_two_column_frames():
    payload = bytes(range(16))
    f0, f1 = p.encode_set_all(payload)
    assert len(f0) == len(f1) == 11
    assert f0[0] == f1[0] == p.CMD_SET_COL
    assert f0[1] == 0 and f1[1] == 1
    assert f0[2:10] == payload[0:8]
    assert f1[2:10] == payload[8:16]
    assert f0[10] == p.xor_checksum(f0[:10])
    assert f1[10] == p.xor_checksum(f1[:10])


def test_encode_ping_and_blink():
    pf = p.encode_ping()
    assert pf == b"\x03\x03"
    assert p.xor_checksum(pf[:-1]) == pf[-1]

    bf = p.encode_blink(750)
    assert len(bf) == 4
    assert bf[0] == p.CMD_BLINK
    assert bf[1] == (750 >> 8) & 0xFF
    assert bf[2] == 750 & 0xFF
    assert bf[3] == p.xor_checksum(bf[:3])


def test_grid_to_worker_payload_layout():
    grid = [[r * 10 + c for c in range(p.GRID_COLS)] for r in range(p.GRID_ROWS)]
    grid = [[(v % p.ANGLE_LEVELS) for v in row] for row in grid]
    payload = p.grid_to_worker_payload(grid, worker_id=2)
    # Worker 2 owns columns 4 and 5
    expected_col0 = bytes([grid[r][4] for r in range(8)])
    expected_col1 = bytes([grid[r][5] for r in range(8)])
    assert payload[:8] == expected_col0
    assert payload[8:] == expected_col1


def test_cell_to_worker_address():
    for c in range(p.GRID_COLS):
        addr = p.cell_to_worker_address(c)
        expected = 0x10 + (c // 2)
        assert addr == expected, f"col {c} should land on 0x{expected:02X}, got 0x{addr:02X}"


def test_grid_to_binary_frame():
    grid = [[(r + c) % p.ANGLE_LEVELS for c in range(p.GRID_COLS)] for r in range(p.GRID_ROWS)]
    f = p.grid_to_binary_frame(grid)
    assert len(f) == 65
    assert f[0] == 0xFE
    for r in range(8):
        for c in range(8):
            assert f[1 + r * 8 + c] == grid[r][c]


def test_grayscale_to_angle_5_levels():
    # White -> 30 deg = idx 2; Black -> 150 deg = idx 6
    assert p.gray_to_angle_idx(255) == 2
    assert p.gray_to_angle_idx(0) == 6
    # Midpoint -> 90 deg = idx 4
    assert p.gray_to_angle_idx(128) == 4
    # Quarter and three-quarter -> idx 3 and 5 respectively
    assert p.gray_to_angle_idx(192) == 3
    assert p.gray_to_angle_idx(64) == 5


def test_full_palette_table():
    table = []
    for g in range(0, 256, 16):
        table.append({"gray": g, "angle_idx": p.gray_to_angle_idx(g),
                      "angle_deg": p.ANGLES_DEG[p.gray_to_angle_idx(g)]})
    write_evidence("grayscale_palette.json", {
        "palette_degrees": p.ANGLES_DEG,
        "table": table,
    })
    # Sanity: the mapping must be monotonic non-increasing in gray brightness:
    # brighter pixel -> lower angle index (more "white").
    last = -1
    for g in reversed(range(0, 256, 16)):
        idx = p.gray_to_angle_idx(g)
        assert idx >= last
        last = idx
