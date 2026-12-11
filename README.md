# MacBook Thermal & Throttle Benchmark

A local full-screen macOS thermal, power, fan, and throttling benchmark dashboard inspired by MacBook Pro thermal test suites.

## Features
- **7-Step Scripted Benchmark** with 3 presets:
  - **Quick (~3.5 min)**: fast verification run
  - **Medium (~10 min)**: balanced thermal soak
  - **Full (~31.5 min)**: extended `Settle → Idle → 4 threads → 12 threads → CPU + GPU → Photo → Cooldown` run
- **Native Apple Silicon Telemetry (`native/sensors.m`)**:
  - CPU & GPU die temperatures via `IOHIDEventSystemClient` (no `sudo` required)
  - GPU busy % via `AGXAccelerator` `IOKit`
  - Left & right fan RPM and % of max via `AppleSMC` (gracefully shows `Fanless` on MacBook Air)
  - Live CPU/GPU/Chip wattage via `powermetrics` when started with `sudo`
- **Native Stress Workloads**:
  - `native/cpu_stress.c`: multi-threaded FMA/trig CPU stress
  - `native/gpu_stress.swift`: continuous Metal compute shader stress
  - `native/photo_stress.swift`: CoreImage filter + JPEG export burst
- **CSV & JSON Export**: download the full 1 Hz time-series log after or during any run.

## Quick Start
```bash
chmod +x start.sh native/build.sh
./start.sh
```
For live **Chip / CPU / GPU Wattage** (`powermetrics`), run with `sudo`:
```bash
sudo ./start.sh
```
Then open `http://127.0.0.1:8765` in your browser and press **F** (or click **Fullscreen**).
