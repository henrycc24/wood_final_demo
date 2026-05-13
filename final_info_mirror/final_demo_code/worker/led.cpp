#include "led.h"
#include "config.h"

namespace led {

static uint32_t lastToggle = 0;
static bool state = false;
static uint32_t flashUntil = 0;

void begin() {
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);
}

void flashActivity(uint16_t ms) {
  flashUntil = millis() + ms;
  digitalWrite(LED_BUILTIN, HIGH);
}

void blinkFor(uint16_t ms) { flashActivity(ms); }

void tick() {
  uint32_t now = millis();
  if (flashUntil) {
    if (now < flashUntil) { return; }
    flashUntil = 0;
    state = false;
    digitalWrite(LED_BUILTIN, LOW);
    lastToggle = now;
    return;
  }
  if (now - lastToggle >= HEARTBEAT_MS) {
    lastToggle = now;
    state = !state;
    digitalWrite(LED_BUILTIN, state ? HIGH : LOW);
  }
}

}  // namespace led
