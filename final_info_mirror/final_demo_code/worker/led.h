// led.h — heartbeat blink + activity flash on LED_BUILTIN.
#pragma once
#include <Arduino.h>

namespace led {
  void begin();
  void tick();
  void flashActivity(uint16_t ms = 80);
  void blinkFor(uint16_t ms);   // brief solid-on then resume heartbeat
}
