// i2c_slave.h — receives controller commands and dispatches to servos/led.
#pragma once
#include <Arduino.h>

namespace i2cs {
  void begin();             // initialize Wire as slave at I2C_ADDR
  uint32_t messages();      // total received messages (good or bad)
  uint32_t goodMessages();  // accepted (checksum ok, valid command)
  uint32_t badMessages();   // dropped
  uint8_t lastCommand();    // command id of the most recent message
  void poll();              // optional: handle deferred work; safe to call from loop
}
