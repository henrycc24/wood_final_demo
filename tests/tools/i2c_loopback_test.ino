// i2c_loopback_test.ino — temporary worker firmware that just prints every
// I2C byte it receives, with no servo moves. Use it to verify wire-level
// traffic from the controller without depending on the full worker firmware.
//
// Flash with the same FQBN as your board (e.g. `rpipicow` on Pico W so
// `LED_BUILTIN` on CYW43 works after `WiFi.mode(WIFI_OFF)`). Wire like a worker:
// SDA=GP16, SCL=GP17, shared GND. Address defaults to 0x10; change WORKER_ID to
// test others.

#include <Arduino.h>
#if defined(ARDUINO_RASPBERRY_PI_PICO_W) || defined(ARDUINO_RASPBERRY_PI_PICO_2W)
#include <WiFi.h>
#endif
#include <Wire.h>

#ifndef WORKER_ID
#define WORKER_ID 0
#endif
#define I2C_ADDR (0x10 + WORKER_ID)
#define SDA_PIN 16
#define SCL_PIN 17

volatile uint32_t total = 0;

static void onReceive(int n) {
  total++;
  Serial.print("[I2C] recv ");
  Serial.print(n);
  Serial.print(" bytes:");
  while (Wire.available()) {
    uint8_t b = Wire.read();
    Serial.print(' ');
    if (b < 16) Serial.print('0');
    Serial.print(b, HEX);
  }
  Serial.println();
}

static void onRequest() { Wire.write((uint8_t)1); }

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 2000) delay(10);
#if defined(ARDUINO_RASPBERRY_PI_PICO_W) || defined(ARDUINO_RASPBERRY_PI_PICO_2W)
  WiFi.mode(WIFI_OFF);
#endif
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.printf("[LOOPBACK] worker %d listening on 0x%02X\n", WORKER_ID, I2C_ADDR);
  Wire.setSDA(SDA_PIN);
  Wire.setSCL(SCL_PIN);
  Wire.begin((uint8_t)I2C_ADDR);
  Wire.onReceive(onReceive);
  Wire.onRequest(onRequest);
}

void loop() {
  static unsigned long lastBlink = 0;
  if (millis() - lastBlink > 500) {
    lastBlink = millis();
    digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN));
  }
  static unsigned long lastPrint = 0;
  if (millis() - lastPrint > 5000) {
    lastPrint = millis();
    Serial.printf("[LOOPBACK] total=%lu\n", (unsigned long)total);
  }
}
