// worker.ino — Wooden Mirror servo worker (one of four).
//
// Build each worker with arduino-cli (`rpipicow`). CYW43 is brought up in
// Wi-Fi OFF mode so `LED_BUILTIN` (on the wireless chip) can blink like the
// controller:
//   arduino-cli compile --fqbn rp2040:rp2040:rpipicow \
//       --build-property "compiler.cpp.extra_flags=-DWORKER_ID=0" \
//       --output-dir build/w0 worker/
// Then upload `build/w0/worker.ino.uf2` in BOOTSEL mode; repeat for IDs 1..3.
// WORKER_ID picks the I2C address (0x10 + id) and columns (2N, 2N+1).
//
// Also prints to USB serial every received command so the controller-side HIL
// test can verify wire-level traffic.

#include <Arduino.h>
#if defined(ARDUINO_RASPBERRY_PI_PICO_W) || defined(ARDUINO_RASPBERRY_PI_PICO_2W)
#include <WiFi.h>
#endif

#include "config.h"
#include "led.h"
#include "servo_bank.h"
#include "i2c_slave.h"

static uint32_t lastPrint = 0;

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 2500) delay(10);

  Serial.println();
  Serial.println("════════════════════════════════════════");
  Serial.printf ("  Wooden Mirror — Worker %d  (I2C 0x%02X)\n", (int)WORKER_ID, (int)I2C_ADDR);
  Serial.printf ("  Cols owned: %d, %d   Pins: 0..15\n",
                 (int)WORKER_ID * 2, (int)WORKER_ID * 2 + 1);
  Serial.println("════════════════════════════════════════");

#if defined(ARDUINO_RASPBERRY_PI_PICO_W) || defined(ARDUINO_RASPBERRY_PI_PICO_2W)
  // LED_BUILTIN is on CYW43 — bring the radio up in OFF mode so heartbeat works.
  WiFi.mode(WIFI_OFF);
#endif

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
