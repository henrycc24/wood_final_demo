// controller.ino — Wooden Mirror master controller (Pico W; Pico 2 W also OK).
//
// Hosts:
//   - SoftAP "WoodenMirror"/"woodenmirror" on 192.168.4.1
//   - HTTP server on :80 serving the inlined UI
//   - WebSocket on :81 for live commands and grid frames
//   - I2C bus on SDA=GP16, SCL=GP17 to four workers at 0x10..0x13
//
// Sub-modules (each with its own header pair):
//   ap_server, grid, i2c_master, patterns, led
// UI bytes live in ui_assets.h, generated from ui/ by ui/build.py.

#include "config.h"
#include "led.h"
#include "grid.h"
#include "i2c_master.h"
#include "patterns.h"
#include "ap_server.h"
#include "serial_console.h"

static uint32_t lastStatusPrint = 0;

static void printBanner() {
  Serial.println();
  Serial.println("════════════════════════════════════════");
  Serial.println("  Wooden Mirror — Controller (Pico W)");
  Serial.printf ("  AP: %s / %s    angles: 30..150 step 30 (5 levels)\n", AP_SSID, AP_PASSWORD);
  Serial.printf ("  4 workers x 16 servos = 64 cells\n");
  Serial.println("════════════════════════════════════════");
}

static void heartbeatPrint() {
  uint32_t now = millis();
  if (now - lastStatusPrint < STATUS_PRINT_MS) return;
  lastStatusPrint = now;
  Serial.printf("[STATUS] up=%lus tx=%lu fail=%lu mode=%s clients=%u workers=%d%d%d%d\n",
                now / 1000UL,
                (unsigned long)i2cm::framesSent(),
                (unsigned long)i2cm::framesFailed(),
                patterns::modeName(),
                (unsigned)ap_server::clientCount(),
                i2cm::isAlive(0), i2cm::isAlive(1), i2cm::isAlive(2), i2cm::isAlive(3));
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 2500) delay(10);

  printBanner();

  grid::begin();
  patterns::begin();
  i2cm::begin();
  i2cm::scanAll();

  // Push the home grid (all 90°) so the panel comes up at default.
  i2cm::syncAll(true);

  ap_server::begin();  // WiFi / softAP — CYW43 LED needs radio init first
  led::begin();
  serialcli::begin();
  Serial.println("[READY]");
}

void loop() {
  led::tick();
  serialcli::tick();
  ap_server::loop();

  if (patterns::tick()) {
    i2cm::syncAll();
    ap_server::broadcastGrid();
    if (patterns::mode() == patterns::MODE_SWEEP) {
      char buf[48];
      snprintf(buf, sizeof(buf), "sweep:col=%u,row=%u,angle=%u",
               patterns::sweepCol(), patterns::sweepRow(), patterns::sweepAngleIdx());
      ap_server::broadcast(buf);
    }
  }

  heartbeatPrint();
}
