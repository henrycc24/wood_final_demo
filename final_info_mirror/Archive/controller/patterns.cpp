#include "patterns.h"
#include "grid.h"

namespace patterns {

static Mode     curMode  = MODE_NONE;
static uint16_t stepMs   = 200;
static uint32_t lastStep = 0;
static uint32_t tickIdx  = 0;
static uint8_t  swCol = 0, swRow = 0, swAng = 0;

static void renderWave(uint32_t t);
static void renderGradientWave(uint32_t t);

void begin() {
  curMode  = MODE_GRADIENT_WAVE;
  stepMs   = 200;
  tickIdx  = 0;
  lastStep = 0;
  swCol = swRow = swAng = 0;
  renderGradientWave(0);  // first frame matches default horizontal gradient-wave demo
}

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
    case MODE_WAVE:           return "wave";
    case MODE_GRADIENT:       return "gradient";
    case MODE_GRADIENT_WAVE:  return "gradwave";
    case MODE_RIPPLE:        return "ripple";
    case MODE_CHECKER:       return "checker";
    case MODE_MARCH:         return "march";
    case MODE_MARCH_ROW:     return "march-row";
    case MODE_MARCH_DIAG:    return "march-diag";
    case MODE_SWEEP:         return "sweep";
    default:            return "stop";
  }
}
uint8_t sweepCol()      { return swCol; }
uint8_t sweepRow()      { return swRow; }
uint8_t sweepAngleIdx() { return swAng; }

// Cycle 5-level grayscale palette indices 2..6 in a triangular wave (2,3,4,5,6,5,4,3) length 8.
static inline uint8_t triLevel(uint32_t k) {
  static const uint8_t TRI[8] = { 2, 3, 4, 5, 6, 5, 4, 3 };
  return TRI[k & 7];
}

static void renderWave(uint32_t t) {
  // Diamond-shaped wavefronts emanating from the centre; as t advances, crests
  // propagate through every cell (distinct from MODE_RIPPLE, which uses r²+c²).
  const int cx = (int)GRID_COLS / 2;
  const int cy = (int)GRID_ROWS / 2;
  for (uint8_t r = 0; r < GRID_ROWS; r++) {
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      int md = abs((int)r - cy) + abs((int)c - cx);
      grid::set(r, c, triLevel((uint32_t)md + 2u * t));
    }
  }
}

static void renderGradient(uint32_t t) {
  // diagonal gradient that scrolls
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      uint8_t v = ((r + c + t) % 5) + 2;  // cycles 2..6
      grid::set(r, c, v);
    }
}

// Smooth palette ramp across columns (left→right); time shifts it along the panel.
static void renderGradientWave(uint32_t t) {
  for (uint8_t r = 0; r < GRID_ROWS; r++)
    for (uint8_t c = 0; c < GRID_COLS; c++)
      grid::set(r, c, triLevel((uint32_t)t + 3u * (uint32_t)c + (uint32_t)r));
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
      grid::set(r, c, on ? 6 : 2);
    }
}

// Shared marching band: wrap distance d in [0, period); 0..2 -> highlight ramp, else dark.
static inline void setByBandDist(uint8_t r, uint8_t c, int8_t dist, int8_t period) {
  if (dist < 0) dist += period;
  if (dist == 0)      grid::set(r, c, 2);
  else if (dist == 1) grid::set(r, c, 3);
  else if (dist == 2) grid::set(r, c, 4);
  else                grid::set(r, c, 6);
}

// March: bright column sweeps left-to-right.
static void renderMarch(uint32_t t) {
  uint8_t frontCol = t % GRID_COLS;
  for (uint8_t r = 0; r < GRID_ROWS; r++) {
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      int8_t dist = (int8_t)c - (int8_t)frontCol;
      setByBandDist(r, c, dist, (int8_t)GRID_COLS);
    }
  }
}

// March rows: bright horizontal band sweeps top-to-bottom.
static void renderMarchRow(uint32_t t) {
  uint8_t frontRow = t % GRID_ROWS;
  for (uint8_t r = 0; r < GRID_ROWS; r++) {
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      int8_t dist = (int8_t)r - (int8_t)frontRow;
      setByBandDist(r, c, dist, (int8_t)GRID_ROWS);
    }
  }
}

// March diagonal: bright band along anti-diagonals (constant r+c) sweeps across the panel.
static void renderMarchDiag(uint32_t t) {
  const int8_t nDiag = (int8_t)(GRID_ROWS + GRID_COLS - 1);
  uint8_t front = t % (uint32_t)nDiag;
  for (uint8_t r = 0; r < GRID_ROWS; r++) {
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      int8_t d = (int8_t)r + (int8_t)c;
      int8_t dist = d - (int8_t)front;
      setByBandDist(r, c, dist, nDiag);
    }
  }
}

static void renderSweep() {
  // Reset everything to default 90° then light up exactly one cell at the
  // current sweep angle (which walks across all 7 levels).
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
    case MODE_WAVE:            renderWave(tickIdx); break;
    case MODE_GRADIENT:       renderGradient(tickIdx); break;
    case MODE_GRADIENT_WAVE:  renderGradientWave(tickIdx); break;
    case MODE_RIPPLE:         renderRipple(tickIdx); break;
    case MODE_CHECKER:      renderChecker(tickIdx); break;
    case MODE_MARCH:        renderMarch(tickIdx); break;
    case MODE_MARCH_ROW:    renderMarchRow(tickIdx); break;
    case MODE_MARCH_DIAG:   renderMarchDiag(tickIdx); break;
    case MODE_SWEEP:    renderSweep(); advanceSweep(); break;
    default:            return false;
  }
  tickIdx++;
  return true;
}

}  // namespace patterns
