// http_server.c — tiny single-threaded HTTP server using lwIP raw TCP API.
//
// Routes:
//   GET /            -> short HTML index with <img src="/stream">
//   GET /info        -> JSON status
//   GET /snapshot    -> single 8-bpp grayscale BMP (96x96)
//   GET /stream      -> multipart/x-mixed-replace; boundary=mjpg with BMP frames
//                       (works in modern browsers; the UI uses an <img> tag)
//
// Each connection has its own state: response_t.

#include "http_server.h"
#include "bmp.h"
#include "lwip/tcp.h"
#include "lwip/pbuf.h"
#include "lwip/err.h"
#include "pico/cyw43_arch.h"
#include "pico/stdlib.h"
#include <stdio.h>
#include <string.h>

#define IMG_W 96
#define IMG_H 96
#define BMP_SIZE BMP_FILE_SIZE(IMG_W, IMG_H)

#define BOUNDARY "mjpg"
#define HEADER_BUF_MAX 256

typedef enum {
    KIND_404,
    KIND_INDEX,
    KIND_INFO,
    KIND_SNAPSHOT,
    KIND_STREAM,
} kind_t;

typedef struct {
    kind_t kind;
    bool   header_sent;
    bool   sending_frame;
    size_t bytes_left;          // bytes left in current chunk
    bool   stream_active;
    uint32_t last_frame_id;
    uint8_t bmp[BMP_SIZE];
    char header_buf[HEADER_BUF_MAX];
    size_t header_len;
    size_t header_off;
} response_t;

static const uint8_t *g_pixels = NULL;
static int g_w = 0, g_h = 0;
static uint32_t g_frame_id = 0;
static int g_stream_clients = 0;
static uint64_t g_bytes_sent = 0;
static uint32_t g_requests = 0;

void http_server_publish_frame(const uint8_t *pixels, int w, int h) {
    g_pixels = pixels;
    g_w = w; g_h = h;
    g_frame_id++;
}
bool http_server_has_stream_clients(void) { return g_stream_clients > 0; }
uint64_t http_server_bytes_sent(void)     { return g_bytes_sent; }
uint32_t http_server_request_count(void)  { return g_requests; }

static err_t close_conn(struct tcp_pcb *tpcb, response_t *r) {
    if (r) {
        if (r->stream_active) g_stream_clients--;
        free(r);
    }
    if (tpcb) {
        tcp_arg(tpcb, NULL);
        tcp_recv(tpcb, NULL);
        tcp_sent(tpcb, NULL);
        tcp_err(tpcb, NULL);
        tcp_poll(tpcb, NULL, 0);
        tcp_close(tpcb);
    }
    return ERR_OK;
}

static void encode_current_frame(response_t *r) {
    if (g_pixels) {
        bmp_encode_grayscale(r->bmp, g_pixels, g_w, g_h);
    } else {
        memset(r->bmp, 0, BMP_SIZE);
    }
    r->bytes_left = BMP_SIZE;
    r->sending_frame = true;
}

static err_t flush(struct tcp_pcb *tpcb, response_t *r);

static err_t on_sent(void *arg, struct tcp_pcb *tpcb, u16_t len) {
    response_t *r = (response_t *)arg;
    if (!r) return ERR_OK;
    g_bytes_sent += len;
    return flush(tpcb, r);
}

// Push as many bytes as the TCP send window allows, given the current state.
static err_t flush(struct tcp_pcb *tpcb, response_t *r) {
    while (1) {
        u16_t avail = tcp_sndbuf(tpcb);
        if (avail < 64) return ERR_OK;     // wait for ACKs

        // 1. Send the HTTP/multipart header chunk if not sent.
        if (r->header_len > r->header_off) {
            size_t want = r->header_len - r->header_off;
            if (want > avail) want = avail;
            err_t e = tcp_write(tpcb, r->header_buf + r->header_off, want, TCP_WRITE_FLAG_COPY);
            if (e == ERR_MEM) return ERR_OK;
            if (e != ERR_OK) return e;
            r->header_off += want;
            tcp_output(tpcb);
            continue;
        }

        // 2. If we are sending a frame, push frame bytes.
        if (r->sending_frame) {
            if (r->bytes_left == 0) {
                r->sending_frame = false;
                if (r->kind == KIND_SNAPSHOT || r->kind == KIND_INFO || r->kind == KIND_INDEX || r->kind == KIND_404) {
                    return close_conn(tpcb, r);
                }
                // For STREAM: enqueue the next part header (boundary) + new frame.
                snprintf(r->header_buf, HEADER_BUF_MAX,
                    "\r\n--" BOUNDARY "\r\nContent-Type: image/bmp\r\n"
                    "Access-Control-Allow-Origin: *\r\nContent-Length: %u\r\n\r\n",
                    (unsigned)BMP_SIZE);
                r->header_len = strlen(r->header_buf);
                r->header_off = 0;
                encode_current_frame(r);
                continue;
            }
            const uint8_t *src = r->bmp + (BMP_SIZE - r->bytes_left);
            u16_t want = (r->bytes_left > avail) ? avail : (u16_t)r->bytes_left;
            err_t e = tcp_write(tpcb, src, want, TCP_WRITE_FLAG_COPY);
            if (e == ERR_MEM) return ERR_OK;
            if (e != ERR_OK) return e;
            r->bytes_left -= want;
            tcp_output(tpcb);
            continue;
        }

        // No more work for this iteration.
        return ERR_OK;
    }
}

static void prepare_response(response_t *r, const char *req) {
    if (strstr(req, "GET /info")) {
        r->kind = KIND_INFO;
        char body[160];
        snprintf(body, sizeof(body),
                 "{\"resolution\":[%d,%d],\"frame_id\":%lu,\"clients_stream\":%d}",
                 g_w, g_h, (unsigned long)g_frame_id, g_stream_clients);
        snprintf(r->header_buf, HEADER_BUF_MAX,
                 "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %u\r\n"
                 "Access-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n%s",
                 (unsigned)strlen(body), body);
        r->header_len = strlen(r->header_buf);
        r->header_off = 0;
        return;
    }
    if (strstr(req, "GET /snapshot")) {
        r->kind = KIND_SNAPSHOT;
        snprintf(r->header_buf, HEADER_BUF_MAX,
                 "HTTP/1.1 200 OK\r\nContent-Type: image/bmp\r\nContent-Length: %u\r\n"
                 "Access-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n",
                 (unsigned)BMP_SIZE);
        r->header_len = strlen(r->header_buf);
        encode_current_frame(r);
        return;
    }
    if (strstr(req, "GET /stream")) {
        r->kind = KIND_STREAM;
        r->stream_active = true;
        g_stream_clients++;
        snprintf(r->header_buf, HEADER_BUF_MAX,
                 "HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=" BOUNDARY "\r\n"
                 "Cache-Control: no-cache\r\nConnection: close\r\n"
                 "Access-Control-Allow-Origin: *\r\n\r\n--" BOUNDARY
                 "\r\nContent-Type: image/bmp\r\nContent-Length: %u\r\n\r\n",
                 (unsigned)BMP_SIZE);
        r->header_len = strlen(r->header_buf);
        encode_current_frame(r);
        return;
    }
    if (strstr(req, "GET / ") || strstr(req, "GET /index")) {
        r->kind = KIND_INDEX;
        const char *body =
            "<!doctype html><meta charset=utf-8><title>WoodenMirror Camera</title>"
            "<body style=\"background:#111;color:#eee;font-family:sans-serif\">"
            "<h1>Camera</h1><p>Live stream:</p>"
            "<img src=\"/stream\" style=\"width:480px;image-rendering:pixelated;background:#000\">"
            "<p><a href=\"/snapshot\" style=\"color:#c89d6a\">snapshot</a> &middot; "
            "<a href=\"/info\" style=\"color:#c89d6a\">info</a></p></body>";
        snprintf(r->header_buf, HEADER_BUF_MAX,
                 "HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %u\r\n"
                 "Connection: close\r\n\r\n%s",
                 (unsigned)strlen(body), body);
        r->header_len = strlen(r->header_buf);
        return;
    }
    r->kind = KIND_404;
    snprintf(r->header_buf, HEADER_BUF_MAX,
             "HTTP/1.1 404 Not Found\r\nContent-Length: 9\r\nConnection: close\r\n\r\nnot found");
    r->header_len = strlen(r->header_buf);
}

static err_t on_recv(void *arg, struct tcp_pcb *tpcb, struct pbuf *p, err_t err) {
    response_t *r = (response_t *)arg;
    if (!p) return close_conn(tpcb, r);
    if (err != ERR_OK) { pbuf_free(p); return close_conn(tpcb, r); }

    char req[160];
    size_t copy = p->tot_len < sizeof(req) - 1 ? p->tot_len : sizeof(req) - 1;
    pbuf_copy_partial(p, req, copy, 0);
    req[copy] = '\0';
    tcp_recved(tpcb, p->tot_len);
    pbuf_free(p);

    if (r->kind != KIND_404 || r->header_len > 0) {
        // already responding, ignore extra request bytes
        return ERR_OK;
    }
    g_requests++;
    prepare_response(r, req);
    return flush(tpcb, r);
}

static void on_err(void *arg, err_t err) {
    (void)err;
    response_t *r = (response_t *)arg;
    if (r) {
        if (r->stream_active) g_stream_clients--;
        free(r);
    }
}

static err_t on_poll(void *arg, struct tcp_pcb *tpcb) {
    response_t *r = (response_t *)arg;
    if (!r) return ERR_OK;
    if (r->kind == KIND_STREAM && !r->sending_frame && r->header_off >= r->header_len) {
        // Idle stream — push the next frame periodically.
        if (r->last_frame_id != g_frame_id) {
            r->last_frame_id = g_frame_id;
            snprintf(r->header_buf, HEADER_BUF_MAX,
                "\r\n--" BOUNDARY "\r\nContent-Type: image/bmp\r\n"
                "Access-Control-Allow-Origin: *\r\nContent-Length: %u\r\n\r\n",
                (unsigned)BMP_SIZE);
            r->header_len = strlen(r->header_buf);
            r->header_off = 0;
            encode_current_frame(r);
            return flush(tpcb, r);
        }
    }
    return ERR_OK;
}

static err_t on_accept(void *arg, struct tcp_pcb *newpcb, err_t err) {
    (void)arg;
    if (err != ERR_OK || newpcb == NULL) return ERR_VAL;

    response_t *r = (response_t *)calloc(1, sizeof(response_t));
    if (!r) {
        tcp_close(newpcb);
        return ERR_MEM;
    }
    tcp_arg(newpcb, r);
    tcp_recv(newpcb, on_recv);
    tcp_sent(newpcb, on_sent);
    tcp_err(newpcb, on_err);
    tcp_poll(newpcb, on_poll, 4);   // poll roughly every 2 seconds
    tcp_nagle_disable(newpcb);
    return ERR_OK;
}

void http_server_start(uint16_t port) {
    struct tcp_pcb *p = tcp_new();
    if (!p) {
        printf("[HTTP] tcp_new failed\n");
        return;
    }
    if (tcp_bind(p, IP_ANY_TYPE, port) != ERR_OK) {
        printf("[HTTP] bind failed\n");
        tcp_close(p);
        return;
    }
    p = tcp_listen(p);
    tcp_accept(p, on_accept);
    printf("[HTTP] listening on :%u (BMP frame size %u bytes)\n",
           (unsigned)port, (unsigned)BMP_SIZE);
}
