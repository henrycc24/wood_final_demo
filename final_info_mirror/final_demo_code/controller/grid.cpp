#include "grid.h"

namespace grid {

static uint8_t g[GRID_ROWS][GRID_COLS];

void begin() {
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++) g[r][c] = ANGLE_DEFAULT;
}

uint8_t get(uint8_t row, uint8_t col) {
  if (row >= GRID_ROWS || col >= GRID_COLS) return ANGLE_DEFAULT;
  return g[row][col];
}

bool set(uint8_t row, uint8_t col, uint8_t angleIdx) {
  if (row >= GRID_ROWS || col >= GRID_COLS) return false;
  if (angleIdx >= ANGLE_LEVELS) angleIdx = ANGLE_DEFAULT;
  if (g[row][col] == angleIdx) return false;
  g[row][col] = angleIdx;
  return true;
}

void fill(uint8_t angleIdx) {
  if (angleIdx >= ANGLE_LEVELS) angleIdx = ANGLE_DEFAULT;
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++) g[r][c] = angleIdx;
}

void copyTo(uint8_t out[GRID_ROWS][GRID_COLS]) {
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++) out[r][c] = g[r][c];
}

void loadFromFlat(const uint8_t* buf64) {
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      uint8_t v = buf64[r * GRID_COLS + c] & 0x07;
      if (v >= ANGLE_LEVELS) v = ANGLE_DEFAULT;
      g[r][c] = v;
    }
}

void serialize(char* outBuf, size_t bufSize) {
  size_t pos = 0;
  pos += snprintf(outBuf + pos, bufSize - pos, "grid:");
  for (uint8_t r = 0; r < GRID_ROWS; r++) {
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      pos += snprintf(outBuf + pos, bufSize - pos, "%u%s",
                      g[r][c],
                      (r == GRID_ROWS - 1 && c == GRID_COLS - 1) ? "" : ",");
      if (pos >= bufSize - 4) return;
    }
  }
}

void buildWorkerPayload(uint8_t workerId, uint8_t out[16]) {
  // Worker w owns columns w*2 and w*2+1. Layout: col0 rows 0..7, col1 rows 0..7.
  uint8_t col0 = workerId * COLS_PER_WORKER;
  uint8_t col1 = col0 + 1;
  for (uint8_t r = 0; r < GRID_ROWS; r++) out[r] = g[r][col0];
  for (uint8_t r = 0; r < GRID_ROWS; r++) out[GRID_ROWS + r] = g[r][col1];
}

}  // namespace grid
