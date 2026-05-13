// grid.h — 8x8 angle-index grid (values 0 .. ANGLE_LEVELS-1).
#pragma once
#include <Arduino.h>
#include "config.h"

namespace grid {
  void begin();                                          // fill with ANGLE_DEFAULT
  uint8_t get(uint8_t row, uint8_t col);
  bool set(uint8_t row, uint8_t col, uint8_t angleIdx);  // returns true if changed
  void fill(uint8_t angleIdx);                           // all 64 cells
  void copyTo(uint8_t out[GRID_ROWS][GRID_COLS]);
  void loadFromFlat(const uint8_t* buf64);               // row-major 64 bytes
  void serialize(char* outBuf, size_t bufSize);          // "grid:r0c0,r0c1,..." text

  // For a given worker (0..3) populate a 16-byte payload of angle indices in
  // the order [col0 row0..7][col1 row0..7].
  void buildWorkerPayload(uint8_t workerId, uint8_t out[16]);
}
