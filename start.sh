#!/bin/bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
PORT="${PORT:-8765}"

if [ ! -f "$DIR/bin/sensors" ] || [ ! -f "$DIR/bin/cpu_stress" ] || [ ! -f "$DIR/bin/gpu_stress" ] || [ ! -f "$DIR/bin/photo_stress" ]; then
  echo "Building native helpers..."
  "$DIR/native/build.sh"
fi

echo "Starting server on http://127.0.0.1:$PORT"
if [ "$(id -u)" -ne 0 ]; then
  echo "Tip: Run 'sudo ./start.sh' if you also want live Chip/CPU/GPU Wattage via powermetrics."
fi

exec python3 "$DIR/server.py"
