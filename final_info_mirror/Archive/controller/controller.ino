// controller.ino — Wooden Mirror master controller (Pico W).
//
// Hosts:
//   - SoftAP "WoodenMirror"/"woodenmirror" on 192.168.4.1
//   - HTTP server + WebSocket on :80 (single port — avoids captive-portal blocks)
//   - I2C bus on SDA=16, SCL=17 to four worker Pico Ws at 0x10..0x13
//
// Sub-modules (each with its own header pair):
//   ap_server, grid, i2c_master, patterns, led
// Default pattern at boot: horizontal gradient wave (patterns::MODE_GRADIENT_WAVE).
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
  Serial.printf ("  AP: %s / %s    angles: -30..150 step 30\n", AP_SSID, AP_PASSWORD);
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
  while (!Serial && millis() - t0 < 300) delay(10);

  printBanner();

  led::begin();
  grid::begin();
  patterns::begin();

  // Bring up SoftAP + HTTP before I2C so the radio stays joinable even if the
  // worker bus is slow or missing (same order as build_controller.ino).
  ap_server::begin();

  i2cm::begin();
  i2cm::scanAll();

  // Push current grid (default: wave pattern from patterns::begin) to workers.
  i2cm::syncAll(true);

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

  i2cm::maybeRecoverOffline();
  heartbeatPrint();
}
