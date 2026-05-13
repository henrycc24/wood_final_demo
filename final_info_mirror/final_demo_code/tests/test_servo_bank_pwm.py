"""Unit tests for the worker servo bank's hardware-PWM math.

These mirror the formulas in `worker/servo_bank.cpp` so we can catch a
regression in the angle->microseconds mapping or the GPIO->(slice,channel)
allocation without needing real Pico hardware on the bench.

The point of the rewrite was to fix a silent failure: the old Servo.h-based
implementation only drove GPIO 0..7 (it ran out of PIO state machines after
8 attaches). The new implementation uses the RP2040's hardware PWM
peripheral, which has 8 slices x 2 channels = 16 outputs that map cleanly
to GPIO 0..15.
"""

import json
import os
import re

import pytest

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), "evidence")
SERVO_BANK_CPP = os.path.join(
    os.path.dirname(__file__), "..", "worker", "servo_bank.cpp"
)

ANGLE_DEG = [-30, 0, 30, 60, 90, 120, 150]
ANGLE_LEVELS = len(ANGLE_DEG)
ANGLE_DEFAULT = 4
NUM_SERVOS = 16


def pulse_us_for_angle(angle_idx: int) -> int:
    """Python mirror of `pulseUsForAngle()` in worker/servo_bank.cpp."""
    if angle_idx < 0 or angle_idx >= ANGLE_LEVELS:
        angle_idx = ANGLE_DEFAULT
    deg = ANGLE_DEG[angle_idx] + 30
    if deg < 0:
        deg = 0
    if deg > 180:
        deg = 180
    return 500 + (deg * 2000 + 90) // 180


def pwm_gpio_to_slice_num(gpio: int) -> int:
    """Python mirror of pico-sdk's `pwm_gpio_to_slice_num()`."""
    return (gpio >> 1) & 7


def pwm_gpio_to_channel(gpio: int) -> int:
    """0 == PWM_CHAN_A, 1 == PWM_CHAN_B."""
    return gpio & 1


def write_evidence(name, payload):
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    with open(os.path.join(EVIDENCE_DIR, name), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)


# --------------------------------------------------------------------------- #
# Angle -> microseconds mapping                                               #
# --------------------------------------------------------------------------- #


def test_endpoints_match_old_servo_attach_range():
    # Old code: Servo::attach(pin, 500, 2500) and Servo::write(deg) where
    # `deg = ANGLE_DEG[idx] + 30` shifts our -30..150 palette onto the
    # SG90's 0..180 hardware range. So palette idx 0 (-30 deg) hits the
    # 500 us endpoint, palette idx 3 (60 deg) lands on the centre 1500 us,
    # and palette idx 6 (150 deg) hits 2500 us.
    assert pulse_us_for_angle(0) == 500    # palette -30 -> hw   0 -> 500 us
    assert pulse_us_for_angle(3) == 1500   # palette  60 -> hw  90 -> 1500 us
    assert pulse_us_for_angle(6) == 2500   # palette 150 -> hw 180 -> 2500 us
    # ANGLE_DEFAULT (idx 4 = palette 90 deg) lands on hw 120 deg = 1833 us,
    # i.e. exactly what the old Servo::write(120) was generating, so the
    # mechanical home position is unchanged.
    assert pulse_us_for_angle(ANGLE_DEFAULT) == 1833


def test_palette_pulse_widths_in_range_and_monotonic():
    pulses = [pulse_us_for_angle(i) for i in range(ANGLE_LEVELS)]
    for p in pulses:
        assert 500 <= p <= 2500, f"{p} us out of safe SG90 range"
    for a, b in zip(pulses, pulses[1:]):
        assert b > a, f"non-monotonic pulse widths: {pulses}"
    # 30 deg of mechanical motion should be the same chunk of pulse width
    # for every step (this is what makes the panel look uniform).
    deltas = [b - a for a, b in zip(pulses, pulses[1:])]
    assert max(deltas) - min(deltas) <= 1, f"steps not uniform: {deltas}"


def test_invalid_angle_index_falls_back_to_default():
    # Out-of-range index -> ANGLE_DEFAULT (palette 90 deg, hw 120 deg, 1833 us).
    default_us = pulse_us_for_angle(ANGLE_DEFAULT)
    assert pulse_us_for_angle(99) == default_us
    assert pulse_us_for_angle(-1) == default_us


# --------------------------------------------------------------------------- #
# GPIO -> (slice, channel) allocation                                         #
# --------------------------------------------------------------------------- #


def test_all_16_gpios_map_to_unique_pwm_channels():
    pairs = [
        (pwm_gpio_to_slice_num(g), pwm_gpio_to_channel(g))
        for g in range(NUM_SERVOS)
    ]
    assert len(set(pairs)) == NUM_SERVOS, (
        f"GPIO 0..15 collide on PWM channels: {pairs}"
    )
    slices_used = sorted({s for (s, _) in pairs})
    assert slices_used == list(range(8)), (
        f"expected slices 0..7, got {slices_used}"
    )
    # Each slice must own exactly one A and one B channel.
    for s in range(8):
        chans = sorted(c for (sl, c) in pairs if sl == s)
        assert chans == [0, 1], f"slice {s} channel layout wrong: {chans}"


def test_gpio_to_slice_matches_pico_sdk_table():
    # Ground-truth table from the RP2040 datasheet (table 525, "GPIO PWM
    # function selection") for GPIO 0..15.
    expected = [
        (0, "A"), (0, "B"),     # GPIO 0,1
        (1, "A"), (1, "B"),     # GPIO 2,3
        (2, "A"), (2, "B"),     # GPIO 4,5
        (3, "A"), (3, "B"),     # GPIO 6,7
        (4, "A"), (4, "B"),     # GPIO 8,9
        (5, "A"), (5, "B"),     # GPIO 10,11
        (6, "A"), (6, "B"),     # GPIO 12,13
        (7, "A"), (7, "B"),     # GPIO 14,15
    ]
    for gpio, (slice_, chan_letter) in enumerate(expected):
        assert pwm_gpio_to_slice_num(gpio) == slice_
        assert pwm_gpio_to_channel(gpio) == (0 if chan_letter == "A" else 1)


# --------------------------------------------------------------------------- #
# Cross-check the Python mirror against the actual C++ source                  #
# --------------------------------------------------------------------------- #


def test_cpp_source_uses_hardware_pwm_not_servo_library():
    # If anyone reverts servo_bank.cpp back to <Servo.h> these greps go red
    # and the test catches the regression that the rewrite was meant to
    # prevent.
    with open(SERVO_BANK_CPP, encoding="utf-8") as f:
        src = f.read()
    # Must not actually #include the PIO Servo library (the file may still
    # mention it in comments to explain why we moved away from it).
    assert not re.search(r"^\s*#include\s*<Servo\.h>", src, re.MULTILINE), (
        "servo_bank.cpp must not include <Servo.h> "
        "(PIO Servo lib only supports 8 servos / RP2040)"
    )
    for needle in (
        "hardware/pwm.h",
        "pwm_set_clkdiv",
        "pwm_set_wrap",
        "pwm_set_chan_level",
        "pwm_set_enabled",
        "pwm_gpio_to_slice_num",
        "pwm_gpio_to_channel",
        "GPIO_FUNC_PWM",
    ):
        assert needle in src, f"servo_bank.cpp missing expected symbol: {needle}"


def test_cpp_pulse_formula_matches_python_mirror():
    # Extract the C expression `500 + (deg * 2000 + 90) / 180` and confirm
    # it matches our Python mirror so we know the unit-test endpoints
    # really do verify the firmware's behavior.
    with open(SERVO_BANK_CPP, encoding="utf-8") as f:
        src = f.read()
    m = re.search(
        r"return\s*\(uint16_t\)\(\s*500\s*\+\s*\(deg\s*\*\s*2000\s*\+\s*90\)\s*/\s*180\s*\)",
        src,
    )
    assert m, "pulse-width formula in servo_bank.cpp changed; update this test"


def test_cpp_pwm_period_is_50hz():
    # 1 us/tick (clkdiv 125 from 125 MHz) * wrap 19999 + 1 = 20000 us = 50 Hz.
    with open(SERVO_BANK_CPP, encoding="utf-8") as f:
        src = f.read()
    assert re.search(r"pwm_set_clkdiv\s*\(\s*slice\s*,\s*125\.0f\s*\)", src), (
        "expected pwm_set_clkdiv(slice, 125.0f) for 1 us/tick"
    )
    assert re.search(r"pwm_set_wrap\s*\(\s*slice\s*,\s*19999\s*\)", src), (
        "expected pwm_set_wrap(slice, 19999) for 20 ms / 50 Hz period"
    )


# --------------------------------------------------------------------------- #
# Evidence dump                                                               #
# --------------------------------------------------------------------------- #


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
    palette = [
        {"angle_idx": i, "deg": ANGLE_DEG[i], "pulse_us": pulse_us_for_angle(i)}
        for i in range(ANGLE_LEVELS)
    ]
    payload = {
        "summary": (
            "Hardware-PWM mapping for the wooden-mirror worker. 16 servos "
            "land on 8 PWM slices (each owning A and B channels), proving "
            "GPIO 8..15 are now driven (which the old PIO Servo lib could "
            "not do — only 8 PIO state machines exist)."
        ),
        "gpio_to_pwm": table,
        "angle_palette_us": palette,
    }
    write_evidence("servo_bank_pwm_mapping.json", payload)
