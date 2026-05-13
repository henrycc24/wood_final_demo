// serial_console.h — read commands from USB serial and run them through the
// same dispatcher the WebSocket uses. Useful for HIL testing when WS is not
// reachable.
#pragma once
namespace serialcli {
  void begin();
  void tick();
}
