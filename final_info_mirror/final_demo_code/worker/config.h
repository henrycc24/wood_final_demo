// config.h — worker configuration (Pico W).
//
// Build one binary per worker by passing a build-time flag, e.g.:
//   arduino-cli compile --build-property "compiler.cpp.extra_flags=-DWORKER_ID=0" worker/
//   arduino-cli compile --build-property "compiler.cpp.extra_flags=-DWORKER_ID=1" worker/
//   ... etc for 2 and 3.
//
// If WORKER_ID is not set at build time, default to 0 so the file still compiles.
#pragma once
#include <stdint.h>

#ifndef WORKER_ID
#define WORKER_ID 0
#endif
#if (WORKER_ID < 0) || (WORKER_ID > 3)
#error "WORKER_ID must be 0, 1, 2, or 3"
#endif

#define I2C_BASE_ADDR 0x10
#define I2C_ADDR      (I2C_BASE_ADDR + WORKER_ID)

#define I2C_SDA_PIN 16
#define I2C_SCL_PIN 17

// Each worker drives 16 servos: col0 -> GPIO 0..7 (rows 0..7),
//                                col1 -> GPIO 8..15 (rows 0..7).
#define NUM_SERVOS    16
#define ROWS          8
#define COLS_PER_WORKER 2

// Angle palette (must match controller/ui).
#define ANGLE_LEVELS 7
#define ANGLE_DEFAULT 4   // 90 degrees

static const int ANGLE_DEG[ANGLE_LEVELS] = { -30, 0, 30, 60, 90, 120, 150 };

// Protocol command IDs (must match controller). Frames are intentionally
// short (<=11 bytes) to avoid the rp2040 Wire-slave per-byte IRQ race.
//   SET_COL: cmd, colInWorker, 8 angle indices, xor cs   = 11 bytes
//   SET_ONE: cmd, colInWorker, row, angleIdx, xor cs     =  5 bytes
//   PING:    cmd, xor cs                                 =  2 bytes
//   BLINK:   cmd, ms_hi, ms_lo, xor cs                   =  4 bytes
#define CMD_SET_COL  0x01
#define CMD_SET_ONE  0x02
#define CMD_PING     0x03
#define CMD_BLINK    0x04

#define HEARTBEAT_MS    500
#define ACTIVITY_MS     80
#define STATUS_PRINT_MS 5000
