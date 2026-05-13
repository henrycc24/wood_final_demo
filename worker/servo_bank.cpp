// servo_bank.cpp — drives 16 servos on GPIO 0..15 via the RP2040 hardware
// PWM peripheral.
//
// Why not the Arduino <Servo.h> library?  arduino-pico's Servo is PIO-based
// and consumes one PIO state machine per attach().  The RP2040 has only
// 2 PIOs × 4 SMs = 8 state machines, so the 9th-16th attach() calls return
// -1 and silently leave GPIO 8..15 un-driven.  The PWM peripheral, by
// contrast, has 8 slices × 2 channels = 16 outputs, and the GPIO→slice/
// channel mapping conveniently puts GPIO 0..15 onto slices 0..7 A/B.
//
// We run every slice at 1 MHz (clkdiv 125 from a 125 MHz sys_clk) with a
// wrap of 20000 ticks → 20 ms period → 50 Hz, the classic servo refresh
// rate.  Channel level is then the pulse width directly in microseconds.
// SG90 datasheet: 1000 µs = 0°, 2000 µs = 180°; we map palette degrees
// 30..150° linearly into that window.

#include "servo_bank.h"
#include <Arduino.h>
#include "hardware/pwm.h"
#include "hardware/gpio.h"
#include "hardware/clocks.h"

namespace servos {

static uint8_t curIdx[NUM_SERVOS];

static uint16_t pulseUsForAngle(uint8_t angleIdx) {
  if (angleIdx >= ANGLE_LEVELS) angleIdx = ANGLE_DEFAULT;
  int deg = ANGLE_DEG[angleIdx];  // 30..150 (SG90 hardware degrees)
  if (deg < 0) deg = 0;
  if (deg > 180) deg = 180;
  return (uint16_t)(SERVO_PULSE_MIN_US +
                    ((deg * (SERVO_PULSE_MAX_US - SERVO_PULSE_MIN_US)) + 90) / 180);
}

static void printCalibrationBanner() {
  Serial.println("[SERVO] SG90 calibration | period=20000us (50Hz)");
  for (uint8_t i = 0; i < ANGLE_LEVELS; i++) {
    uint16_t us = pulseUsForAngle(i);
    Serial.printf("[SERVO] idx %u = %3d° -> %u us", (unsigned)i, ANGLE_DEG[i], (unsigned)us);
    if (i == ANGLE_DEFAULT) Serial.print("  (default)");
    Serial.println();
  }
}

int pinFor(uint8_t servoIndex) {
  if (servoIndex >= NUM_SERVOS) return -1;
  return servoIndex;   // GPIO == servo index, 0..15
}

void begin() {
  bool sliceInit[8] = {false, false, false, false, false, false, false, false};

  for (uint8_t i = 0; i < NUM_SERVOS; i++) {
    uint8_t pin   = (uint8_t)pinFor(i);
    uint slice    = pwm_gpio_to_slice_num(pin);
    uint chan     = pwm_gpio_to_channel(pin);
    uint16_t pUs  = pulseUsForAngle(ANGLE_DEFAULT);

    gpio_set_function(pin, GPIO_FUNC_PWM);

    if (!sliceInit[slice]) {
      // sys_clk is normally 125 MHz on a Pico; clkdiv 125.0 → 1 MHz → 1 µs/tick.
      pwm_set_clkdiv(slice, 125.0f);
      pwm_set_wrap  (slice, 19999);   // 20000 ticks = 20 ms = 50 Hz
      pwm_set_enabled(slice, true);
      sliceInit[slice] = true;
    }

    pwm_set_chan_level(slice, chan, pUs);
    curIdx[i] = ANGLE_DEFAULT;

    Serial.printf("[SERVOS] init gpio=%02u slice=%u chan=%c pulse_us=%u\n",
                  (unsigned)pin, (unsigned)slice,
                  chan == PWM_CHAN_A ? 'A' : 'B',
                  (unsigned)pUs);
  }
  printCalibrationBanner();
}

bool setIndex(uint8_t servoIndex, uint8_t angleIdx) {
  if (servoIndex >= NUM_SERVOS) return false;
  if (angleIdx >= ANGLE_LEVELS) return false;
  if (curIdx[servoIndex] == angleIdx) return true;  // no-op
  curIdx[servoIndex] = angleIdx;

  uint8_t pin  = (uint8_t)pinFor(servoIndex);
  uint slice   = pwm_gpio_to_slice_num(pin);
  uint chan    = pwm_gpio_to_channel(pin);
  pwm_set_chan_level(slice, chan, pulseUsForAngle(angleIdx));
  return true;
}

bool setCellInWorker(uint8_t colInWorker, uint8_t row, uint8_t angleIdx) {
  if (colInWorker >= COLS_PER_WORKER) return false;
  if (row >= ROWS) return false;
  uint8_t idx = colInWorker * ROWS + row;   // col0 -> 0..7, col1 -> 8..15
  return setIndex(idx, angleIdx);
}

void setColumn(uint8_t colInWorker, const uint8_t angles[ROWS]) {
  if (colInWorker >= COLS_PER_WORKER) return;
  uint8_t base = colInWorker * ROWS;
  for (uint8_t r = 0; r < ROWS; r++) {
    setIndex(base + r, angles[r]);
  }
}

void setAll(const uint8_t bytes[NUM_SERVOS]) {
  for (uint8_t i = 0; i < NUM_SERVOS; i++) {
    setIndex(i, bytes[i]);
  }
}

uint8_t currentAngleIdx(uint8_t servoIndex) {
  if (servoIndex >= NUM_SERVOS) return ANGLE_DEFAULT;
  return curIdx[servoIndex];
}
int currentAngleDeg(uint8_t servoIndex) {
  return ANGLE_DEG[currentAngleIdx(servoIndex)];
}

}  // namespace servos
