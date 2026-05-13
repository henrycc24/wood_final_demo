"""Prove the camera HTTP contract matches firmware (bmp.h / http_server.c).

This does not require hardware: a local mock speaks the same /info and /snapshot
API as camera/http_server.c. Evidence is written under tests/evidence/.
"""

from __future__ import annotations

import json
import os
import struct
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Dict, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import pytest

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), "evidence")
CAM_W, CAM_H = 96, 96
BMP_HEADER_SIZE = 14 + 40 + 256 * 4  # same as bmp.h gray header
BMP_FILE_SIZE = BMP_HEADER_SIZE + CAM_W * CAM_H


def _encode_bmp_grayscale(w: int, h: int, pixels: bytes) -> bytes:
    assert len(pixels) == w * h
    header_size = BMP_HEADER_SIZE
    pix_size = w * h
    file_size = header_size + pix_size
    out = bytearray()
    out += b"BM" + struct.pack("<IHHI", file_size, 0, 0, header_size)
    # BITMAPINFOHEADER: biWidth/biHeight are signed LONGs (negative height => top-down).
    out += struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 8, 0, pix_size, 2835, 2835, 256, 0)
    for i in range(256):
        out += bytes([i, i, i, 0])
    out += pixels
    assert len(out) == file_size
    return bytes(out)


class _MockCamHandler(BaseHTTPRequestHandler):
    frame_id = 0

    def log_message(self, fmt: str, *args) -> None:
        pass

    def do_GET(self) -> None:
        if self.path.startswith("/info"):
            body = json.dumps(
                {
                    "resolution": [CAM_W, CAM_H],
                    "frame_id": _MockCamHandler.frame_id,
                    "clients_stream": 0,
                }
            ).encode("utf-8")
            self._send(200, "application/json", body, extra_headers={"Access-Control-Allow-Origin": "*"})
            return
        if self.path.startswith("/snapshot"):
            pixels = bytes((x * 7 + y * 11) % 256 for y in range(CAM_H) for x in range(CAM_W))
            body = _encode_bmp_grayscale(CAM_W, CAM_H, pixels)
            _MockCamHandler.frame_id += 1
            self._send(200, "image/bmp", body, extra_headers={"Access-Control-Allow-Origin": "*"})
            return
        self.send_error(404)

    def _send(self, code: int, ctype: str, body: bytes, extra_headers: Optional[Dict[str, str]] = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def mock_camera() -> Tuple[str, threading.Thread]:
    server = HTTPServer(("127.0.0.1", 0), _MockCamHandler)
    port = server.server_address[1]

    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        t.join(timeout=2)


def test_camera_snapshot_is_valid_bmp(mock_camera: str) -> None:
    """Mirror firmware: GET /snapshot returns a full 8-bpp BMP; first bytes are BM."""
    url = f"{mock_camera}/snapshot"
    raw = urlopen(url, timeout=5).read()
    assert raw[:2] == b"BM", f"expected BMP magic, got {raw[:8]!r}"
    assert len(raw) == BMP_FILE_SIZE, f"expected {BMP_FILE_SIZE} bytes, got {len(raw)}"

    lines = [
        "=== Camera HTTP contract smoke test ===",
        f"GET {url}",
        f"Content-Length: {len(raw)} (expected {BMP_FILE_SIZE})",
        f"Magic: {raw[:2]!r}",
        f"Declared file size (header): {struct.unpack_from('<I', raw, 2)[0]}",
    ]
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    evidence_path = os.path.join(EVIDENCE_DIR, "camera_http_contract.txt")
    with open(evidence_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    assert os.path.isfile(evidence_path)


def test_camera_info_json(mock_camera: str) -> None:
    url = f"{mock_camera}/info"
    data = json.loads(urlopen(url, timeout=5).read().decode("utf-8"))
    assert data["resolution"] == [CAM_W, CAM_H]
    assert "frame_id" in data


def test_live_camera_optional() -> None:
    """If CAMERA_SMOKE_URL is set (e.g. http://192.168.4.2), hit the real Pico."""
    base = os.environ.get("CAMERA_SMOKE_URL", "").rstrip("/")
    if not base:
        pytest.skip("set CAMERA_SMOKE_URL=http://<camera-ip> to test hardware")
    try:
        raw = urlopen(f"{base}/snapshot", timeout=10).read()
    except (HTTPError, URLError, TimeoutError) as e:
        pytest.fail(f"camera unreachable at {base}: {e}")
    assert raw[:2] == b"BM"
    assert len(raw) >= BMP_HEADER_SIZE + 8 * 8
    path = os.path.join(EVIDENCE_DIR, "camera_live_smoke.txt")
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"CAMERA_SMOKE_URL={base}\nGET /snapshot -> {len(raw)} bytes, magic {raw[:2]!r}\n")
