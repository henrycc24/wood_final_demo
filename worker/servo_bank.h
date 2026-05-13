// servo_bank.h — drives 16 servos on GPIO 0..15 from angle indices 0..ANGLE_LEVELS-1.
#pragma once
#include <Arduino.h>
#include "config.h"

namespace servos {

void begin();                                          // attach all pins, all to 90°
bool setIndex(uint8_t servoIndex, uint8_t angleIdx);   // 0..15, returns true if accepted
bool setCellInWorker(uint8_t colInWorker, uint8_t row, uint8_t angleIdx);
void setColumn(uint8_t colInWorker, const uint8_t angles[ROWS]);
void setAll(const uint8_t bytes[NUM_SERVOS]);          // bytes[0..7]=col0 rows0..7, [8..15]=col1
uint8_t currentAngleIdx(uint8_t servoIndex);
int currentAngleDeg(uint8_t servoIndex);
int pinFor(uint8_t servoIndex);
}
