#include "led.h"
#include "config.h"

namespace led {

static uint32_t lastToggle = 0;
static bool state = false;
static uint32_t flashUntil = 0;
static bool errorMode = false;

void begin() {
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);
}

void flashActivity(uint16_t ms) {
  flashUntil = millis() + ms;
  digitalWrite(LED_BUILTIN, HIGH);
}

void setError(bool err) { errorMode = err; }

void tick() {
  uint32_t now = millis();
  if (flashUntil && now < flashUntil) {
    // currently in activity flash, keep on
    return;
  }
  if (flashUntil && now >= flashUntil) {
    flashUntil = 0;
    state = false;
    digitalWrite(LED_BUILTIN, LOW);
    lastToggle = now;
    return;
  }
  uint32_t period = errorMode ? 120 : HEARTBEAT_MS;
  if (now - lastToggle >= period) {
    lastToggle = now;
    state = !state;
    digitalWrite(LED_BUILTIN, state ? HIGH : LOW);
  }
}

}  // namespace led
