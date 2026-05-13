"""Verify controller serves a single self-contained inlined HTML blob."""

import os
import re

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
UI_ASSETS = os.path.join(REPO_ROOT, "controller", "ui_assets.h")


def _ui_html_payload_from_header() -> bytes:
    text = open(UI_ASSETS, encoding="utf-8").read()
    start = text.index("PROGMEM = {") + len("PROGMEM = {")
    end = text.index("};", start)
    chunk = text[start:end]
    nums = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", chunk)]
    return bytes(nums)


def test_ui_assets_single_html_blob():
    assert os.path.isfile(UI_ASSETS)
    txt = open(UI_ASSETS, encoding="utf-8").read()
    assert "static const uint8_t UI_HTML[] PROGMEM" in txt
    assert "static const size_t UI_HTML_len" in txt
    assert "UI_CONTENT_TYPE" in txt
    assert "UI_ASSETS_COUNT" not in txt


def test_decoded_markup_contains_ui_shell():
    html = _ui_html_payload_from_header().decode("utf-8")
    for frag in ("<style>", "</style>", "<script>", "</script>", "Wooden Mirror"):
        assert frag in html
    assert 'data-tab="cells"' in html
    assert 'data-tab="patterns"' in html
    assert 'data-tab="sweep"' in html
    assert 'data-tab="camera"' in html
    assert 'data-tab="status"' in html


def test_five_palette_angles_present_in_built_bundle():
    html = _ui_html_payload_from_header().decode("utf-8")
    assert "[30, 60, 90, 120, 150]" in html
