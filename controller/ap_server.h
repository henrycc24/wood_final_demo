// ap_server.h — soft-AP, embedded HTTP server, WebSocket on port 81.
#pragma once
#include <Arduino.h>

namespace ap_server {

void begin();
void loop();
size_t clientCount();

// Push a text frame to all connected WS clients.
void broadcast(const char* msg);

// Push the current grid as "grid:..." text.
void broadcastGrid();

// Build current status / workers / grid into the supplied buffer.
void buildStatusLine(char* out, size_t cap);
void buildWorkersLine(char* out, size_t cap);

// Run a text command exactly as if it had arrived over WebSocket. Replies
// are broadcast to all WS clients. Used both by the WS handler and by the
// USB serial console.
void executeText(const String& cmd);

// Apply a 65-byte binary grid frame (0xFE + 64 angle indices).
bool executeBinary(const uint8_t* data, size_t len);

}
