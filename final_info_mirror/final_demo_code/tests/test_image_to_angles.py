"""Camera frame -> 8x8 angle-index grid mapping tests."""

import json
import os

from sim import protocol as p

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), "evidence")


def write_evidence(name, payload):
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    with open(os.path.join(EVIDENCE_DIR, name), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)


def gray_image_to_grid(img8x8):
    """Mirror the JS ImageProcessor.process() for unit testing."""
    return [[p.gray_to_angle_idx(img8x8[r][c]) for c in range(8)] for r in range(8)]


def test_all_white_image_yields_white_grid():
    img = [[255] * 8 for _ in range(8)]
    g = gray_image_to_grid(img)
    for row in g:
        for v in row:
            assert v == p.ANGLE_WHITE


def test_all_black_image_yields_black_grid():
    img = [[0] * 8 for _ in range(8)]
    g = gray_image_to_grid(img)
    for row in g:
        for v in row:
            assert v == p.ANGLE_BLACK


def test_horizontal_gradient():
    img = [[c * 36 for c in range(8)] for _ in range(8)]   # 0,36,72,...,252
    g = gray_image_to_grid(img)
    for row in g:
        # Should be non-increasing in col index? Actually higher col = brighter = lower idx,
        # so monotonic non-increasing.
        assert all(row[i] >= row[i + 1] for i in range(7))
    write_evidence("horizontal_gradient.json", {"input": img, "grid": g})


def test_only_5_levels_used():
    seen = set()
    for g in range(256):
        seen.add(p.gray_to_angle_idx(g))
    # Camera mapping must stick to indices 2..6 (covers 30..150 deg)
    assert seen == {2, 3, 4, 5, 6}, f"expected {{2,3,4,5,6}}, got {sorted(seen)}"
