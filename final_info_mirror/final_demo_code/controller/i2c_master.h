// i2c_master.h — sends commands to worker Picos.
#pragma once
#include <Arduino.h>
#include "config.h"

namespace i2cm {
  void begin();

  // Sync the full grid to all workers (skips workers whose payload is unchanged).
  void syncAll(bool force = false);

  // Tell ONE worker about ONE servo (does not update local grid; caller does).
  bool sendOne(uint8_t workerId, uint8_t colInWorker, uint8_t row, uint8_t angleIdx);

  // Worker probes / utilities.
  bool ping(uint8_t workerId);
  void scanAll();
  bool blinkAll(uint16_t durationMs);

  // Diagnostics.
  bool isAlive(uint8_t workerId);
  uint32_t framesSent();
  uint32_t framesFailed();

  // Call from loop(): retries ping() on offline workers every I2C_OFFLINE_REPROBE_MS.
  void maybeRecoverOffline();

  // Helper: 8-bit XOR checksum used by the worker.
  uint8_t xorChecksum(const uint8_t* data, size_t len);
}
