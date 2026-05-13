#include "patterns.h"
#include "grid.h"

namespace patterns {

static Mode     curMode  = MODE_NONE;
static uint16_t stepMs   = 200;
static uint32_t lastStep = 0;
static uint32_t tickIdx  = 0;
static uint8_t  swCol = 0, swRow = 0, swAng = 0;

void begin() { curMode = MODE_NONE; stepMs = 200; tickIdx = 0; swCol = swRow = swAng = 0; }

void setMode(Mode m) {
  curMode = m;
  tickIdx = 0;
  lastStep = 0;
  if (m == MODE_SWEEP) { swCol = swRow = swAng = 0; }
  // NOTE: MODE_NONE deliberately leaves the grid untouched so that
  // single-cell `set`/`fill` commands (which call setMode(MODE_NONE) first
  // to halt any running animation) can build incrementally on top of the
  // current grid state.
}

void setSpeed(uint16_t ms) {
  if (ms < 20) ms = 20;
  if (ms > 5000) ms = 5000;
  stepMs = ms;
}

Mode mode() { return curMode; }
uint16_t speed() { return stepMs; }
const char* modeName() {
  switch (curMode) {
    case MODE_WAVE:     return "wave";
    case MODE_GRADIENT: return "gradient";
    case MODE_RIPPLE:   return "ripple";
    case MODE_CHECKER:  return "checker";
    case MODE_SWEEP:    return "sweep";
    default:            return "stop";
  }
}
uint8_t sweepCol()      { return swCol; }
uint8_t sweepRow()      { return swRow; }
uint8_t sweepAngleIdx() { return swAng; }

// Cycle palette indices 0..4 in a triangular wave length 8.
static inline uint8_t triLevel(uint32_t k) {
  static const uint8_t TRI[8] = { 0, 1, 2, 3, 4, 3, 2, 1 };
  return TRI[k & 7];
}

static void renderWave(uint32_t t) {
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++)
      grid::set(r, c, triLevel(t + r + c));
}

static void renderGradient(uint32_t t) {
  // diagonal gradient that scrolls
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      grid::set(r, c, (uint8_t)((r + c + t) % ANGLE_LEVELS));
    }
}

static void renderRipple(uint32_t t) {
  // distance-from-center modulated
  for (uint8_t r = 0; r < GRID_ROWS; r++) {
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      int dx = (int)c - 4;
      int dy = (int)r - 4;
      uint32_t d = (uint32_t)(dx * dx + dy * dy);
      grid::set(r, c, triLevel(d + t));
    }
  }
}

static void renderChecker(uint32_t t) {
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      bool on = ((r + c + t) & 1);
      grid::set(r, c, on ? (uint8_t)(ANGLE_LEVELS - 1) : 0);  // 150° vs 30°
    }
}

static void renderSweep() {
  // Reset everything to default 90° then light up exactly one cell at the
  // current sweep angle (which walks across all palette levels).
  grid::fill(ANGLE_DEFAULT);
  // Map (swCol,swRow) into actual grid coordinates: column-major across the panel.
  uint8_t row = swRow;
  uint8_t col = swCol;
  grid::set(row, col, swAng);
}

static void advanceSweep() {
  swAng++;
  if (swAng >= ANGLE_LEVELS) {
    swAng = 0;
    swRow++;
    if (swRow >= GRID_ROWS) {
      swRow = 0;
      swCol++;
      if (swCol >= GRID_COLS) swCol = 0;
    }
  }
}

bool tick() {
  if (curMode == MODE_NONE) return false;
  uint32_t now = millis();
  if (lastStep == 0) lastStep = now;
  if (now - lastStep < stepMs) return false;
  lastStep = now;

  switch (curMode) {
    case MODE_WAVE:     renderWave(tickIdx); break;
    case MODE_GRADIENT: renderGradient(tickIdx); break;
    case MODE_RIPPLE:   renderRipple(tickIdx); break;
    case MODE_CHECKER:  renderChecker(tickIdx); break;
    case MODE_SWEEP:    renderSweep(); advanceSweep(); break;
    default:            return false;
  }
  tickIdx++;
  return true;
}

}  // namespace patterns
