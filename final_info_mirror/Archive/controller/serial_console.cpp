#include "serial_console.h"
#include <Arduino.h>
#include "ap_server.h"

namespace serialcli {

static String buf;

void begin() {
  buf.reserve(96);
  Serial.println("[CLI] patterns: march|march-row|march-diag|wave|gradwave|gradient|ripple|checker|stop; sweep on/off, ...");
}

void tick() {
  while (Serial.available()) {
    int c = Serial.read();
    if (c < 0) break;
    if (c == '\r') continue;
    if (c == '\n') {
      if (buf.length()) {
        ap_server::executeText(buf);
        buf = "";
      }
      continue;
    }
    if (buf.length() < 80) buf += (char)c;
  }
}

}  // namespace serialcli
