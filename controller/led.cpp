#include "led.h"
#include "config.h"

namespace led {

static uint32_t bootStart = 0;
static uint32_t flashUntil = 0;
static bool state = false;
static bool errorMode = false;

// Boot: 3 pulses 50ms ON, 80ms OFF → 390ms, then heartbeat ON for HEARTBEAT_ON_MS per HEARTBEAT_MS cycle.
static constexpr uint32_t kBootTotalMs = 50 + 80 + 50 + 80 + 50 + 80;

void begin() {
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);
  bootStart = millis();
  flashUntil = 0;
  state = false;
}

void flashActivity(uint16_t ms) {
  flashUntil = millis() + ms;
}

void setError(bool err) { errorMode = err; }

void tick() {
  uint32_t now = millis();

  if (flashUntil) {
    if (now < flashUntil) {
      digitalWrite(LED_BUILTIN, HIGH);
      return;
    }
    flashUntil = 0;
    digitalWrite(LED_BUILTIN, LOW);
    return;
  }

  uint32_t bt = now - bootStart;
  if (bt < kBootTotalMs) {
    bool on = false;
    if (bt < 50) on = true;
    else if (bt < 130) on = false;
    else if (bt < 180) on = true;
    else if (bt < 260) on = false;
    else if (bt < 310) on = true;
    else on = false;
    if (on != state) {
      state = on;
      digitalWrite(LED_BUILTIN, on ? HIGH : LOW);
    }
    return;
  }

  uint32_t period = errorMode ? 250u : (uint32_t)HEARTBEAT_MS;
  uint32_t onMs   = errorMode ? 60u : (uint32_t)HEARTBEAT_ON_MS;
  uint32_t rel    = now - (bootStart + kBootTotalMs);
  bool want = ((rel % period) < onMs);
  if (want != state) {
    state = want;
    digitalWrite(LED_BUILTIN, want ? HIGH : LOW);
  }
}

}  // namespace led
