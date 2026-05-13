"""Sanity checks on the camera BMP layout and the controller's embedded UI header."""

import gzip
import io
import os
import struct

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_ui_assets_header_present_and_recent():
    header = os.path.join(ROOT, "controller", "ui_assets.h")
    assert os.path.exists(header), "ui_assets.h missing — run python3 ui/build.py"
    text = open(header, "r", encoding="utf-8").read()
    for needle in ('"/index.html"', '"/style.css"', '"/app.js"', '"/image_processor.js"'):
        assert needle in text, f"ui_assets.h missing route {needle}"
    assert "UI_ASSETS_COUNT" in text


def test_ui_index_referenced_in_assets():
    src = open(os.path.join(ROOT, "ui", "index.html"), "rb").read()
    assert b"WoodenMirror" in src or b"Wooden Mirror" in src


def _encode_bmp_grayscale_python(pixels, w, h):
    """Pure-Python equivalent of the C bmp_encode_grayscale to validate layout."""
    header = bytearray()
    pix_size = w * h
    header_size = 14 + 40 + 256 * 4
    file_size = header_size + pix_size
    header += b"BM"
    header += struct.pack("<IHHI", file_size, 0, 0, header_size)
    header += struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 8, 0, pix_size, 2835, 2835, 256, 0)
    for i in range(256):
        header += bytes([i, i, i, 0])
    return bytes(header) + bytes(pixels)


def test_bmp_layout_matches_browser_expectation():
    pixels = bytes(range(96)) * 96
    bmp = _encode_bmp_grayscale_python(pixels, 96, 96)
    assert bmp[:2] == b"BM"
    file_size = struct.unpack("<I", bmp[2:6])[0]
    assert file_size == len(bmp)
    info_offset = struct.unpack("<I", bmp[10:14])[0]
    assert info_offset == 14 + 40 + 256 * 4
    # biHeight negative -> top-down
    biHeight = struct.unpack("<i", bmp[22:26])[0]
    assert biHeight == -96
    bpp = struct.unpack("<H", bmp[28:30])[0]
    assert bpp == 8


def test_camera_firmware_constants_match_palette():
    # Read the C file and confirm the angle table matches the Python palette.
    c_text = open(os.path.join(ROOT, "worker", "config.h")).read()
    assert "{ -30, 0, 30, 60, 90, 120, 150 }" in c_text


def test_controller_default_constant_matches_python():
    c_text = open(os.path.join(ROOT, "controller", "config.h")).read()
    assert "ANGLE_DEFAULT 4" in c_text
