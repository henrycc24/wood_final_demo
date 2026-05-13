#!/usr/bin/env bash
# Build UI assets + compile controller (Pico W), then USB-upload via arduino-cli.
# Requires firmware mode (not BOOTSEL): Pico resets into Arduino bootloader when uploading.
#
# Usage:
#   ./scripts/upload_controller.sh
#   CONTROLLER_PORT=/dev/cu.usbmodem1101 ./scripts/upload_controller.sh
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FQBN="${CONTROLLER_FQBN:-rp2040:rp2040:rpipicow}"

cd "$ROOT"

pick_port() {
  local port="${CONTROLLER_PORT:-}"
  if [[ -n "$port" ]]; then
    echo "$port"
    return 0
  fi
  shopt -s nullglob
  local mods=(/dev/cu.usbmodem*)
  if [[ "${#mods[@]}" -eq 1 ]]; then
    echo "${mods[0]}"
    return 0
  fi
  if [[ "${#mods[@]}" -eq 0 ]]; then
    echo "No /dev/cu.usbmodem* ports found. Connect the Pico W or set CONTROLLER_PORT." >&2
    return 1
  fi
  echo "Multiple USB modem ports found; set CONTROLLER_PORT explicitly:" >&2
  printf '  %s\n' "${mods[@]}" >&2
  return 1
}

python3 ui/build.py
arduino-cli compile --fqbn "$FQBN" --output-dir build/controller controller/

PORT="$(pick_port)"
echo "+ arduino-cli upload --fqbn $FQBN -p $PORT controller/"
arduino-cli upload --fqbn "$FQBN" -p "$PORT" controller/
