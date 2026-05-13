// controller_i2c_test.ino — Minimal I2C master test rig.
//
// Runs on any RP2040 board (regular Pico, Pico W, Pico 2W) and exercises the
// same I2C protocol the full controller uses, but with NO Wi-Fi / AP / WS /
// embedded UI. All control happens over USB serial, which makes it trivial to
// drive from the existing `tests/tools/serial_hil_test.py` HIL harness.
//
// Wiring (matches workers): GP16 = SDA, GP17 = SCL.
// Worker addresses: 0x10..0x13 (use whichever you have flashed).
//
// Recognised commands (one per line):
//   default              -> grid -> 90°, broadcast SET_COL frames to all alive workers
//   fill <0..6>          -> fill grid with angle index, broadcast
//   set <r> <c> <idx>    -> single cell, sends SET_ONE
//   pattern <name>       -> wave|gradient|gradwave|ripple|checker|stop
//   sweep <on|off>       -> single-servo full-range sweep test
//   blink <ms>           -> ask all workers to flash their LED
//   ping                 -> reply 'pong'
//   scan                 -> rescan I2C bus, print which workers responded
//   status               -> print frame counters / per-worker liveness
//   speed <ms>           -> pattern step interval

#include <Arduino.h>
// On Pico W / Pico 2W the LED_BUILTIN pin is wired through the CYW43 wifi chip,
// so we need to link the cyw43 driver in even though we don't use Wi-Fi here.
// Including <WiFi.h> is the cheapest way to pull those symbols in. Harmless on
// non-W boards (linker drops it).
#if defined(ARDUINO_RASPBERRY_PI_PICO_W) || defined(ARDUINO_RASPBERRY_PI_PICO_2W)
  #include <WiFi.h>
#endif
#include "config.h"
#include "led.h"
#include "grid.h"
#include "i2c_master.h"
#include "patterns.h"

static String inbuf;
static uint32_t lastStatusPrint = 0;

static void printGrid() {
  char buf[400];
  grid::serialize(buf, sizeof(buf));
  Serial.println(buf);
}

static void printStatus() {
  Serial.printf(
    "status:frames=%lu,fails=%lu,mode=%s,speed=%u,clients=0\n",
    (unsigned long)i2cm::framesSent(),
    (unsigned long)i2cm::framesFailed(),
    patterns::modeName(),
    (unsigned)patterns::speed());
  Serial.printf("workers:0=%d,1=%d,2=%d,3=%d\n",
                i2cm::isAlive(0), i2cm::isAlive(1),
                i2cm::isAlive(2), i2cm::isAlive(3));
}

static void runCommand(const String& cmd) {
  if (cmd.length() == 0) return;
  Serial.printf("[CMD] %s\n", cmd.c_str());

  if (cmd == "ping")   { Serial.println("pong"); return; }
  if (cmd == "status") { printStatus(); return; }
  if (cmd == "scan")   { i2cm::scanAll(); printStatus(); return; }
  if (cmd == "default") {
    patterns::setMode(patterns::MODE_NONE);
    grid::fill(ANGLE_DEFAULT);
    i2cm::syncAll(true);
    printGrid();
    return;
  }
  if (cmd.startsWith("fill ")) {
    int v = cmd.substring(5).toInt();
    if (v < 0) v = 0;
    if (v >= ANGLE_LEVELS) v = ANGLE_LEVELS - 1;
    patterns::setMode(patterns::MODE_NONE);
    grid::fill((uint8_t)v);
    i2cm::syncAll(true);
    printGrid();
    return;
  }
  if (cmd.startsWith("set ")) {
    int r, c, a;
    if (sscanf(cmd.c_str(), "set %d %d %d", &r, &c, &a) == 3 &&
        r >= 0 && r < GRID_ROWS && c >= 0 && c < GRID_COLS &&
        a >= 0 && a < ANGLE_LEVELS) {
      patterns::setMode(patterns::MODE_NONE);
      bool changed = grid::set((uint8_t)r, (uint8_t)c, (uint8_t)a);
      if (changed) {
        uint8_t workerId    = c / COLS_PER_WORKER;
        uint8_t colInWorker = c % COLS_PER_WORKER;
        i2cm::sendOne(workerId, colInWorker, (uint8_t)r, (uint8_t)a);
      }
      printGrid();
      return;
    }
    Serial.println("err:bad set");
    return;
  }
  if (cmd.startsWith("pattern ")) {
    String name = cmd.substring(8); name.trim();
    if      (name == "wave")      patterns::setMode(patterns::MODE_WAVE);
    else if (name == "gradient") patterns::setMode(patterns::MODE_GRADIENT);
    else if (name == "gradwave") patterns::setMode(patterns::MODE_GRADIENT_WAVE);
    else if (name == "ripple")   patterns::setMode(patterns::MODE_RIPPLE);
    else if (name == "checker")  patterns::setMode(patterns::MODE_CHECKER);
    else if (name == "stop")     patterns::setMode(patterns::MODE_NONE);
    else { Serial.println("err:unknown pattern"); return; }
    Serial.printf("pattern:%s\n", patterns::modeName());
    return;
  }
  if (cmd.startsWith("sweep ")) {
    String s = cmd.substring(6); s.trim();
    patterns::setMode(s == "on" ? patterns::MODE_SWEEP : patterns::MODE_NONE);
    Serial.printf("pattern:%s\n", patterns::modeName());
    return;
  }
  if (cmd.startsWith("blink ")) {
    int ms = cmd.substring(6).toInt();
    if (ms < 20)   ms = 20;
    if (ms > 5000) ms = 5000;
    i2cm::blinkAll((uint16_t)ms);
    return;
  }
  if (cmd.startsWith("speed ")) {
    int s = cmd.substring(6).toInt();
    patterns::setSpeed((uint16_t)s);
    return;
  }
  Serial.println("err:unknown");
}

static void pollSerial() {
  while (Serial.available()) {
    int c = Serial.read();
    if (c < 0) break;
    if (c == '\r') continue;
    if (c == '\n') {
      if (inbuf.length()) { runCommand(inbuf); inbuf = ""; }
      continue;
    }
    if (inbuf.length() < 96) inbuf += (char)c;
  }
}

static void heartbeatPrint() {
  uint32_t now = millis();
  if (now - lastStatusPrint < STATUS_PRINT_MS) return;
  lastStatusPrint = now;
  Serial.printf("[STATUS] up=%lus tx=%lu fail=%lu mode=%s clients=0 workers=%d%d%d%d\n",
                now / 1000UL,
                (unsigned long)i2cm::framesSent(),
                (unsigned long)i2cm::framesFailed(),
                patterns::modeName(),
                i2cm::isAlive(0), i2cm::isAlive(1),
                i2cm::isAlive(2), i2cm::isAlive(3));
}

void setup() {
  Serial.begin(115200);
  uint32_t t0 = millis();
  while (!Serial && millis() - t0 < 2500) delay(10);

#if defined(ARDUINO_RASPBERRY_PI_PICO_W) || defined(ARDUINO_RASPBERRY_PI_PICO_2W)
  // Force the cyw43 driver to initialise so LED_BUILTIN (which is on the
  // wifi chip, not a GPIO) and friends are usable. We don't actually bring up
  // any network — Wi-Fi stays off, but the chip is now powered.
  WiFi.mode(WIFI_OFF);
#endif

  Serial.println();
  Serial.println("════════════════════════════════════════");
  Serial.println("  Wooden Mirror — I2C Test Controller");
  Serial.printf ("  SDA=GP%u SCL=GP%u  clock=%lu Hz\n",
                 (unsigned)I2C_SDA_PIN, (unsigned)I2C_SCL_PIN,
                 (unsigned long)I2C_CLOCK_HZ);
  Serial.println("════════════════════════════════════════");

  led::begin();
  grid::begin();
  patterns::begin();
  i2cm::begin();
  // Workers may still be booting after a power-up. Try scanning a few times
  // with small gaps so we don't permanently mark them dead.
  for (int attempt = 0; attempt < 5; attempt++) {
    i2cm::scanAll();
    bool any = false;
    for (uint8_t w = 0; w < NUM_WORKERS; w++) if (i2cm::isAlive(w)) { any = true; break; }
    if (any) break;
    delay(500);
  }
  i2cm::syncAll(true);
  Serial.println("[CLI] commands: default | fill N | set R C IDX | pattern N | sweep on/off | blink MS | ping | scan | status");
  Serial.println("[READY]");
}

void loop() {
  led::tick();
  pollSerial();
  if (patterns::tick()) {
    i2cm::syncAll();
    char gbuf[400];
    grid::serialize(gbuf, sizeof(gbuf));
    Serial.println(gbuf);
    if (patterns::mode() == patterns::MODE_SWEEP) {
      Serial.printf("sweep:col=%u,row=%u,angle=%u\n",
                    patterns::sweepCol(), patterns::sweepRow(),
                    patterns::sweepAngleIdx());
    }
  }

  // Recover-from-boot-race rescan: only fires when ZERO workers are alive
  // (so workers 1/2/3 being legitimately absent does not keep us scanning).
  // Once at least one worker has answered we stop, because each PING that
  // misses on the bus burns ~1 ms and clobbers the lastCmd opcode that the
  // HIL test asserts against.
  static uint32_t lastRescan = 0;
  if (millis() - lastRescan > 1500) {
    lastRescan = millis();
    bool anyAlive = false;
    for (uint8_t w = 0; w < NUM_WORKERS; w++) if (i2cm::isAlive(w)) { anyAlive = true; break; }
    if (!anyAlive) i2cm::scanAll();
  }

  heartbeatPrint();
}
