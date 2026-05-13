#!/usr/bin/env bash
# Full camera test suite — run while connected to WoodenMirror AP.
#
# Usage:
#   1. Connect laptop to WoodenMirror WiFi (SSID: WoodenMirror, pass: woodenmirror)
#   2. Run: bash tests/tools/camera_full_test.sh [CAMERA_IP]
#   3. Reconnect to campus WiFi to review results
#
# The script auto-detects the camera IP from serial if not provided.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
EVID="$ROOT/tests/evidence"
mkdir -p "$EVID"

CAM_IP="${1:-}"

echo "============================================================"
echo "  Wooden Mirror — Full Camera Test Suite"
echo "  $(date)"
echo "============================================================"

# Auto-detect camera IP from serial if not provided
if [[ -z "$CAM_IP" ]]; then
    echo ""
    echo "[1/4] Auto-detecting camera IP from serial..."
    CAM_IP=$(python3 -c "
import serial, time, re, glob, sys
ports = sorted(glob.glob('/dev/cu.usbmodem*'))
if not ports:
    print('', end=''); sys.exit(0)
try:
    s = serial.Serial(ports[0], 115200, timeout=0.5)
    time.sleep(0.3)
    s.reset_input_buffer()
    data = b''
    for _ in range(16):
        data += s.read(1024)
    s.close()
    text = data.decode('utf-8','replace')
    m = re.search(r'ip=(\d+\.\d+\.\d+\.\d+)', text)
    if m: print(m.group(1), end='')
    else:
        m = re.search(r'IP:\s*(\d+\.\d+\.\d+\.\d+)', text)
        if m: print(m.group(1), end='')
except: pass
" 2>/dev/null || true)
    if [[ -z "$CAM_IP" ]]; then
        echo "  Could not auto-detect. Defaulting to 192.168.4.2"
        CAM_IP="192.168.4.2"
    fi
fi
echo "  Camera IP: $CAM_IP"

# Quick connectivity check
echo ""
echo "[2/4] Connectivity check..."
if ping -c 1 -W 2 "$CAM_IP" >/dev/null 2>&1; then
    echo "  PASS: Camera reachable at $CAM_IP"
else
    echo "  WARN: Cannot ping $CAM_IP — HTTP tests may still work (ICMP may be filtered)"
fi

if ping -c 1 -W 2 192.168.4.1 >/dev/null 2>&1; then
    echo "  PASS: Controller reachable at 192.168.4.1"
else
    echo "  WARN: Cannot ping controller at 192.168.4.1"
fi

# Run stream test
echo ""
echo "[3/4] Running camera stream test..."
python3 tests/tools/camera_stream_test.py --ip "$CAM_IP" --frames 5 2>&1 | tee "$EVID/camera_stream_test_output.txt"
echo ""

# Run grid mapping test
echo ""
echo "[4/4] Running camera-to-grid mapping test..."
python3 tests/tools/camera_to_grid_test.py --ip "$CAM_IP" 2>&1 | tee "$EVID/camera_to_grid_test_output.txt"
echo ""

echo "============================================================"
echo "  All tests complete!"
echo "  Evidence in: $EVID/"
echo "  You can now reconnect to campus WiFi."
echo "============================================================"
