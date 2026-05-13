"""Verification of the SG90 PWM mapping.

The SG90 servo expects a 50Hz PWM signal (20ms period).
0 degrees is ~500us
90 degrees is ~1500us
180 degrees is ~2500us

Our firmware maps a 7-step palette (-30 deg to 150 deg) to the physical
servo range (0 deg to 180 deg).

This test validates that the resulting microseconds match the SG90 spec
and dumps an evidence table.
"""

import json
import os

EVIDENCE_DIR = os.path.join(os.path.dirname(__file__), "evidence")

# The exact formula used in firmware (worker/servo_bank.cpp):
# pulseUsForAngle(int deg):
#   return 500 + (deg * 2000 + 90) / 180;
def c_formula(deg):
    return 500 + (deg * 2000 + 90) // 180

def test_sg90_endpoints():
    assert c_formula(0) == 500
    assert c_formula(90) == 1500
    assert c_formula(180) == 2500

def test_generate_evidence():
    # Palette indices 0..6
    # Software degrees: -30, 0, 30, 60, 90, 120, 150
    # Mapped to hardware degrees: 0, 30, 60, 90, 120, 150, 180
    
    table = []
    soft_angles = [-30, 0, 30, 60, 90, 120, 150]
    
    for idx, soft_deg in enumerate(soft_angles):
        hw_deg = soft_deg + 30
        pulse_us = c_formula(hw_deg)
        duty_cycle_pct = round((pulse_us / 20000.0) * 100, 2)
        
        table.append({
            "palette_idx": idx,
            "software_deg": soft_deg,
            "hardware_deg": hw_deg,
            "pulse_us": pulse_us,
            "duty_cycle_percent": duty_cycle_pct
        })
        
        # Invariants:
        assert 500 <= pulse_us <= 2500
        assert 2.5 <= duty_cycle_pct <= 12.5

    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    with open(os.path.join(EVIDENCE_DIR, "sg90_pwm_verification.json"), "w", encoding="utf-8") as f:
        json.dump({
            "servo_type": "SG90",
            "pwm_frequency_hz": 50,
            "pwm_period_us": 20000,
            "mapping": table
        }, f, indent=2)
