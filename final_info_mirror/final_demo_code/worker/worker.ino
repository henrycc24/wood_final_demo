// worker.ino — Wooden Mirror servo worker (one of four, each a Pico W).
//
// Build a separate binary per worker, e.g. with arduino-cli:
//   arduino-cli compile --fqbn rp2040:rp2040:rpipicow \
//       --build-property "compiler.cpp.extra_flags=-DWORKER_ID=0" \
//       --output-dir build/w0 worker/
// Then upload `build/w0/worker.ino.uf2` to worker 0 in BOOTSEL mode, and so
// on for IDs 1, 2, 3. WORKER_ID picks the I2C address (0x10 + id) and the
// columns this Pico owns: worker N drives columns 2N and 2N+1.
//
// The worker does NOT use WiFi, but the Pico W's onboard LED is wired through
// the CYW43 wireless chip. We initialise the chip (but not WiFi) so that
// LED_BUILTIN (heartbeat blink) works reliably.
//
// Also prints to USB serial every received command so the controller-side HIL
// test can verify wire-level traffic.

#include "config.h"
#include "led.h"
#include "servo_bank.h"
#include "i2c_slave.h"

// Pico W LED is on the CYW43 chip — need WiFi header so the core can init it.
#include <WiFi.h>

static uint32_t lastPrint = 0;

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 2500) delay(10);

  // Initialise CYW43 for LED_BUILTIN access (no WiFi needed on workers).
  // WiFi.mode(WIFI_OFF) boots the chip but keeps the radio off.
  WiFi.mode(WIFI_OFF);

  Serial.println();
  Serial.println("════════════════════════════════════════");
  Serial.printf ("  Wooden Mirror — Worker %d  (I2C 0x%02X)  [Pico W]\n", (int)WORKER_ID, (int)I2C_ADDR);
  Serial.printf ("  Cols owned: %d, %d   Pins: 0..15\n",
                 (int)WORKER_ID * 2, (int)WORKER_ID * 2 + 1);
  Serial.println("════════════════════════════════════════");

  led::begin();
#ifndef NO_SERVOS
  servos::begin();
#else
  Serial.println("[WORKER] servos DISABLED for I2C bring-up test");
#endif
  i2cs::begin();
  Serial.println("[READY] listening for I2C commands");
}

void loop() {
  led::tick();
  i2cs::poll();

  uint32_t now = millis();
  if (now - lastPrint >= STATUS_PRINT_MS) {
    lastPrint = now;
    Serial.printf("[STATUS] up=%lus rx=%lu ok=%lu bad=%lu lastCmd=0x%02X | servos:",
                  now / 1000UL,
                  (unsigned long)i2cs::messages(),
                  (unsigned long)i2cs::goodMessages(),
                  (unsigned long)i2cs::badMessages(),
                  i2cs::lastCommand());
    for (uint8_t i = 0; i < NUM_SERVOS; i++) {
      Serial.printf(" %d", servos::currentAngleDeg(i));
    }
    Serial.println();
  }
}
