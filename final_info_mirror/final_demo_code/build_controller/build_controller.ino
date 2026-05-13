/**
 * build_controller.ino — Wooden Mirror Master Controller (Pico W)
 *
 * SoftAP "WoodenMirror" / "woodenmirror" -> 192.168.4.1
 *   HTTP :80   serves the embedded UI (web_content.h)
 *   WS   :81   command channel + 65-byte grid broadcasts
 *   UDP  :8888 ONE 69-byte grid packet per frame from the camera Pico
 *   UDP  :8889 outbound 3-byte SUB/UNSUB control to the camera
 *
 * The camera does its own 8x8 quantization, so this firmware never
 * touches raw 96x96 pixels — no reassembly buffer, no malloc per frame.
 *
 * Wire protocol with the camera (see also tests/controller_sim.py):
 *   Camera -> Controller :8888  [0xCC, 0x01, frame_id, ROWS, COLS, 64 bytes] (69 B)
 *   Controller -> Camera :8889  [0xC1, 0x01, cmd]                            (3 B)
 *
 * I2C protocol to each worker (16 bytes per worker):
 *   bytes 0..7  = column A angles (rows 0..7)
 *   bytes 8..15 = column B angles (rows 0..7)
 */

#include <Adafruit_NeoPixel.h>
#include <Arduino.h>
#include <WebServer.h>
#include <WebSocketsServer.h>
#include <WiFi.h>
#include "hardware/i2c.h"
#include <stdint.h>

extern "C" {
#include "lwip/udp.h"
#include "lwip/pbuf.h"
#include "lwip/ip4_addr.h"
}

#include "web_content.h"

// ── Wi-Fi ──────────────────────────────────────────
static const char *AP_SSID = "WoodenMirror";
static const char *AP_PASS = "woodenmirror";

// ── Pins / bus ─────────────────────────────────────
#define NEOPIXEL_PIN  15
#define NUM_LEDS      50
#define I2C_SDA_PIN    4
#define I2C_SCL_PIN    5
#define I2C_CLOCK_HZ   100000
#define I2C_PORT      i2c0

// ── Topology ───────────────────────────────────────
#define NUM_WORKERS         4
#define GRID_ROWS           8
#define GRID_COLS           8
#define ANGLES_PER_WORKER  16
static const uint8_t WORKER_ADDR[NUM_WORKERS] = {0x10, 0x11, 0x12, 0x13};

// ── Network ports ──────────────────────────────────
#define HTTP_PORT       80
#define WS_PORT         81
#define UDP_GRID_PORT   8888  // RX from camera
#define UDP_CTRL_PORT   8889  // TX to camera

// ── Camera grid packet ─────────────────────────────
#define PKT_GRID_MARKER  0xCC
#define PKT_GRID_VERSION 0x01
#define PKT_GRID_HEADER  5
#define PKT_GRID_SIZE    (PKT_GRID_HEADER + GRID_ROWS * GRID_COLS)  // 69

// ── Camera control packet ──────────────────────────
#define PKT_CTRL_MARKER  0xC1
#define PKT_CTRL_VERSION 0x01
#define PKT_CTRL_SIZE    3
#define CMD_SUB          0x01
#define CMD_UNSUB        0x00
#define SUB_INTERVAL_MS  1000  // re-send while subscribed
#define CAM_TIMEOUT_MS   3000  // declare camera down after this

// ── WS markers ─────────────────────────────────────
#define WS_MARKER_GRID   0xFE

// ── Sweep ──────────────────────────────────────────
static const uint8_t SWEEP_ANGLES[] = {30, 60, 90, 120, 150, 90};
#define SWEEP_NUM_STEPS  (sizeof(SWEEP_ANGLES) / sizeof(SWEEP_ANGLES[0]))
#define SWEEP_DEFAULT_MS 200

// ── Misc timing ────────────────────────────────────
#define HEARTBEAT_LOG_MS  5000
#define LED_BLINK_MS      500
#define WORKER_RETRY_MS   2000
#define WORKER_FAIL_LIMIT 5
#define I2C_TIMEOUT_MS   100      // keep missing workers from starving WiFi/WS
#define WORKER_STARTUP_STAGGER_MS 250

// ── Peripherals ────────────────────────────────────
Adafruit_NeoPixel strip(NUM_LEDS, NEOPIXEL_PIN, NEO_GRB + NEO_KHZ800);
WebServer http(HTTP_PORT);
WebSocketsServer ws = WebSocketsServer(WS_PORT);
struct udp_pcb *grid_udp = NULL;
struct udp_pcb *ctrl_udp = NULL;

// ── UDP ring buffer (lwIP callback runs in IRQ context) ──
#define UDP_RING_SIZE 8
#define UDP_PKT_MAX   80   // 69 expected; small headroom
static uint8_t  udpRing[UDP_RING_SIZE][UDP_PKT_MAX];
static uint16_t udpRingLen[UDP_RING_SIZE];
static ip_addr_t udpRingFrom[UDP_RING_SIZE];
static volatile uint8_t udpRingHead = 0;
static volatile uint8_t udpRingTail = 0;

// ── State ──────────────────────────────────────────
static bool     cameraEnabled = false;
static bool     sweepRunning  = false;
static uint8_t  sweepCol = 0, sweepRow = 0, sweepStep = 0;
static uint16_t sweepDelayMs    = SWEEP_DEFAULT_MS;
static unsigned long sweepLastStepAt = 0;

static uint8_t  currentGrid[GRID_ROWS][GRID_COLS];
static bool     workerAlive[NUM_WORKERS] = {false};
static uint8_t  workerFailCount[NUM_WORKERS] = {0};
static unsigned long workerNextRetryAt[NUM_WORKERS] = {0};

static ip_addr_t cameraIP;
static bool      cameraIPKnown = false;
static uint32_t  cameraFramesIn = 0;
static uint8_t   cameraLastFid  = 0;
static unsigned long cameraLastFrameAt = 0;
static unsigned long lastSubAt = 0;
static unsigned long lastHeartbeatLog = 0;

// ═══════════════════════════════════════════════════
// LED — solid color for connection state + heartbeat blink
// ═══════════════════════════════════════════════════
static uint8_t ledR = 128, ledG = 0, ledB = 128;  // boot purple

static void ledSetSolid(uint8_t r, uint8_t g, uint8_t b) {
  ledR = r; ledG = g; ledB = b;
  strip.fill(strip.Color(r, g, b));
  strip.show();
}

static void ledHeartbeat() {
  static unsigned long lastBlink = 0;
  static bool dim = false;
  unsigned long now = millis();
  if (now - lastBlink < LED_BLINK_MS) return;
  lastBlink = now;
  dim = !dim;
  uint8_t scale = dim ? 40 : 255;
  strip.fill(strip.Color(
      (uint16_t)ledR * scale / 255,
      (uint16_t)ledG * scale / 255,
      (uint16_t)ledB * scale / 255));
  strip.show();
}

static void ledRefreshState() {
  int clients = ws.connectedClients();
  if (sweepRunning)        ledSetSolid(0, 80, 200);   // blue: sweep
  else if (cameraEnabled)  ledSetSolid(0, 200, 0);    // green: live mirror
  else if (clients > 0)    ledSetSolid(0, 200, 200);  // cyan: client connected
  else                     ledSetSolid(160, 120, 0);  // amber: AP idle
}

// ═══════════════════════════════════════════════════
// I2C
// ═══════════════════════════════════════════════════
static void buildWorkerPayload(const uint8_t g[GRID_ROWS][GRID_COLS],
                               int w,
                               uint8_t out[ANGLES_PER_WORKER]) {
  int colA = w * 2, colB = w * 2 + 1;
  for (int r = 0; r < GRID_ROWS; r++) {
    out[r]     = g[r][colA];
    out[8 + r] = g[r][colB];
  }
}

static bool sendAnglesToWorker(int w,
                               const uint8_t a[ANGLES_PER_WORKER],
                               const char *tag) {
  // Snapshot abort source pre/post so we can prove WHY each NACK happened
  // (7-bit-addr-noack vs 10-bit-addr-noack vs txdata-noack vs ...).
  int written = i2c_write_timeout_us(I2C_PORT, WORKER_ADDR[w],
                                     a, ANGLES_PER_WORKER, false,
                                     I2C_TIMEOUT_MS * 1000);
  bool ok = (written == ANGLES_PER_WORKER);
  uint32_t abrt = i2c_get_hw(I2C_PORT)->tx_abrt_source;
  uint32_t con  = i2c_get_hw(I2C_PORT)->con;
  uint32_t tar  = i2c_get_hw(I2C_PORT)->tar;
  if (tag) {
    Serial.printf("[I2C] TX %-8s worker %d (0x%02X) len=%d wrote=%d %s "
                  "abrt=0x%08x tar=0x%03x con=0x%08x\n",
                  tag, w, WORKER_ADDR[w], ANGLES_PER_WORKER, written,
                  ok ? "OK" : "FAIL", abrt, tar, con);
  } else if (!ok) {
    Serial.printf("[I2C] TX dispatch worker %d (0x%02X) wrote=%d FAIL "
                  "abrt=0x%08x\n",
                  w, WORKER_ADDR[w], written, abrt);
  }
  if (ok) {
    workerFailCount[w] = 0;
    if (!workerAlive[w]) {
      Serial.printf("[I2C] Worker %d (0x%02X) ONLINE\n", w, WORKER_ADDR[w]);
      workerAlive[w] = true;
    }
  } else {
    if (workerFailCount[w] < 255) workerFailCount[w]++;
    if (workerAlive[w] && workerFailCount[w] >= WORKER_FAIL_LIMIT) {
      Serial.printf("[I2C] Worker %d (0x%02X) OFFLINE (errs=%u)\n",
                    w, WORKER_ADDR[w], workerFailCount[w]);
      workerAlive[w] = false;
      workerNextRetryAt[w] = millis() + WORKER_RETRY_MS;
    }
  }
  return ok;
}

// Single 0-byte write per address — fastest reliable presence probe.
// Returns true if the slave ACK'd its address byte.
static bool probeWorker(int w) {
  uint8_t dummy = 0;
  int wrote = i2c_write_timeout_us(I2C_PORT, WORKER_ADDR[w],
                                   &dummy, 0, false,
                                   I2C_TIMEOUT_MS * 1000);
  bool ack = (wrote >= 0);
  Serial.printf("[I2C] Probe 0x%02X (worker %d) -> %s (wrote=%d)\n",
                WORKER_ADDR[w], w, ack ? "ACK" : "NACK", wrote);
  return ack;
}

static void scanWorkers() {
  Serial.println("[I2C] Scanning workers...");
  for (int i = 0; i < NUM_WORKERS; i++) {
    uint8_t neutral[ANGLES_PER_WORKER];
    memset(neutral, 90, sizeof(neutral));
    workerFailCount[i] = 0;
    workerAlive[i] = false;          // force the print on first success
    bool ok = sendAnglesToWorker(i, neutral, "scan");
    Serial.printf("  Worker %d (0x%02X): %s\n",
                  i, WORKER_ADDR[i], ok ? "OK" : "MISSING");
  }
}

static void setGridNeutralLocal() {
  memset(currentGrid, 90, sizeof(currentGrid));
}

static void scheduleWorkerStartupSync() {
  unsigned long now = millis();
  for (int i = 0; i < NUM_WORKERS; i++) {
    workerAlive[i] = false;
    workerFailCount[i] = 0;
    workerNextRetryAt[i] = now + (unsigned long)i * WORKER_STARTUP_STAGGER_MS;
  }
  Serial.println("[I2C] Worker sync scheduled after network startup");
}

static void retryOfflineWorkers() {
  // Touch AT MOST one worker per loop iteration: if none of them are
  // wired up, four back-to-back I2C timeouts (~80 ms) would stall the
  // WiFi/HTTP/WS stack and the UI never finishes loading.
  static int rrIndex = 0;
  unsigned long now = millis();
  for (int n = 0; n < NUM_WORKERS; n++) {
    int i = (rrIndex + n) % NUM_WORKERS;
    if (workerAlive[i] || now < workerNextRetryAt[i]) continue;
    workerNextRetryAt[i] = now + WORKER_RETRY_MS;
    uint8_t buf[ANGLES_PER_WORKER];
    buildWorkerPayload(currentGrid, i, buf);
    sendAnglesToWorker(i, buf, "retry");
    rrIndex = (i + 1) % NUM_WORKERS;
    return;   // one per tick is plenty
  }
}

static void dispatchGrid(const uint8_t g[GRID_ROWS][GRID_COLS]) {
  bool triedOffline = false;
  unsigned long now = millis();
  for (int w = 0; w < NUM_WORKERS; w++) {
    uint8_t buf[ANGLES_PER_WORKER];
    buildWorkerPayload(g, w, buf);

    if (workerAlive[w]) {
      sendAnglesToWorker(w, buf, NULL);
      continue;
    }

    // Let a newly connected/offline board receive the current grid without
    // allowing four missing workers to stall the UI path on every frame.
    if (triedOffline || now < workerNextRetryAt[w]) continue;
    workerNextRetryAt[w] = now + WORKER_RETRY_MS;
    sendAnglesToWorker(w, buf, "dispatch");
    triedOffline = true;
  }
}

static void broadcastGrid() {
  if (ws.connectedClients() == 0) return;
  uint8_t msg[1 + GRID_ROWS * GRID_COLS];
  msg[0] = WS_MARKER_GRID;
  for (int r = 0; r < GRID_ROWS; r++) {
    for (int c = 0; c < GRID_COLS; c++) {
      msg[1 + r * GRID_COLS + c] = currentGrid[r][c];
    }
  }
  ws.broadcastBIN(msg, sizeof(msg));
}

static void applyGrid(const uint8_t g[GRID_ROWS][GRID_COLS]) {
  if (memcmp(currentGrid, g, sizeof(currentGrid)) == 0) return;
  memcpy(currentGrid, g, sizeof(currentGrid));
  dispatchGrid(currentGrid);
  broadcastGrid();
}

static void resetGridToNeutral() {
  uint8_t blank[GRID_ROWS][GRID_COLS];
  memset(blank, 90, sizeof(blank));
  memset(currentGrid, 0xFF, sizeof(currentGrid));   // force diff
  applyGrid(blank);
  Serial.println("[GRID] Reset to 90° (neutral)");
}

// ═══════════════════════════════════════════════════
// Sweep — column-major, 30..150..90 cycle on each cell
// ═══════════════════════════════════════════════════
static void sweepReset() {
  sweepCol = sweepRow = sweepStep = 0;
  sweepLastStepAt = 0;
}

static void sweepTick() {
  if (!sweepRunning) return;
  unsigned long now = millis();
  if (now - sweepLastStepAt < sweepDelayMs) return;
  sweepLastStepAt = now;

  uint8_t next[GRID_ROWS][GRID_COLS];
  memset(next, 90, sizeof(next));
  next[sweepRow][sweepCol] = SWEEP_ANGLES[sweepStep];
  applyGrid(next);

  if (++sweepStep < SWEEP_NUM_STEPS) return;
  sweepStep = 0;
  if (++sweepRow < GRID_ROWS) return;
  sweepRow = 0;
  if (++sweepCol < GRID_COLS) return;

  // Sweep complete
  sweepCol = 0;
  sweepRunning = false;
  Serial.println("[SWEEP] Complete, all servos returned to 90°");
  resetGridToNeutral();
  ledRefreshState();
  ws.broadcastTXT("sweep:done");
}

// ═══════════════════════════════════════════════════
// UDP — receive 69-byte camera grid packets, send SUB/UNSUB
// ═══════════════════════════════════════════════════
static void udpRecvCallback(void *arg, struct udp_pcb *pcb,
                             struct pbuf *p, const ip_addr_t *addr,
                             u16_t port) {
  (void)arg; (void)pcb; (void)port;
  if (!p) return;
  uint8_t next = (udpRingHead + 1) % UDP_RING_SIZE;
  if (next != udpRingTail && p->tot_len <= UDP_PKT_MAX) {
    pbuf_copy_partial(p, udpRing[udpRingHead], p->tot_len, 0);
    udpRingLen[udpRingHead]  = p->tot_len;
    udpRingFrom[udpRingHead] = *addr;
    udpRingHead = next;
  }
  pbuf_free(p);
}

static void sendSubscribe(bool on) {
  if (!ctrl_udp) return;
  // Without a known camera IP we have nothing to talk to yet (the camera
  // will send its first packet once it boots; we'll learn its IP then
  // and the next 1 Hz tick will reach it).
  if (!cameraIPKnown) return;

  struct pbuf *p = pbuf_alloc(PBUF_TRANSPORT, PKT_CTRL_SIZE, PBUF_RAM);
  if (!p) return;
  uint8_t *b = (uint8_t *)p->payload;
  b[0] = PKT_CTRL_MARKER;
  b[1] = PKT_CTRL_VERSION;
  b[2] = on ? CMD_SUB : CMD_UNSUB;
  udp_sendto(ctrl_udp, p, &cameraIP, UDP_CTRL_PORT);
  pbuf_free(p);
}

static void subscribeTick() {
  if (!cameraEnabled) return;
  unsigned long now = millis();
  if (now - lastSubAt < SUB_INTERVAL_MS) return;
  lastSubAt = now;
  sendSubscribe(true);
}

static void pollUDP() {
  while (udpRingTail != udpRingHead) {
    uint16_t sz   = udpRingLen[udpRingTail];
    uint8_t *pkt  = udpRing[udpRingTail];
    ip_addr_t fr  = udpRingFrom[udpRingTail];
    udpRingTail = (udpRingTail + 1) % UDP_RING_SIZE;

    if (sz != PKT_GRID_SIZE) continue;
    if (pkt[0] != PKT_GRID_MARKER || pkt[1] != PKT_GRID_VERSION) continue;
    if (pkt[3] != GRID_ROWS || pkt[4] != GRID_COLS) continue;

    // Remember the camera's IP for the SUB control channel
    if (!cameraIPKnown || !ip_addr_cmp(&fr, &cameraIP)) {
      cameraIP = fr;
      cameraIPKnown = true;
      Serial.printf("[CAM] discovered camera at %s\n", ipaddr_ntoa(&cameraIP));
    }

    cameraFramesIn++;
    cameraLastFid     = pkt[2];
    cameraLastFrameAt = millis();

    if (!cameraEnabled || sweepRunning) continue;

    uint8_t g[GRID_ROWS][GRID_COLS];
    for (int r = 0; r < GRID_ROWS; r++) {
      for (int c = 0; c < GRID_COLS; c++) {
        g[r][c] = pkt[PKT_GRID_HEADER + r * GRID_COLS + c];
      }
    }
    applyGrid(g);
  }
}

// ═══════════════════════════════════════════════════
// WebSocket
// ═══════════════════════════════════════════════════
static const char *cameraStatusStr() {
  if (!cameraEnabled) return "off";
  if (!cameraIPKnown) return "subscribing";
  if (cameraLastFrameAt == 0) return "subscribing";
  if (millis() - cameraLastFrameAt > CAM_TIMEOUT_MS) return "timeout";
  return "streaming";
}

static void sendStatus(uint8_t client) {
  String s = "status:";
  s += "frames="  + String(cameraFramesIn);
  s += ",cam="    + String(cameraEnabled ? "on" : "off");
  s += ",camlink="; s += cameraStatusStr();
  s += ",sweep="  + String(sweepRunning ? "on" : "off");
  s += ",workers=";
  for (int i = 0; i < NUM_WORKERS; i++) s += workerAlive[i] ? "1" : "0";
  ws.sendTXT(client, s);
}

static void handleText(uint8_t client, const String &cmd) {
  if (cmd == "ping") {
    ws.sendTXT(client, "pong");
  } else if (cmd == "status") {
    sendStatus(client);
  } else if (cmd == "reset") {
    cameraEnabled = false;
    sweepRunning  = false;
    sendSubscribe(false);
    resetGridToNeutral();
    ledRefreshState();
    ws.sendTXT(client, "ok:reset");
  } else if (cmd == "scan") {
    scanWorkers();
    ws.sendTXT(client, "ok:scan");
  } else if (cmd == "cam:on") {
    cameraEnabled = true;
    sweepRunning  = false;
    lastSubAt = 0;             // send a SUB immediately on next tick
    sendSubscribe(true);       // and try right now if IP is known
    ledRefreshState();
    Serial.println("[CAM] Mirror ENABLED");
    ws.sendTXT(client, "ok:cam:on");
  } else if (cmd == "cam:off") {
    cameraEnabled = false;
    sendSubscribe(false);
    resetGridToNeutral();
    ledRefreshState();
    Serial.println("[CAM] Mirror DISABLED");
    ws.sendTXT(client, "ok:cam:off");
  } else if (cmd == "sweep:start") {
    sweepRunning  = true;
    cameraEnabled = false;
    sendSubscribe(false);
    sweepReset();
    resetGridToNeutral();
    ledRefreshState();
    Serial.println("[SWEEP] Started");
    ws.sendTXT(client, "ok:sweep:start");
  } else if (cmd == "sweep:stop") {
    sweepRunning = false;
    resetGridToNeutral();
    ledRefreshState();
    Serial.println("[SWEEP] Stopped");
    ws.sendTXT(client, "ok:sweep:stop");
  } else if (cmd.startsWith("sweep:speed:")) {
    int v = cmd.substring(12).toInt();
    if (v >= 20 && v <= 2000) {
      sweepDelayMs = (uint16_t)v;
      ws.sendTXT(client, ("ok:sweep:speed:" + String(v)).c_str());
    } else {
      ws.sendTXT(client, "err:sweep:speed");
    }
  } else {
    ws.sendTXT(client, "err:unknown");
  }
}

static void onWsEvent(uint8_t client, WStype_t t, uint8_t *pl, size_t len) {
  switch (t) {
    case WStype_CONNECTED: {
      IPAddress ip = ws.remoteIP(client);
      Serial.printf("[WS] +client %u from %d.%d.%d.%d\n",
                    client, ip[0], ip[1], ip[2], ip[3]);
      ledRefreshState();
      uint8_t msg[1 + GRID_ROWS * GRID_COLS];
      msg[0] = WS_MARKER_GRID;
      for (int r = 0; r < GRID_ROWS; r++)
        for (int c = 0; c < GRID_COLS; c++)
          msg[1 + r * GRID_COLS + c] = currentGrid[r][c];
      ws.sendBIN(client, msg, sizeof(msg));
      sendStatus(client);
      break;
    }
    case WStype_DISCONNECTED:
      Serial.printf("[WS] -client %u\n", client);
      ledRefreshState();
      break;
    case WStype_TEXT: {
      if (len == 0) break;
      String cmd = String((char *)pl).substring(0, len);
      cmd.trim();
      handleText(client, cmd);
      break;
    }
    case WStype_BIN:
      // 65-byte grid push from UI (Patterns tab)
      if (len == 1 + GRID_ROWS * GRID_COLS && pl[0] == WS_MARKER_GRID) {
        // UI grid implicitly disables the camera mirror so the patterns
        // aren't immediately overwritten by the next frame.
        if (cameraEnabled) {
          cameraEnabled = false;
          sendSubscribe(false);
          ledRefreshState();
        }
        sweepRunning = false;
        uint8_t g[GRID_ROWS][GRID_COLS];
        for (int r = 0; r < GRID_ROWS; r++)
          for (int c = 0; c < GRID_COLS; c++)
            g[r][c] = pl[1 + r * GRID_COLS + c];
        applyGrid(g);
      }
      break;
    default: break;
  }
}

// ═══════════════════════════════════════════════════
// HTTP
// ═══════════════════════════════════════════════════
static unsigned long httpRequests = 0;

static void handleRoot() {
  httpRequests++;
  IPAddress ip = http.client().remoteIP();
  Serial.printf("[HTTP] / from %u.%u.%u.%u (req #%lu)\n",
                ip[0], ip[1], ip[2], ip[3], httpRequests);
  http.sendHeader("Connection", "close");
  http.send(200, "text/html", INDEX_HTML);
}

static void handleNotFound() {
  IPAddress ip = http.client().remoteIP();
  Serial.printf("[HTTP] 404 %s from %u.%u.%u.%u -> redirect /\n",
                http.uri().c_str(), ip[0], ip[1], ip[2], ip[3]);
  http.sendHeader("Location", "/", true);
  http.sendHeader("Connection", "close");
  http.send(302, "text/plain", "");
}

// ═══════════════════════════════════════════════════
// Heartbeat log
// ═══════════════════════════════════════════════════
// Read SDA/SCL live (without disturbing the I2C peripheral). When the
// pins are configured as I2C, gpio_get still reflects the actual line
// level, so a stuck-low bus is visible right here in the heartbeat.
static void heartbeatLog() {
  if (millis() - lastHeartbeatLog < HEARTBEAT_LOG_MS) return;
  lastHeartbeatLog = millis();
  int sda = gpio_get(I2C_SDA_PIN);
  int scl = gpio_get(I2C_SCL_PIN);
  Serial.printf("[STATUS] up=%lus cam=%s(%s) sweep=%s frames=%u "
                "ws=%d workers=%c%c%c%c bus=SDA%d/SCL%d\n",
                millis() / 1000,
                cameraEnabled ? "on" : "off",
                cameraStatusStr(),
                sweepRunning ? "on" : "off",
                cameraFramesIn,
                ws.connectedClients(),
                workerAlive[0] ? '1' : '0',
                workerAlive[1] ? '1' : '0',
                workerAlive[2] ? '1' : '0',
                workerAlive[3] ? '1' : '0',
                sda, scl);
}

// ═══════════════════════════════════════════════════
// Setup / Loop
// ═══════════════════════════════════════════════════
void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 1500) delay(10);

  Serial.println("\n=== Wooden Mirror Controller (Pico W) ===");

  strip.begin();
  strip.setBrightness(60);
  ledSetSolid(128, 0, 128);

  // Make the first observable system behavior be a visible AP. The
  // 8x8 UI starts neutral from local state; worker sync happens later
  // in loop(), one worker at a time, after networking is serviceable.
  setGridNeutralLocal();

  // ── AP. Use library defaults (192.168.4.1) so we don't risk
  //    breaking SoftAP DHCP with a softAPConfig() call.
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASS);
  delay(200);
  Serial.printf("[AP] SSID=%s IP=%s\n",
                AP_SSID, WiFi.softAPIP().toString().c_str());

  http.on("/", handleRoot);
  http.on("/favicon.ico", []() {
    http.sendHeader("Connection", "close");
    http.send(204, "text/plain", "");
  });
  http.onNotFound(handleNotFound);
  http.begin();
  Serial.printf("[HTTP] :%d (UI %u bytes)\n",
                HTTP_PORT, (unsigned)(sizeof(INDEX_HTML) - 1));

  ws.begin();
  ws.onEvent(onWsEvent);
  Serial.printf("[WS] :%d\n", WS_PORT);

  grid_udp = udp_new();
  if (grid_udp) {
    udp_recv(grid_udp, udpRecvCallback, NULL);
    err_t err = udp_bind(grid_udp, IP_ADDR_ANY, UDP_GRID_PORT);
    Serial.printf("[UDP] grid :%d %s\n",
                  UDP_GRID_PORT, err == ERR_OK ? "OK" : "FAIL");
  }
  ctrl_udp = udp_new();
  if (ctrl_udp) {
    Serial.printf("[UDP] ctrl tx -> :%d\n", UDP_CTRL_PORT);
  }

  // ── I2C comes AFTER AP/HTTP/WS are already alive. Missing workers
  //    must never prevent the AP from appearing.

  // Sniff the bus as plain GPIO inputs first. With internal pull-ups
  // both lines must read 1 on an idle bus. SDA=0 or SCL=0 here means
  // a wire is shorted to GND or a slave is misbehaving, NOT that there
  // are no slaves on the bus — that is a wholly separate diagnostic.
  gpio_init(I2C_SDA_PIN);
  gpio_init(I2C_SCL_PIN);
  gpio_set_dir(I2C_SDA_PIN, GPIO_IN);
  gpio_set_dir(I2C_SCL_PIN, GPIO_IN);
  gpio_pull_up(I2C_SDA_PIN);
  gpio_pull_up(I2C_SCL_PIN);
  delay(5);
  Serial.printf("[I2C] BUS LEVELS at boot: SDA=%d SCL=%d (both should be 1)\n",
                gpio_get(I2C_SDA_PIN), gpio_get(I2C_SCL_PIN));

  i2c_init(I2C_PORT, I2C_CLOCK_HZ);
  gpio_set_function(I2C_SDA_PIN, GPIO_FUNC_I2C);
  gpio_set_function(I2C_SCL_PIN, GPIO_FUNC_I2C);
  gpio_pull_up(I2C_SDA_PIN);
  gpio_pull_up(I2C_SCL_PIN);
  Serial.printf("[I2C] SDK %d Hz on SDA=%d SCL=%d (timeout=%ums)\n",
                I2C_CLOCK_HZ, I2C_SDA_PIN, I2C_SCL_PIN, I2C_TIMEOUT_MS);

  // Probe every worker address once at boot so the operator can tell
  // immediately, with one line of serial output, whether the bus has
  // any slaves on it at all.
  for (int i = 0; i < NUM_WORKERS; i++) probeWorker(i);

  scheduleWorkerStartupSync();

  ledRefreshState();
  Serial.println("[READY] Camera mirror is OFF. Toggle from the UI.");
  Serial.printf("[READY] Open http://%s/ on a device joined to '%s'\n",
                WiFi.softAPIP().toString().c_str(), AP_SSID);
}

void loop() {
  // Service the network unconditionally and FIRST. If we don't call
  // ws.loop() often enough, browsers fire onclose and the UI shows
  // "disconnected".
  http.handleClient();
  ws.loop();
  pollUDP();

  ledHeartbeat();
  sweepTick();
  subscribeTick();
  retryOfflineWorkers();
  heartbeatLog();
}
