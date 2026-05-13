// led.h — non-blocking heartbeat on LED_BUILTIN + activity flash.
#pragma once
#include <Arduino.h>

namespace led {
  void begin();
  void tick();                  // call every loop()
  void flashActivity(uint16_t ms = 80);  // brief brighter blink to signal traffic
  void setError(bool err);      // when true, blinks fast
}
