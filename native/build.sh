#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
BIN_DIR="$ROOT_DIR/bin"

mkdir -p "$BIN_DIR"

echo "Compiling sensors..."
clang -O2 -fobjc-arc -framework Foundation -framework IOKit "$SCRIPT_DIR/sensors.m" -o "$BIN_DIR/sensors"

echo "Compiling cpu_stress..."
clang -O3 -pthread -lm "$SCRIPT_DIR/cpu_stress.c" -o "$BIN_DIR/cpu_stress"

echo "Compiling gpu_stress..."
swiftc -O "$SCRIPT_DIR/gpu_stress.swift" -framework Foundation -framework Metal -o "$BIN_DIR/gpu_stress"

echo "Compiling photo_stress..."
swiftc -O "$SCRIPT_DIR/photo_stress.swift" -framework Foundation -framework CoreImage -framework AppKit -o "$BIN_DIR/photo_stress"

echo "All native helpers built in $BIN_DIR"
