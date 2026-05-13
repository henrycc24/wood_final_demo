// bmp.h — tiny 8-bpp grayscale BMP encoder.
#pragma once
#include <stddef.h>
#include <stdint.h>

#define BMP_GRAYSCALE_HEADER_SIZE  (14 + 40 + 256 * 4)
#define BMP_FILE_SIZE(W, H)        (BMP_GRAYSCALE_HEADER_SIZE + (W) * (H))

// Build a complete BMP file in `out` (caller must size out >= BMP_FILE_SIZE(w,h)).
// Image is encoded top-down (negative biHeight) so we don't need to reverse rows.
// Returns total size written.
size_t bmp_encode_grayscale(uint8_t *out, const uint8_t *pixels, int w, int h);
