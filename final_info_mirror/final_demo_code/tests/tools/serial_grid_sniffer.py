#!/usr/bin/env python3
"""Open the controller's USB serial and show its [STATUS] heartbeat.

Useful when you want to verify the controller is alive, see the AP IP, and
watch worker liveness without joining the AP from a phone.
"""

import argparse
import serial


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--baud", type=int, default=115200)
    args = ap.parse_args()

    print(f"[SNIFF] opening {args.port} @ {args.baud}")
    ser = serial.Serial(args.port, args.baud, timeout=0.2)
    try:
        while True:
            line = ser.readline()
            if line:
                print(line.decode("utf-8", "replace").rstrip())
    except KeyboardInterrupt:
        print("\n[SNIFF] stopped")
    finally:
        ser.close()


if __name__ == "__main__":
    main()
