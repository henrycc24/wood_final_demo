// image_processor.js — convert a video frame into an 8×8 angle-index grid.
//
// Angle palette (5 levels, indices 0..4): 30°, 60°, 90°, 120°, 150° (SG90).
//
// Camera grayscale -> indices span the full palette 0..4.

const ANGLES = [30, 60, 90, 120, 150];
const ANGLE_DEFAULT = 2;          // 90°
const ANGLE_WHITE = 0;            // 30°
const ANGLE_BLACK = 4;            // 150°

function grayToAngleIdx(gray) {
  const n = ANGLES.length;
  const g = Math.max(0, Math.min(255, gray));
  const t = (255 - g) / 255;        // 0 white .. 1 black
  const idx = Math.round(t * (n - 1));
  return Math.max(0, Math.min(n - 1, idx));
}

class ImageProcessor {
  constructor() {
    this.size = 8;
    this.canvas = document.createElement('canvas');
    this.canvas.width = this.size;
    this.canvas.height = this.size;
    this.ctx = this.canvas.getContext('2d', { willReadFrequently: true });
    this.brightness = 0;
    this.contrast = 0;
  }

  setBrightness(v) { this.brightness = parseInt(v, 10) || 0; }
  setContrast(v)   { this.contrast   = parseInt(v, 10) || 0; }

  // Process an HTMLVideoElement / HTMLImageElement / HTMLCanvasElement.
  // Returns 8×8 array of angle indices (0..4).
  process(source) {
    this.ctx.filter = `brightness(${100 + this.brightness}%) contrast(${100 + this.contrast}%)`;
    this.ctx.drawImage(source, 0, 0, this.size, this.size);
    this.ctx.filter = 'none';
    const px = this.ctx.getImageData(0, 0, this.size, this.size).data;
    const grid = [];
    for (let row = 0; row < 8; row++) {
      const r = [];
      for (let col = 0; col < 8; col++) {
        const i = (row * 8 + col) * 4;
        const gray = 0.299 * px[i] + 0.587 * px[i+1] + 0.114 * px[i+2];
        r.push(grayToAngleIdx(gray));
      }
      grid.push(r);
    }
    return grid;
  }

  // Synchronous helper used by tests (no DOM): flat RGBA 64-pixel buffer -> grid.
  static processRGBA(buf) {
    const grid = [];
    for (let row = 0; row < 8; row++) {
      const r = [];
      for (let col = 0; col < 8; col++) {
        const i = (row * 8 + col) * 4;
        const gray = 0.299 * buf[i] + 0.587 * buf[i+1] + 0.114 * buf[i+2];
        r.push(grayToAngleIdx(gray));
      }
      grid.push(r);
    }
    return grid;
  }

  // Pack grid into 64 bytes row-major (matches WS binary convention).
  static gridToBytes(grid) {
    const out = new Uint8Array(64);
    for (let row = 0; row < 8; row++) {
      for (let col = 0; col < 8; col++) {
        out[row * 8 + col] = grid[row][col] & 0x07;
      }
    }
    return out;
  }
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { ImageProcessor, ANGLES, ANGLE_DEFAULT, ANGLE_WHITE, ANGLE_BLACK, grayToAngleIdx };
}
