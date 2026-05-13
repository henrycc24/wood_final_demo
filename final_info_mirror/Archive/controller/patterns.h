// patterns.h — local pattern generators (run on controller, no per-frame WS).
#pragma once
#include <Arduino.h>
#include "config.h"

namespace patterns {

enum Mode : uint8_t {
  MODE_NONE = 0,
  MODE_WAVE,
  MODE_GRADIENT,
  MODE_GRADIENT_WAVE,  // horizontal shade ramp, scrolls left→right (default boot demo)
  MODE_RIPPLE,
  MODE_CHECKER,
  MODE_MARCH,      // bright column marches left→right
  MODE_MARCH_ROW,  // bright row marches top→bottom
  MODE_MARCH_DIAG, // bright anti-diagonal band (r+c) marches
  MODE_SWEEP,      // single-servo full-range sweep
};

void begin();
void setMode(Mode m);
void setSpeed(uint16_t msPerStep);
Mode mode();
uint16_t speed();
const char* modeName();

// Sweep state (only meaningful when mode == MODE_SWEEP)
uint8_t sweepCol();
uint8_t sweepRow();
uint8_t sweepAngleIdx();

// Call frequently (every loop). Returns true when it actually advanced a step
// (i.e. the grid changed and i2cm::syncAll() should be called by the caller).
bool tick();

}
