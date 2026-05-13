#include "ap_server.h"
#include "config.h"
#include "ui_assets.h"
#include "grid.h"
#include "i2c_master.h"
#include "patterns.h"
#include "led.h"

#include <WiFi.h>
#include <WebServer.h>
#include <WebSocketsServer.h>
#include <HTTPClient.h>
#include "pico/cyw43_arch.h"

namespace ap_server {

static WebServer        http(HTTP_PORT);
// WebSocket on the SAME port 80. The WebSocketsServer library can share port
// 80 by running on a separate internal port (81) that the JS connects to.
// However, the real fix for the captive-portal freeze is in the JS:
// HTTP-first, WS-optional. We keep WS on 81 internally but the JS now
// gracefully falls back if it can't reach port 81.
static WebSocketsServer ws(81);

// ───────── HTTP: serve embedded gzipped UI ─────────
static const UiAsset* findAsset(const String& path) {
  for (size_t i = 0; i < UI_ASSETS_COUNT; i++) {
    if (path == UI_ASSETS[i].path) return &UI_ASSETS[i];
  }
  return nullptr;
}

static void sendAsset(const UiAsset* a) {
  http.sendHeader("Content-Encoding", "gzip");
  http.sendHeader("Cache-Control", "max-age=3600");
  http.send_P(200, a->content_type, (const char*)a->data, a->len);
}

static void handleNotFound() {
  String p = http.uri();
  const UiAsset* a = findAsset(p);
  if (a) { sendAsset(a); return; }
  http.send(404, "text/plain", "Not found");
}

static void handleStatus() {
  // Build status + grid in one JSON payload so the HTTP-polling fallback
  // (used when WebSocket can't connect — e.g. on iOS captive portal browsers)
  // can render the grid without WS.
  char body[600];
  int n = snprintf(body, sizeof(body),
    "{\"frames\":%lu,\"fails\":%lu,\"clients\":%u,\"workers\":[%d,%d,%d,%d],\"mode\":\"%s\",\"grid\":[",
    (unsigned long)i2cm::framesSent(),
    (unsigned long)i2cm::framesFailed(),
    ws.connectedClients(),
    i2cm::isAlive(0), i2cm::isAlive(1), i2cm::isAlive(2), i2cm::isAlive(3),
    patterns::modeName());
  for (uint8_t r = 0; r < GRID_ROWS && n < (int)sizeof(body) - 8; r++) {
    n += snprintf(body + n, sizeof(body) - n, "%s[", r ? "," : "");
    for (uint8_t c = 0; c < GRID_COLS; c++) {
      n += snprintf(body + n, sizeof(body) - n, "%s%u", c ? "," : "", grid::get(r, c));
    }
    n += snprintf(body + n, sizeof(body) - n, "]");
  }
  snprintf(body + n, sizeof(body) - n, "]}");
  http.sendHeader("Cache-Control", "no-store");
  http.sendHeader("Access-Control-Allow-Origin", "*");
  http.send(200, "application/json", body);
}

// /api/cmd?c=...  — HTTP fallback for the WS text channel. Runs the same
// dispatcher so all UI features (set, fill, default, pattern, sweep, blink,
// scan, status) work even when WS isn't reachable.
static void handleCmd() {
  if (!http.hasArg("c")) {
    http.send(400, "text/plain", "missing ?c=...");
    return;
  }
  String cmd = http.arg("c");
  ap_server::executeText(cmd);
  http.sendHeader("Access-Control-Allow-Origin", "*");
  http.send(200, "text/plain", "ok");
}

// ───────── Camera HTTP proxy (browser → controller AP → camera STA) ─────────
// Many phones / soft-AP setups block direct STA↔STA traffic. The UI always
// talks to the controller origin; the Pico W fetches BMP/JSON from the camera.

static bool camIpv4Ok(const char* ip) {
  int a, b, c, d;
  if (sscanf(ip, "%d.%d.%d.%d", &a, &b, &c, &d) != 4) return false;
  if (a < 0 || a > 255 || b < 0 || b > 255 || c < 0 || c > 255 || d < 0 || d > 255) return false;
  if (a == 0) return false;
  return true;
}

static void camParseHostArg(const String& arg, String& outIp, uint16_t& outPort) {
  int colon = arg.indexOf(':');
  if (colon < 0) {
    outIp = arg;
    outPort = 80;
    return;
  }
  outIp = arg.substring(0, colon);
  outIp.trim();
  long p = arg.substring(colon + 1).toInt();
  if (p < 1 || p > 65535) p = 80;
  outPort = (uint16_t)p;
}

static void handleCamInfoProxy() {
  if (!http.hasArg("ip")) {
    http.send(400, "text/plain", "missing ?ip=");
    return;
  }
  String hostArg = http.arg("ip");
  hostArg.trim();
  String ip;
  uint16_t port;
  camParseHostArg(hostArg, ip, port);
  if (!camIpv4Ok(ip.c_str())) {
    http.send(400, "text/plain", "bad ip");
    return;
  }

  HTTPClient cli;
  cli.setTimeout(8000);
  String url = String("http://") + ip + ":" + port + "/info";
  if (!cli.begin(url)) {
    Serial.printf("[CAM-PROXY] info begin fail %s\n", url.c_str());
    http.send(502, "text/plain", "camera unreachable");
    return;
  }
  int code = cli.GET();
  String body = cli.getString();
  cli.end();
  if (code != 200) {
    Serial.printf("[CAM-PROXY] info GET %s -> %d len=%u\n", url.c_str(), code, (unsigned)body.length());
    http.send(502, "text/plain", "camera http error");
    return;
  }
  http.sendHeader("Cache-Control", "no-store");
  http.sendHeader("Access-Control-Allow-Origin", "*");
  http.send(200, "application/json", body);
}

static void handleCamSnapshotProxy() {
  if (!http.hasArg("ip")) {
    http.send(400, "text/plain", "missing ?ip=");
    return;
  }
  String hostArg = http.arg("ip");
  hostArg.trim();
  String ip;
  uint16_t port;
  camParseHostArg(hostArg, ip, port);
  if (!camIpv4Ok(ip.c_str())) {
    http.send(400, "text/plain", "bad ip");
    return;
  }

  HTTPClient cli;
  cli.setTimeout(12000);
  String url = String("http://") + ip + ":" + port + "/snapshot";
  if (!cli.begin(url)) {
    Serial.printf("[CAM-PROXY] snapshot begin fail %s\n", url.c_str());
    http.send(502, "text/plain", "camera unreachable");
    return;
  }
  int code = cli.GET();
  String body = cli.getString();
  cli.end();
  if (code != 200) {
    Serial.printf("[CAM-PROXY] snapshot GET %s -> %d len=%u\n", url.c_str(), code, (unsigned)body.length());
    http.send(502, "text/plain", "camera http error");
    return;
  }
  if (body.length() < 200) {
    Serial.printf("[CAM-PROXY] snapshot too short %u\n", (unsigned)body.length());
    http.send(502, "text/plain", "short snapshot");
    return;
  }
  if (body.charAt(0) != 'B' || body.charAt(1) != 'M') {
    http.send(502, "text/plain", "not a BMP");
    return;
  }
  http.sendHeader("Cache-Control", "no-store");
  http.sendHeader("Access-Control-Allow-Origin", "*");
  http.send(200, "image/bmp", body);
  Serial.printf("[CAM-PROXY] snapshot ok %u bytes <- %s\n", (unsigned)body.length(), url.c_str());
}

// ───────── WS: handle text + binary commands ─────────
void buildStatusLine(char* out, size_t cap) {
  snprintf(out, cap,
    "status:frames=%lu,fails=%lu,mode=%s,speed=%u,clients=%u",
    (unsigned long)i2cm::framesSent(),
    (unsigned long)i2cm::framesFailed(),
    patterns::modeName(),
    (unsigned)patterns::speed(),
    ws.connectedClients());
}
void buildWorkersLine(char* out, size_t cap) {
  snprintf(out, cap, "workers:0=%d,1=%d,2=%d,3=%d",
           i2cm::isAlive(0), i2cm::isAlive(1), i2cm::isAlive(2), i2cm::isAlive(3));
}

static void sendStatusTo(uint8_t clientNum) {
  char buf[256]; buildStatusLine(buf, sizeof(buf)); ws.sendTXT(clientNum, buf);
  char wbuf[64]; buildWorkersLine(wbuf, sizeof(wbuf)); ws.sendTXT(clientNum, wbuf);
}

static void sendGridTo(uint8_t clientNum) {
  char buf[400];
  grid::serialize(buf, sizeof(buf));
  ws.sendTXT(clientNum, buf);
}

void broadcastGrid() {
  char buf[400];
  grid::serialize(buf, sizeof(buf));
  ws.broadcastTXT(buf);
  // Also echo to USB serial so the bridge / sniffer sees grid changes.
  Serial.println(buf);
}

void broadcast(const char* msg) {
  ws.broadcastTXT(msg);
  Serial.printf("[BROADCAST] %s\n", msg);
}

// Run a text command. Replies are broadcast to all WS clients (and echoed on
// USB serial), so the same code path works whether the command came from a
// WS client or from the USB console.
void executeText(const String& cmd) {
  if (cmd.length() == 0) return;
  Serial.printf("[CMD] %s\n", cmd.c_str());
  if (cmd == "ping") { broadcast("pong"); return; }
  if (cmd == "status") {
    char buf[256]; buildStatusLine(buf, sizeof(buf)); broadcast(buf);
    char wbuf[64]; buildWorkersLine(wbuf, sizeof(wbuf)); broadcast(wbuf);
    return;
  }
  if (cmd == "scan") {
    i2cm::scanAll();
    char buf[256]; buildStatusLine(buf, sizeof(buf)); broadcast(buf);
    char wbuf[64]; buildWorkersLine(wbuf, sizeof(wbuf)); broadcast(wbuf);
    return;
  }
  if (cmd == "default") {
    patterns::setMode(patterns::MODE_NONE);
    grid::fill(ANGLE_DEFAULT);
    i2cm::syncAll(true);
    broadcastGrid();
    return;
  }
  if (cmd.startsWith("fill ")) {
    int v = cmd.substring(5).toInt();
    if (v < 0) v = 0;
    if (v >= ANGLE_LEVELS) v = ANGLE_LEVELS - 1;
    patterns::setMode(patterns::MODE_NONE);
    grid::fill((uint8_t)v);
    i2cm::syncAll(true);
    broadcastGrid();
    return;
  }
  if (cmd.startsWith("set ")) {
    int r, c, a;
    if (sscanf(cmd.c_str(), "set %d %d %d", &r, &c, &a) == 3) {
      if (r >= 0 && r < GRID_ROWS && c >= 0 && c < GRID_COLS && a >= 0 && a < ANGLE_LEVELS) {
        patterns::setMode(patterns::MODE_NONE);
        bool changed = grid::set((uint8_t)r, (uint8_t)c, (uint8_t)a);
        if (changed) {
          uint8_t workerId = c / COLS_PER_WORKER;
          uint8_t colInWorker = c % COLS_PER_WORKER;
          i2cm::sendOne(workerId, colInWorker, (uint8_t)r, (uint8_t)a);
        }
        broadcastGrid();
        return;
      }
    }
    broadcast("err:bad set");
    return;
  }
  if (cmd.startsWith("speed ")) {
    int s = cmd.substring(6).toInt();
    patterns::setSpeed((uint16_t)s);
    return;
  }
  if (cmd.startsWith("pattern ")) {
    String name = cmd.substring(8); name.trim();
    if      (name == "wave")      patterns::setMode(patterns::MODE_WAVE);
    else if (name == "gradient")  patterns::setMode(patterns::MODE_GRADIENT);
    else if (name == "gradwave")  patterns::setMode(patterns::MODE_GRADIENT_WAVE);
    else if (name == "ripple")   patterns::setMode(patterns::MODE_RIPPLE);
    else if (name == "checker")      patterns::setMode(patterns::MODE_CHECKER);
    else if (name == "march")        patterns::setMode(patterns::MODE_MARCH);
    else if (name == "march-row")    patterns::setMode(patterns::MODE_MARCH_ROW);
    else if (name == "march-diag")   patterns::setMode(patterns::MODE_MARCH_DIAG);
    else if (name == "stop")         patterns::setMode(patterns::MODE_NONE);
    else { broadcast("err:unknown pattern"); return; }
    return;
  }
  if (cmd.startsWith("sweep ")) {
    String s = cmd.substring(6); s.trim();
    if (s == "on")  patterns::setMode(patterns::MODE_SWEEP);
    else            patterns::setMode(patterns::MODE_NONE);
    return;
  }
  if (cmd.startsWith("blink ")) {
    int ms = cmd.substring(6).toInt();
    if (ms < 20) ms = 20;
    if (ms > 5000) ms = 5000;
    i2cm::blinkAll((uint16_t)ms);
    return;
  }
  broadcast("err:unknown");
}

bool executeBinary(const uint8_t* payload, size_t length) {
  if (length != 65 || payload[0] != 0xFE) return false;
  patterns::setMode(patterns::MODE_NONE);
  grid::loadFromFlat(payload + 1);
  i2cm::syncAll();
  broadcastGrid();
  return true;
}

static void onWsEvent(uint8_t clientNum, WStype_t type, uint8_t* payload, size_t length) {
  switch (type) {
    case WStype_CONNECTED: {
      IPAddress ip = ws.remoteIP(clientNum);
      Serial.printf("[WS] +client %u from %d.%d.%d.%d\n", clientNum, ip[0], ip[1], ip[2], ip[3]);
      // Stop boot demo; mirror idle at neutral when a control client connects.
      patterns::setMode(patterns::MODE_NONE);
      grid::fill(ANGLE_DEFAULT);
      i2cm::syncAll(true);
      broadcastGrid();
      sendGridTo(clientNum);
      sendStatusTo(clientNum);
      break;
    }
    case WStype_DISCONNECTED:
      Serial.printf("[WS] -client %u\n", clientNum);
      break;
    case WStype_TEXT: {
      String s; s.reserve(length + 1);
      for (size_t i = 0; i < length; i++) s += (char)payload[i];
      s.trim();
      executeText(s);
      break;
    }
    case WStype_BIN:
      executeBinary(payload, length);
      break;
    default: break;
  }
}

// ───────── lifecycle ─────────
void begin() {
  WiFi.mode(WIFI_AP);
  // Drop any previous AP session (helps after reflash / soft reset when clients "stick").
  WiFi.softAPdisconnect(true);
  // Earle Philhower core: bool softAP(ssid, pass, channel, ssid_hidden, max_connection)
  bool ok = WiFi.softAP(AP_SSID, AP_PASSWORD, AP_CHANNEL, false, AP_MAX_CLIENTS);
  Serial.printf("[AP] softAP \"%s\"/\"%s\" -> %s\n", AP_SSID, AP_PASSWORD, ok ? "OK" : "FAIL");
  Serial.print("[AP] IP: ");
  Serial.println(WiFi.softAPIP());

  // Disable CYW43 power-management sleep — keeps the WiFi radio responsive
  // and prevents the page-load freeze that happens when the chip naps between
  // HTTP requests.
  cyw43_wifi_pm(&cyw43_state, CYW43_PERFORMANCE_PM);

  // serve every UI route explicitly + a catchall
  for (size_t i = 0; i < UI_ASSETS_COUNT; i++) {
    const UiAsset* a = &UI_ASSETS[i];
    http.on(a->path, HTTP_GET, [a]() { sendAsset(a); });
  }
  http.on("/api/status", HTTP_GET, handleStatus);
  http.on("/api/cmd", HTTP_GET, handleCmd);
  http.on("/api/cam/info", HTTP_GET, handleCamInfoProxy);
  http.on("/api/cam/snapshot", HTTP_GET, handleCamSnapshotProxy);
  http.onNotFound(handleNotFound);
  http.begin();

  ws.begin();
  ws.onEvent(onWsEvent);

  Serial.printf("[HTTP] http://%s:%d/  | [WS] ws://%s:81/\n",
                WiFi.softAPIP().toString().c_str(), HTTP_PORT,
                WiFi.softAPIP().toString().c_str());
}

void loop() {
  http.handleClient();
  ws.loop();
}

size_t clientCount() { return ws.connectedClients(); }

}  // namespace ap_server
