"""Unit tests for the worker servo bank's hardware-PWM math (SG90 datasheet).

Mirrors formulas in worker/servo_bank.cpp and worker/config.h.
"""

import json
import os
import re

import pytest

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), "evidence")
SERVO_BANK_CPP = os.path.join(os.path.dirname(__file__), "..", "worker", "servo_bank.cpp")

ANGLE_DEG = [30, 60, 90, 120, 150]
ANGLE_LEVELS = len(ANGLE_DEG)
ANGLE_DEFAULT = 2
NUM_SERVOS = 16

SERVO_PULSE_MIN_US = 1000
SERVO_PULSE_MAX_US = 2000


def pulse_us_for_angle(angle_idx: int) -> int:
    """Python mirror of pulseUsForAngle() in worker/servo_bank.cpp."""
    if angle_idx < 0 or angle_idx >= ANGLE_LEVELS:
        angle_idx = ANGLE_DEFAULT
    deg = ANGLE_DEG[angle_idx]
    deg = max(0, min(180, deg))
    return SERVO_PULSE_MIN_US + (deg * (SERVO_PULSE_MAX_US - SERVO_PULSE_MIN_US) + 90) // 180


def pwm_gpio_to_slice_num(gpio: int) -> int:
    return (gpio >> 1) & 7


def pwm_gpio_to_channel(gpio: int) -> int:
    return gpio & 1


def write_evidence(name, payload):
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    with open(os.path.join(EVIDENCE_DIR, name), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)


def test_sg90_palette_pulse_widths():
    assert pulse_us_for_angle(0) == 1167   # 30°
    assert pulse_us_for_angle(1) == 1333   # 60°
    assert pulse_us_for_angle(2) == 1500   # 90° (datasheet neutral)
    assert pulse_us_for_angle(3) == 1667   # 120°
    assert pulse_us_for_angle(4) == 1833   # 150°


def test_palette_pulse_widths_in_range_and_monotonic():
    pulses = [pulse_us_for_angle(i) for i in range(ANGLE_LEVELS)]
    for pu in pulses:
        assert SERVO_PULSE_MIN_US <= pu <= SERVO_PULSE_MAX_US
    for a, b in zip(pulses, pulses[1:]):
        assert b > a
    deltas = [b - a for a, b in zip(pulses, pulses[1:])]
    assert max(deltas) - min(deltas) <= 1, f"steps not uniform: {deltas}"


def test_invalid_angle_index_falls_back_to_default():
    default_us = pulse_us_for_angle(ANGLE_DEFAULT)
    assert pulse_us_for_angle(99) == default_us
    assert pulse_us_for_angle(-1) == default_us


def test_all_16_gpios_map_to_unique_pwm_channels():
    pairs = [(pwm_gpio_to_slice_num(g), pwm_gpio_to_channel(g)) for g in range(NUM_SERVOS)]
    assert len(set(pairs)) == NUM_SERVOS
    slices_used = sorted({s for (s, _) in pairs})
    assert slices_used == list(range(8))
    for s in range(8):
        chans = sorted(c for (sl, c) in pairs if sl == s)
        assert chans == [0, 1]


def test_gpio_to_slice_matches_pico_sdk_table():
    expected = [
        (0, "A"),
        (0, "B"),
        (1, "A"),
        (1, "B"),
        (2, "A"),
        (2, "B"),
        (3, "A"),
        (3, "B"),
        (4, "A"),
        (4, "B"),
        (5, "A"),
        (5, "B"),
        (6, "A"),
        (6, "B"),
        (7, "A"),
        (7, "B"),
    ]
    for gpio, (slice_, chan_letter) in enumerate(expected):
        assert pwm_gpio_to_slice_num(gpio) == slice_
        assert pwm_gpio_to_channel(gpio) == (0 if chan_letter == "A" else 1)


def test_cpp_source_uses_hardware_pwm_not_servo_library():
    with open(SERVO_BANK_CPP, encoding="utf-8") as f:
        src = f.read()
    assert not re.search(r"^\s*#include\s*<Servo\.h>", src, re.MULTILINE)
    for needle in (
        "hardware/pwm.h",
        "pwm_set_clkdiv",
        "pwm_set_wrap",
        "pwm_set_chan_level",
        "pwm_set_enabled",
        "pwm_gpio_to_slice_num",
        "pwm_gpio_to_channel",
        "GPIO_FUNC_PWM",
        "SERVO_PULSE_MIN_US",
    ):
        assert needle in src, f"servo_bank.cpp missing expected symbol: {needle}"


def test_cpp_pulse_formula_matches_datasheet_window():
    with open(SERVO_BANK_CPP, encoding="utf-8") as f:
        src = f.read()
    block = src.split("pulseUsForAngle", 1)[1] if "pulseUsForAngle" in src else ""
    assert "SERVO_PULSE_MIN_US" in src
    assert "SERVO_PULSE_MAX_US" in src and "deg *" in block and "/ 180" in block


def test_cpp_pwm_period_is_50hz():
    with open(SERVO_BANK_CPP, encoding="utf-8") as f:
        src = f.read()
    assert re.search(r"pwm_set_clkdiv\s*\(\s*slice\s*,\s*125\.0f\s*\)", src)
    assert re.search(r"pwm_set_wrap\s*\(\s*slice\s*,\s*19999\s*\)", src)


def test_write_evidence_table():
    table = []
    for g in range(NUM_SERVOS):
        table.append(
            {
                "gpio": g,
                "slice": pwm_gpio_to_slice_num(g),
                "channel": "A" if pwm_gpio_to_channel(g) == 0 else "B",
            }
        )
    palette = [{"angle_idx": i, "deg": ANGLE_DEG[i], "pulse_us": pulse_us_for_angle(i)} for i in range(ANGLE_LEVELS)]
    payload = {
        "summary": (
            "SG90 hardware-PWM worker: datasheet 1000–2000 µs over 0–180°, palette 30–150°."
        ),
        "gpio_to_pwm": table,
        "angle_palette_us": palette,
    }
    write_evidence("servo_bank_pwm_mapping.json", payload)
