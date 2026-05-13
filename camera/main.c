// main.c — Wooden Mirror camera Pico (Pico W).
//
// Joins the WoodenMirror AP as a STA, captures 96x96 grayscale frames from
// the Arducam HM01B0, and serves them over HTTP on port 80:
//   GET /            -> tiny HTML viewer
//   GET /snapshot    -> single 8-bpp BMP
//   GET /stream      -> multipart BMP stream (used by the UI's <img>)
//   GET /info        -> JSON status
//
// The capture loop runs continuously so the buffer is always fresh, but BMP
// encoding only happens inside the HTTP server when bytes are actually being
// sent. The onboard LED blinks ~500 ms (heartbeat) and turns solid while
// streaming to a client.

#include <stdio.h>
#include <string.h>

#include "pico/stdlib.h"
#include "pico/cyw43_arch.h"
#include "hardware/dma.h"
#include "hardware/pio.h"

#include "lwip/ip4_addr.h"
#include "lwip/netif.h"
#include "arducam/arducam.h"
#include "http_server.h"

#define WIFI_SSID     "WoodenMirror"
#define WIFI_PASSWORD "woodenmirror"
#define HTTP_PORT     80

static int wifi_link_status(void) {
    return cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA);
}

static const char *link_status_str(int s) {
    switch (s) {
        case CYW43_LINK_DOWN:    return "DOWN";
        case CYW43_LINK_JOIN:    return "JOIN";
        case CYW43_LINK_NOIP:   return "NOIP";
        case CYW43_LINK_UP:     return "UP";
        case CYW43_LINK_FAIL:   return "FAIL";
        case CYW43_LINK_NONET:  return "NONET";
        case CYW43_LINK_BADAUTH: return "BADAUTH";
        default:                 return "UNKNOWN";
    }
}

#define IMG_W 96
#define IMG_H 96

static uint8_t image_buf[324 * 244];
static uint8_t image_tmp[162 * 122];
static uint8_t image_out[IMG_W * IMG_H];

static void heartbeat_tick(uint32_t now_ms) {
    static uint32_t last = 0;
    static bool on = false;
    static bool solid = false;
    bool want_solid = http_server_has_stream_clients();
    if (want_solid != solid) {
        solid = want_solid;
        cyw43_arch_gpio_put(CYW43_WL_GPIO_LED_PIN, solid);
        on = solid;
        last = now_ms;
        return;
    }
    if (solid) return;
    if (now_ms - last >= 500) {
        last = now_ms;
        on = !on;
        cyw43_arch_gpio_put(CYW43_WL_GPIO_LED_PIN, on);
    }
}

static bool capture_one(struct arducam_config *cfg) {
    dma_channel_config c = dma_channel_get_default_config(cfg->dma_channel);
    channel_config_set_read_increment(&c, false);
    channel_config_set_write_increment(&c, true);
    channel_config_set_dreq(&c, pio_get_dreq(cfg->pio, cfg->pio_sm, false));
    channel_config_set_transfer_data_size(&c, DMA_SIZE_8);
    dma_channel_configure(cfg->dma_channel, &c, cfg->image_buf,
                          &cfg->pio->rxf[cfg->pio_sm], cfg->image_buf_size, false);

    absolute_time_t timeout = make_timeout_time_ms(2000);
    while (gpio_get(cfg->pin_vsync) == true && !time_reached(timeout)) tight_loop_contents();
    if (time_reached(timeout)) return false;

    timeout = make_timeout_time_ms(2000);
    while (gpio_get(cfg->pin_vsync) == false && !time_reached(timeout)) tight_loop_contents();
    if (time_reached(timeout)) return false;

    dma_channel_start(cfg->dma_channel);
    pio_sm_set_enabled(cfg->pio, cfg->pio_sm, true);

    timeout = make_timeout_time_ms(2000);
    while (dma_channel_is_busy(cfg->dma_channel) && !time_reached(timeout)) tight_loop_contents();
    pio_sm_set_enabled(cfg->pio, cfg->pio_sm, false);
    if (time_reached(timeout)) {
        dma_channel_abort(cfg->dma_channel);
        return false;
    }
    return true;
}

static void downsample_and_crop(void) {
    // 324x244 -> 162x122 by skipping every other pixel/line
    uint16_t idx = 0;
    for (uint16_t y = 0; y < 244; y += 2) {
        for (uint16_t x = (1 + y) % 2; x < 324; x += 2) {
            image_tmp[idx++] = image_buf[y * 324 + x];
        }
    }
    // crop center 96x96
    idx = 0;
    for (uint16_t y = 13; y < 109; y++) {
        for (uint16_t x = 33; x < 129; x++) {
            image_out[idx++] = image_tmp[y * 162 + x];
        }
    }
}

int main() {
    stdio_init_all();
    sleep_ms(2000);
    printf("\n=== Wooden Mirror Camera Pico ===\n");

    if (cyw43_arch_init()) {
        printf("[WIFI] init failed\n");
        return -1;
    }
    cyw43_arch_enable_sta_mode();
    printf("[WIFI] joining \"%s\" (auth=WPA2_AES_PSK) ...\n", WIFI_SSID);

    int attempt = 0;
    int rc;
    while (true) {
        attempt++;
        rc = cyw43_arch_wifi_connect_timeout_ms(WIFI_SSID, WIFI_PASSWORD,
                                                CYW43_AUTH_WPA2_AES_PSK, 10000);
        int ls = wifi_link_status();
        if (rc == 0 && ls == CYW43_LINK_UP) {
            break;
        }
        printf("[WIFI] attempt %d: rc=%d link=%s (%d)\n",
               attempt, rc, link_status_str(ls), ls);
        cyw43_arch_gpio_put(CYW43_WL_GPIO_LED_PIN, 1); sleep_ms(100);
        cyw43_arch_gpio_put(CYW43_WL_GPIO_LED_PIN, 0); sleep_ms(100);
    }
    cyw43_arch_gpio_put(CYW43_WL_GPIO_LED_PIN, 1);
    const char *ip = ip4addr_ntoa(netif_ip4_addr(netif_default));
    printf("[WIFI] connected after %d attempt(s). IP: %s  link=%s\n",
           attempt, ip, link_status_str(wifi_link_status()));

    http_server_start(HTTP_PORT);

    struct arducam_config cfg = {0};
    cfg.sccb = i2c0;
    cfg.sccb_mode = I2C_MODE_16_8;
    cfg.sensor_address = 0x24;
    cfg.pin_sioc = PIN_CAM_SIOC;
    cfg.pin_siod = PIN_CAM_SIOD;
    cfg.pin_resetb = PIN_CAM_RESETB;
    cfg.pin_xclk = PIN_CAM_XCLK;
    cfg.pin_vsync = PIN_CAM_VSYNC;
    cfg.pin_y2_pio_base = PIN_CAM_Y2_PIO_BASE;
    cfg.pio = pio0;
    cfg.pio_sm = 0;
    cfg.dma_channel = 0;
    cfg.image_buf = image_buf;
    cfg.image_buf_size = 324 * 244;
    arducam_init(&cfg);
    printf("[CAM] init done; entering main loop\n");

    // Publish a constant gray placeholder until the first capture succeeds.
    memset(image_out, 128, sizeof(image_out));
    http_server_publish_frame(image_out, IMG_W, IMG_H);

    uint32_t last_status = 0;
    while (true) {
        heartbeat_tick(to_ms_since_boot(get_absolute_time()));

        // Only re-capture if anyone is actually viewing the stream — otherwise
        // we still publish a fresh frame every ~250 ms for /snapshot consumers.
        bool active = http_server_has_stream_clients();
        if (active || (to_ms_since_boot(get_absolute_time()) - last_status) > 250) {
            if (capture_one(&cfg)) {
                downsample_and_crop();
                http_server_publish_frame(image_out, IMG_W, IMG_H);
            } else {
                arducam_init(&cfg);
            }
        }

        uint32_t now = to_ms_since_boot(get_absolute_time());
        if (now - last_status > 5000) {
            last_status = now;
            int ls = wifi_link_status();
            printf("[STATUS] up=%lus reqs=%lu bytes=%llu stream_clients=%d link=%s ip=%s\n",
                   (unsigned long)(now / 1000),
                   (unsigned long)http_server_request_count(),
                   (unsigned long long)http_server_bytes_sent(),
                   http_server_has_stream_clients(),
                   link_status_str(ls),
                   ip4addr_ntoa(netif_ip4_addr(netif_default)));
        }
        // Yield briefly so lwIP timers can run.
        sleep_ms(active ? 1 : 50);
    }
}
