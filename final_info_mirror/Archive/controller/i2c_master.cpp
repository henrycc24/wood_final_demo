#include "i2c_master.h"
#include "grid.h"
#include "led.h"
#include <Wire.h>

namespace i2cm {

static bool alive[NUM_WORKERS];
static int  failCount[NUM_WORKERS];
static uint8_t lastSent[NUM_WORKERS][16];
static bool lastValid[NUM_WORKERS];
static uint32_t txFrames = 0;
static uint32_t txFails  = 0;

uint8_t xorChecksum(const uint8_t* data, size_t len) {
  uint8_t x = 0;
  for (size_t i = 0; i < len; i++) x ^= data[i];
  return x;
}

void begin() {
  for (uint8_t w = 0; w < NUM_WORKERS; w++) {
    alive[w] = false;
    failCount[w] = 0;
    lastValid[w] = false;
  }
  Wire.setSDA(I2C_SDA_PIN);
  Wire.setSCL(I2C_SCL_PIN);
  Wire.begin();
  Wire.setClock(I2C_CLOCK_HZ);
  Wire.setTimeout(50);
}

// One-shot transaction. The legacy firmware that worked on the same wiring
// did exactly this — no retry, no bus recovery, no rescheduling.
static bool writePacket(uint8_t workerId, const uint8_t* buf, size_t len, bool ignoreAlive) {
  if (!ignoreAlive && !alive[workerId]) return false;
  Wire.beginTransmission(WORKER_ADDR[workerId]);
  size_t wrote = Wire.write(buf, len);
  uint8_t err = Wire.endTransmission();
  if (err == 0 && wrote == len) {
    if (!alive[workerId]) {
      Serial.printf("[I2C] worker %u ONLINE\n", workerId);
      alive[workerId] = true;
    }
    failCount[workerId] = 0;
    txFrames++;
    return true;
  }
  txFails++;
  failCount[workerId]++;
  Serial.printf("[I2C] w%u FAIL err=%u wrote=%u/%u bytes:", workerId, (unsigned)err, (unsigned)wrote, (unsigned)len);
  for (size_t i = 0; i < len; i++) Serial.printf(" %02X", buf[i]);
  Serial.println();
  if (alive[workerId] && failCount[workerId] >= WORKER_FAIL_LIMIT) {
    Serial.printf("[I2C] worker %u OFFLINE after %d fails\n", workerId, failCount[workerId]);
    alive[workerId] = false;
    led::setError(true);
  }
  return false;
}

// Send the 8 angle bytes for one column of a single worker. Frame layout:
//   [CMD_SET_COL] [colInWorker] [a0..a7] [xor cs]   -- 11 bytes total
// Retries up to 3 times because at the default I2C clock (10 kHz) on internal
// pull-ups the bus occasionally drops a frame; the worker discards anything
// with a bad checksum so retransmission is safe.
static bool sendColumn(uint8_t workerId, uint8_t colInWorker, const uint8_t angles[8]) {
  uint8_t buf[11];
  buf[0]  = CMD_SET_COL;
  buf[1]  = colInWorker & 0x01;
  for (uint8_t r = 0; r < 8; r++) buf[2 + r] = angles[r];
  buf[10] = xorChecksum(buf, 10);
  for (int attempt = 0; attempt < 3; attempt++) {
    if (writePacket(workerId, buf, 11, false)) return true;
    delay(3);
  }
  return false;
}

void syncAll(bool force) {
  for (uint8_t w = 0; w < NUM_WORKERS; w++) {
    if (!alive[w]) continue;
    uint8_t bytes[16];
    grid::buildWorkerPayload(w, bytes);   // bytes[0..7]=col0, bytes[8..15]=col1
    bool changed = !lastValid[w];
    if (!changed) {
      for (int i = 0; i < 16; i++) if (bytes[i] != lastSent[w][i]) { changed = true; break; }
    }
    if (!changed && !force) continue;

    bool ok0 = sendColumn(w, 0, &bytes[0]);
    delay(2);   // give the slave's per-byte ISR time to drain & process
    bool ok1 = sendColumn(w, 1, &bytes[8]);
    delay(2);
    if (ok0 && ok1) {
      memcpy(lastSent[w], bytes, 16);
      lastValid[w] = true;
      led::flashActivity();
    }
  }
  bool any = false;
  for (uint8_t w = 0; w < NUM_WORKERS; w++) if (!alive[w]) { any = true; break; }
  if (!any) led::setError(false);
}

bool sendOne(uint8_t workerId, uint8_t colInWorker, uint8_t row, uint8_t angleIdx) {
  if (workerId >= NUM_WORKERS) return false;
  if (!alive[workerId]) return false;
  uint8_t buf[5];
  buf[0] = CMD_SET_ONE;
  buf[1] = colInWorker & 0x01;
  buf[2] = row & 0x07;
  buf[3] = angleIdx & 0x07;
  buf[4] = xorChecksum(buf, 4);
  // Send twice deliberately: data corruption that survives the I2C ACK path
  // is silently dropped by the slave (bad XOR checksum), so a duplicate
  // unconditional retransmit is the cheapest way to make a single SET_ONE
  // command robust against an internal-pull-up bus. The command is idempotent.
  bool ok = false;
  for (int attempt = 0; attempt < 3 && !ok; attempt++) {
    ok = writePacket(workerId, buf, 5, false);
    if (!ok) delay(3);
  }
  if (ok) {
    delay(2);
    writePacket(workerId, buf, 5, false);
  }
  if (ok) led::flashActivity();
  if (ok && lastValid[workerId]) {
    uint8_t off = (colInWorker == 0) ? row : (GRID_ROWS + row);
    lastSent[workerId][off] = angleIdx & 0x07;
  }
  return ok;
}

static constexpr uint8_t PING_REPLY_BYTE = 0x01;

bool ping(uint8_t workerId) {
  if (workerId >= NUM_WORKERS) return false;
  uint8_t addr = WORKER_ADDR[workerId];
  uint8_t buf[2] = { CMD_PING, CMD_PING };  // checksum(CMD_PING) == CMD_PING

  // Write PING, then read one byte back from the slave (worker/i2c_slave.cpp:
  // I2C_SLAVE_REQUEST → 0x01). Verifies both directions on the bus; ACK-only
  // writes can succeed without the slave RX path working correctly.
  Wire.beginTransmission(addr);
  size_t wrote = Wire.write(buf, 2);
  uint8_t err = Wire.endTransmission(false);  // repeated start before read
  bool writeOk = (err == 0 && wrote == 2);

  uint8_t reply = 0;
  bool readOk = false;
  if (writeOk) {
    size_t n = Wire.requestFrom((uint8_t)addr, (size_t)1);
    if (n >= 1 && Wire.available()) {
      reply = Wire.read();
      readOk = (reply == PING_REPLY_BYTE);
    }
  } else {
    (void)Wire.endTransmission(true);  // release bus
  }

  if (writeOk && readOk) {
    if (!alive[workerId]) {
      Serial.printf("[I2C] worker %u ONLINE\n", workerId);
      alive[workerId] = true;
    }
    failCount[workerId] = 0;
    txFrames++;
    return true;
  }

  txFails++;
  failCount[workerId]++;
  if (writeOk && !readOk) {
    Serial.printf("[I2C] w%u ping read FAIL got=0x%02X (want 0x01)\n",
                  workerId, reply);
  } else {
    Serial.printf("[I2C] w%u ping write FAIL err=%u wrote=%u/%u bytes:", workerId,
                  (unsigned)err, (unsigned)wrote, 2u);
    for (size_t i = 0; i < wrote && i < 2; i++) Serial.printf(" %02X", buf[i]);
    Serial.println();
  }
  if (alive[workerId] && failCount[workerId] >= WORKER_FAIL_LIMIT) {
    Serial.printf("[I2C] worker %u OFFLINE after %d fails\n", workerId, failCount[workerId]);
    alive[workerId] = false;
    led::setError(true);
  }
  return false;
}

void maybeRecoverOffline() {
  static uint32_t last = 0;
  uint32_t now = millis();
  if ((uint32_t)(now - last) < I2C_OFFLINE_REPROBE_MS) return;
  last = now;

  bool anyOffline = false;
  for (uint8_t w = 0; w < NUM_WORKERS; w++) {
    if (!alive[w]) {
      anyOffline = true;
      break;
    }
  }
  if (!anyOffline) return;

  for (uint8_t w = 0; w < NUM_WORKERS; w++) {
    if (!alive[w]) ping(w);
  }
}

void scanAll() {
  Serial.println("[I2C] scanning workers...");
  for (uint8_t w = 0; w < NUM_WORKERS; w++) {
    bool ok = ping(w);
    Serial.printf("  worker %u (0x%02X) %s\n", w, WORKER_ADDR[w], ok ? "OK" : "MISS");
    delayMicroseconds(500);
  }
}

bool blinkAll(uint16_t durationMs) {
  uint8_t hi = (durationMs >> 8) & 0xFF;
  uint8_t lo = durationMs & 0xFF;
  uint8_t buf[4] = { CMD_BLINK, hi, lo, 0 };
  buf[3] = xorChecksum(buf, 3);
  bool any = false;
  for (uint8_t w = 0; w < NUM_WORKERS; w++) {
    if (writePacket(w, buf, 4, false)) any = true;
    delay(1);
  }
  return any;
}

bool isAlive(uint8_t workerId) {
  if (workerId >= NUM_WORKERS) return false;
  return alive[workerId];
}

uint32_t framesSent()   { return txFrames; }
uint32_t framesFailed() { return txFails; }

}  // namespace i2cm
