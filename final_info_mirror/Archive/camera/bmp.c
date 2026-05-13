#include "bmp.h"
#include <string.h>

static void put_u16(uint8_t *p, uint16_t v) { p[0] = v & 0xFF; p[1] = (v >> 8) & 0xFF; }
static void put_u32(uint8_t *p, uint32_t v) {
    p[0] = v & 0xFF; p[1] = (v >> 8) & 0xFF; p[2] = (v >> 16) & 0xFF; p[3] = (v >> 24) & 0xFF;
}

size_t bmp_encode_grayscale(uint8_t *out, const uint8_t *pixels, int w, int h) {
    const size_t header_size = BMP_GRAYSCALE_HEADER_SIZE;
    const size_t pix_size = (size_t)w * (size_t)h;
    const size_t file_size = header_size + pix_size;

    uint8_t *p = out;

    // BITMAPFILEHEADER (14 bytes)
    p[0] = 'B'; p[1] = 'M';
    put_u32(&p[2], (uint32_t)file_size);
    put_u16(&p[6], 0);
    put_u16(&p[8], 0);
    put_u32(&p[10], (uint32_t)header_size);
    p += 14;

    // BITMAPINFOHEADER (40 bytes)
    put_u32(&p[0], 40);
    put_u32(&p[4], (uint32_t)w);
    put_u32(&p[8], (uint32_t)(-h));      // negative -> top-down rows
    put_u16(&p[12], 1);
    put_u16(&p[14], 8);                  // 8 bpp
    put_u32(&p[16], 0);                  // BI_RGB
    put_u32(&p[20], (uint32_t)pix_size);
    put_u32(&p[24], 2835);               // 72 DPI
    put_u32(&p[28], 2835);
    put_u32(&p[32], 256);                // colors used
    put_u32(&p[36], 0);                  // important colors
    p += 40;

    // Grayscale palette (256 entries x 4 bytes BGRA)
    for (int i = 0; i < 256; i++) {
        p[0] = (uint8_t)i; p[1] = (uint8_t)i; p[2] = (uint8_t)i; p[3] = 0;
        p += 4;
    }

    // Pixel data
    memcpy(p, pixels, pix_size);
    return file_size;
}
