// i2c_slave.cpp — uses the Pico SDK's `pico_i2c_slave` directly instead of
// Arduino Wire. The Earle-Philhower Wire slave reads only one byte per
// IRQ and races STOP_DET against the FIFO drain, so frames longer than a
// few bytes get silently truncated. pico_i2c_slave drains every available
// byte on each RECEIVE event and only fires FINISH on STOP, so it
// reliably handles whole-frame transactions.
#include "i2c_slave.h"
#include "config.h"
#include "servo_bank.h"
#include "led.h"

#include <Arduino.h>
#include "hardware/i2c.h"
#include "hardware/gpio.h"
#include "pico/i2c_slave.h"

namespace i2cs {

#define MAX_FRAME 32
static volatile uint32_t total = 0, good = 0, bad = 0;
static volatile uint8_t  lastCmd = 0;
static volatile bool     pendingBlinkRequest = false;
static volatile uint16_t pendingBlinkMs = 0;

// Per-transaction RX buffer (filled in IRQ as bytes arrive, processed on FINISH).
static volatile uint8_t  rxBuf[MAX_FRAME];
static volatile uint8_t  rxLen = 0;

// Diagnostic for last truncated/bad frame so loop() can print it.
static volatile uint8_t  diagBuf[MAX_FRAME];
static volatile uint8_t  diagLen = 0;
static volatile uint8_t  diagReason = 0;
static volatile bool     diagPending = false;

static uint8_t xorChecksum(const uint8_t* d, size_t n) {
  uint8_t x = 0;
  for (size_t i = 0; i < n; i++) x ^= d[i];
  return x;
}

static void recordBad(uint8_t reason) {
  diagReason = reason;
  diagLen = rxLen;
  for (uint8_t i = 0; i < rxLen; i++) diagBuf[i] = rxBuf[i];
  diagPending = true;
}

static void applyFrame() {
  if (rxLen < 2) { bad++; recordBad(1); return; }
  uint8_t cmd  = rxBuf[0];
  uint8_t got  = rxBuf[rxLen - 1];
  uint8_t want = xorChecksum((const uint8_t*)rxBuf, rxLen - 1);
  if (got != want) { bad++; recordBad(2); return; }
  lastCmd = cmd;
  switch (cmd) {
    case CMD_SET_COL:
      if (rxLen != 11) { bad++; recordBad(3); return; }
      servos::setColumn(rxBuf[1], (const uint8_t*)&rxBuf[2]);
      good++;
      break;
    case CMD_SET_ONE:
      if (rxLen != 5) { bad++; recordBad(3); return; }
      servos::setCellInWorker(rxBuf[1], rxBuf[2], rxBuf[3]);
      good++;
      break;
    case CMD_PING:
      if (rxLen != 2) { bad++; recordBad(3); return; }
      good++;
      break;
    case CMD_BLINK:
      if (rxLen != 4) { bad++; recordBad(3); return; }
      pendingBlinkMs = ((uint16_t)rxBuf[1] << 8) | rxBuf[2];
      pendingBlinkRequest = true;
      good++;
      break;
    default:
      bad++;
      recordBad(4);
      return;
  }
  led::flashActivity(ACTIVITY_MS);
}

// Single SDK callback: drain on RECEIVE, reply on REQUEST, process on FINISH.
static void slaveHandler(i2c_inst_t* i2c, i2c_slave_event_t event) {
  switch (event) {
    case I2C_SLAVE_RECEIVE: {
      // Drain everything available right now. The SDK guarantees this is
      // called whenever the RX FIFO has data — we slurp it all.
      while (i2c_get_read_available(i2c)) {
        uint8_t b = i2c_read_byte_raw(i2c);
        if (rxLen < MAX_FRAME) rxBuf[rxLen++] = b;
      }
      break;
    }
    case I2C_SLAVE_REQUEST: {
      // Master read (used by ping). Reply with status byte = 1 (alive).
      i2c_write_byte_raw(i2c, 0x01);
      break;
    }
    case I2C_SLAVE_FINISH: {
      total++;
      applyFrame();
      rxLen = 0;
      break;
    }
  }
}

void begin() {
  // Set GPIOs into I2C alt-function and enable internal pull-ups (shared bus
  // still wants external 4.7 kΩ pull-ups, but the internal ones get us through
  // bench-top wiring without dedicated resistors).
  gpio_init(I2C_SDA_PIN);
  gpio_init(I2C_SCL_PIN);
  gpio_set_function(I2C_SDA_PIN, GPIO_FUNC_I2C);
  gpio_set_function(I2C_SCL_PIN, GPIO_FUNC_I2C);
  gpio_pull_up(I2C_SDA_PIN);
  gpio_pull_up(I2C_SCL_PIN);

  i2c_init(i2c0, 100 * 1000);          // baud is for master timing only
  i2c_slave_init(i2c0, (uint8_t)I2C_ADDR, slaveHandler);
}

void poll() {
  if (pendingBlinkRequest) {
    pendingBlinkRequest = false;
    led::blinkFor(pendingBlinkMs);
  }
  if (diagPending) {
    diagPending = false;
    static const char* REASONS[] = {"none", "short", "badcs", "wronglen", "unkncmd"};
    uint8_t r = diagReason; if (r > 4) r = 0;
    Serial.printf("[BAD] reason=%s len=%u bytes=", REASONS[r], (unsigned)diagLen);
    for (uint8_t i = 0; i < diagLen; i++) Serial.printf("%02X ", diagBuf[i]);
    Serial.println();
  }
}

uint32_t messages()       { return total; }
uint32_t goodMessages()   { return good; }
uint32_t badMessages()    { return bad; }
uint8_t  lastCommand()    { return lastCmd; }

}  // namespace i2cs
