// http_server.h — minimal lwIP TCP server serving snapshot, stream, info.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

void http_server_start(uint16_t port);

// Provide the latest 96x96 grayscale frame to the server. Pointer must remain
// valid until the next call. The server copies bytes out as needed.
void http_server_publish_frame(const uint8_t *pixels, int w, int h);

// Returns true if at least one client is currently subscribed to /stream.
// The capture loop uses this to skip work while nobody is watching.
bool http_server_has_stream_clients(void);

// Total bytes pushed since boot (for diagnostics).
uint64_t http_server_bytes_sent(void);
uint32_t http_server_request_count(void);
