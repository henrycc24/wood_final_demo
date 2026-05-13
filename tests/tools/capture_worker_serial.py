#!/usr/bin/env python3
"""Capture worker serial output for N seconds while sending controller commands."""
import argparse, sys, threading, time
import serial

def reader(port, label, lines, stop):
    buf = b""
    while not stop[0]:
        try: buf += port.read(256)
        except Exception: time.sleep(0.05); continue
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            ts = time.strftime("%H:%M:%S")
            txt = line.decode("utf-8", "replace").rstrip()
            lines.append(f"{ts} {label} {txt}")
            print(f"{ts} {label} {txt}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ctl", required=True)
    ap.add_argument("--wkr", required=True)
    ap.add_argument("--commands", nargs="+", required=True)
    ap.add_argument("--duration", type=float, default=20)
    args = ap.parse_args()

    ctl = serial.Serial(args.ctl, 115200, timeout=0.2)
    wkr = serial.Serial(args.wkr, 115200, timeout=0.2)
    lines = []
    stop = [False]

    th1 = threading.Thread(target=reader, args=(ctl, "CTL", lines, stop), daemon=True); th1.start()
    th2 = threading.Thread(target=reader, args=(wkr, "WKR", lines, stop), daemon=True); th2.start()

    time.sleep(2)
    for c in args.commands:
        print(f"\n>>> sending '{c}' to controller\n")
        ctl.write((c + "\n").encode())
        ctl.flush()
        time.sleep(args.duration / max(len(args.commands), 1))

    stop[0] = True
    time.sleep(0.5)

if __name__ == "__main__":
    sys.exit(main() or 0)
