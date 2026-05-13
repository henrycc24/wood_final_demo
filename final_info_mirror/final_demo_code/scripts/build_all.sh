#!/usr/bin/env bash
# Build everything and capture logs to tests/evidence/build_log.txt
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EVID="$ROOT/tests/evidence"
mkdir -p "$EVID"
LOG="$EVID/build_log.txt"
: > "$LOG"

PICO_SDK_PATH="${PICO_SDK_PATH:-$HOME/.pico-sdk/sdk/2.2.0}"
TOOLCHAIN_BIN="${TOOLCHAIN_BIN:-$HOME/.pico-sdk/toolchain/14_2_Rel1/bin}"
NINJA_BIN="${NINJA_BIN:-$HOME/.pico-sdk/ninja/v1.12.1}"
PICOTOOL_BIN="${PICOTOOL_BIN:-$HOME/.pico-sdk/picotool/2.2.0}"
export PICO_SDK_PATH
export PATH="$NINJA_BIN:$PICOTOOL_BIN:$TOOLCHAIN_BIN:$PATH"

run() {
  local title="$1"; shift
  echo "── $title ────────────────────────────────────────────" | tee -a "$LOG"
  echo "+ $*" | tee -a "$LOG"
  if "$@" >>"$LOG" 2>&1; then
    echo "[OK] $title" | tee -a "$LOG"
  else
    echo "[FAIL] $title" | tee -a "$LOG"; exit 1
  fi
}

cd "$ROOT"

run "regenerate ui_assets.h" python3 ui/build.py

run "compile controller (rpipicow)" \
  arduino-cli compile --fqbn rp2040:rp2040:rpipicow --output-dir build/controller controller/

for ID in 0 1 2 3; do
  run "compile worker $ID (rpipicow)" \
    arduino-cli compile --fqbn rp2040:rp2040:rpipicow \
      --build-property "compiler.cpp.extra_flags=-DWORKER_ID=$ID" \
      --output-dir "build/worker$ID" worker/
done

if [[ ! -d "$PICO_SDK_PATH" ]]; then
  echo "[skip] camera firmware: PICO_SDK_PATH not found at $PICO_SDK_PATH" | tee -a "$LOG"
else
  mkdir -p camera/build
  run "cmake configure camera" cmake -B camera/build -G Ninja -DPICO_BOARD=pico_w camera/
  run "ninja build camera" cmake --build camera/build
fi

run "pytest unit + simulated end-to-end" python3 -m pytest -v tests/

# Summarise artifacts
echo "──────── artifacts ────────" | tee -a "$LOG"
for f in build/controller/controller.ino.uf2 build/worker0/worker.ino.uf2 \
         build/worker1/worker.ino.uf2 build/worker2/worker.ino.uf2 \
         build/worker3/worker.ino.uf2 camera/build/camera_firmware.uf2; do
  if [[ -f "$f" ]]; then
    size=$(stat -f%z "$f" 2>/dev/null || stat -c%s "$f")
    echo "  $f  ($size bytes)" | tee -a "$LOG"
  fi
done

echo "All steps completed. Full log: $LOG"
