"""Single source of truth for protocol constants in Python tests.

Mirrors the C firmware constants in:
  controller/config.h
  worker/config.h
"""

ANGLES_DEG = [30, 60, 90, 120, 150]   # palette indices 0..4 (SG90 degrees)
ANGLE_LEVELS = len(ANGLES_DEG)
ANGLE_DEFAULT = 2   # 90 degrees
ANGLE_WHITE   = 0   # 30 degrees
ANGLE_BLACK   = 4   # 150 degrees

GRID_ROWS = 8
GRID_COLS = 8
NUM_WORKERS = 4
COLS_PER_WORKER = 2

CMD_SET_COL = 0x01   # 11-byte frame: cmd, colInWorker, 8 angles, xor cs
CMD_SET_ONE = 0x02
CMD_PING    = 0x03
CMD_BLINK   = 0x04
# Backward-compat alias used by some older test names.
CMD_SET_ALL = CMD_SET_COL

WORKER_ADDRS = [0x10 + i for i in range(NUM_WORKERS)]


def xor_checksum(data: bytes) -> int:
    x = 0
    for b in data:
        x ^= b
    return x & 0xFF


def gray_to_angle_idx(gray: int) -> int:
    """Match the JS/UI mapping (5 palette levels)."""
    g = max(0, min(255, int(gray)))
    t = (255 - g) / 255.0
    idx = round(t * float(ANGLE_LEVELS - 1))
    return max(0, min(ANGLE_LEVELS - 1, idx))


def encode_set_col(col_in_worker: int, angles8: bytes) -> bytes:
    """Build the 11-byte CMD_SET_COL frame the controller writes over I2C."""
    if len(angles8) != 8:
        raise ValueError("angles8 must be 8 bytes")
    body = bytes([CMD_SET_COL, col_in_worker & 0x01]) + angles8
    return body + bytes([xor_checksum(body)])


def encode_set_all(payload16: bytes) -> tuple[bytes, bytes]:
    """Convenience: return the two CMD_SET_COL frames covering both columns."""
    if len(payload16) != 16:
        raise ValueError("payload must be 16 bytes")
    return (encode_set_col(0, payload16[0:8]), encode_set_col(1, payload16[8:16]))


def encode_set_one(col_in_worker: int, row: int, angle_idx: int) -> bytes:
    body = bytes([CMD_SET_ONE, col_in_worker & 1, row & 0x07, angle_idx & 0x07])
    return body + bytes([xor_checksum(body)])


def encode_ping() -> bytes:
    body = bytes([CMD_PING])
    return body + bytes([xor_checksum(body)])


def encode_blink(duration_ms: int) -> bytes:
    body = bytes([CMD_BLINK, (duration_ms >> 8) & 0xFF, duration_ms & 0xFF])
    return body + bytes([xor_checksum(body)])


def grid_to_worker_payload(grid, worker_id: int) -> bytes:
    """Match controller/grid.cpp::buildWorkerPayload."""
    col0 = worker_id * COLS_PER_WORKER
    col1 = col0 + 1
    out = bytearray(16)
    for r in range(GRID_ROWS):
        out[r] = grid[r][col0] & 0x07
        out[GRID_ROWS + r] = grid[r][col1] & 0x07
    return bytes(out)


def grid_to_binary_frame(grid) -> bytes:
    """Build the 65-byte WS binary frame: 0xFE then 64 angle indices row-major."""
    out = bytearray(65)
    out[0] = 0xFE
    for r in range(GRID_ROWS):
        for c in range(GRID_COLS):
            out[1 + r * GRID_COLS + c] = grid[r][c] & 0x07
    return bytes(out)


def cell_to_worker_address(col: int) -> int:
    return WORKER_ADDRS[col // COLS_PER_WORKER]
