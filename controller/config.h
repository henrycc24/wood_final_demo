// config.h — controller-wide constants (build for Pico W `rpipicow`; Pico 2 W compatible).
#pragma once
#include <stdint.h>

// ─── AP / network ─────────────────────────────────────────────
#define AP_SSID       "WoodenMirror"
#define AP_PASSWORD   "woodenmirror"
#define AP_CHANNEL    6
#define AP_MAX_CLIENTS 4
#define HTTP_PORT     80
#define WS_PORT       81

// ─── I2C bus (controller -> 4 workers) ────────────────────────
// GP16 / GP17 = i2c0 SDA / SCL — same pins the workers use, so an external
// breakout/PCB can wire all the picos with identical pin numbering.
#define I2C_SDA_PIN   16
#define I2C_SCL_PIN   17
// I2C bus speed.
//   100 kHz  — recommended when external 4.7 kΩ SDA/SCL pull-ups to 3V3 are
//              installed. Reliable across ping / SET_ONE / SET_COL frames.
//    10 kHz  — fallback for when only the Pico's internal ~50 kΩ pull-ups are
//              present. SDA otherwise can't rise fast enough between bits.
#define I2C_CLOCK_HZ  100000

// ─── grid topology ────────────────────────────────────────────
#define GRID_ROWS     8
#define GRID_COLS     8
#define NUM_WORKERS   4
#define COLS_PER_WORKER 2
#define SERVOS_PER_WORKER (COLS_PER_WORKER * GRID_ROWS)  // 16

// ─── angle palette ────────────────────────────────────────────
// 5 levels stored as indices 0..4 (SG90 degrees 30°, 60°, …, 150°).
#define ANGLE_LEVELS  5
#define ANGLE_DEFAULT 2   // 90°

// ─── I2C protocol commands (controller -> worker) ─────────────
// Frames are intentionally small so the slave's per-byte IRQ handler can
// keep up at 100 kHz without the FIFO overrun bug.
//   SET_COL: cmd, colInWorker (0/1), 8 angle indices, xor cs   = 11 bytes
//   SET_ONE: cmd, colInWorker, row, angleIdx, xor cs           =  5 bytes
//   PING:    cmd, xor cs                                       =  2 bytes
//   BLINK:   cmd, ms_hi, ms_lo, xor cs                         =  4 bytes
#define CMD_SET_COL   0x01
#define CMD_SET_ONE   0x02
#define CMD_PING      0x03
#define CMD_BLINK     0x04

// ─── timing ───────────────────────────────────────────────────
#define HEARTBEAT_MS         1000
#define HEARTBEAT_ON_MS      100
#define ACTIVITY_FLASH_MS    200
#define WORKER_FAIL_LIMIT    5
#define STATUS_PRINT_MS      5000

// Worker I2C addresses (0x10 + id)
static const uint8_t WORKER_ADDR[NUM_WORKERS] = { 0x10, 0x11, 0x12, 0x13 };
