#!/usr/bin/env python3
"""
MacBook Thermal & Throttle Benchmark Server
Serves the full-screen dashboard and orchestrates native macOS telemetry + stress workloads.
"""

import atexit
import csv
import io
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT_DIR = Path(__file__).resolve().parent
BIN_DIR = ROOT_DIR / "bin"
STATIC_DIR = ROOT_DIR / "static"

SENSORS_BIN = BIN_DIR / "sensors"
CPU_STRESS_BIN = BIN_DIR / "cpu_stress"
GPU_STRESS_BIN = BIN_DIR / "gpu_stress"
PHOTO_STRESS_BIN = BIN_DIR / "photo_stress"

STEP_COLORS = {
    "settle": "#94a3b8",
    "idle": "#cbd5e1",
    "threads_4": "#5eead4",
    "threads_high": "#fcd34d",
    "full_load": "#fb7185",
    "photo": "#fdba74",
    "cooldown": "#7dd3fc",
}


def build_presets(ncpu: int) -> dict:
    high_threads = min(12, ncpu) if ncpu >= 8 else ncpu
    high_label = f"{high_threads} threads"

    return {
        "quick": {
            "id": "quick",
            "name": "Quick (~3.5 min)",
            "steps": [
                {"id": "settle", "label": "Settle", "title": "Settle", "subtitle": "Stabilizing baseline thermals before starting load.", "duration": 15, "mode": "idle", "color": STEP_COLORS["settle"]},
                {"id": "idle", "label": "Idle", "title": "Idle baseline", "subtitle": "Measuring quiet idle power and temperatures.", "duration": 15, "mode": "idle", "color": STEP_COLORS["idle"]},
                {"id": "threads_4", "label": "4 threads", "title": "CPU · 4 threads", "subtitle": "Moderate multi-threaded CPU workload.", "duration": 30, "mode": "cpu_4", "color": STEP_COLORS["threads_4"]},
                {"id": "threads_high", "label": high_label, "title": f"CPU · {high_label}", "subtitle": "Sustained all-core CPU compute load.", "duration": 40, "mode": "cpu_high", "threads": high_threads, "color": STEP_COLORS["threads_high"]},
                {"id": "full_load", "label": "CPU + GPU", "title": "Full load · All CPU cores + GPU", "subtitle": "The hottest and loudest this Mac gets.", "duration": 45, "mode": "full_load", "threads": ncpu, "color": STEP_COLORS["full_load"]},
                {"id": "photo", "label": "Photo", "title": "Photo export burst", "subtitle": "Simulating heavy CoreImage filter & JPEG export.", "duration": 25, "mode": "photo", "color": STEP_COLORS["photo"]},
                {"id": "cooldown", "label": "Cooldown", "title": "Cooldown", "subtitle": "Load is off. How quickly do the fans go quiet?", "duration": 40, "mode": "idle", "color": STEP_COLORS["cooldown"]},
            ],
        },
        "medium": {
            "id": "medium",
            "name": "Medium (~10 min)",
            "steps": [
                {"id": "settle", "label": "Settle", "title": "Settle", "subtitle": "Stabilizing baseline thermals before starting load.", "duration": 60, "mode": "idle", "color": STEP_COLORS["settle"]},
                {"id": "idle", "label": "Idle", "title": "Idle baseline", "subtitle": "Measuring quiet idle power and temperatures.", "duration": 45, "mode": "idle", "color": STEP_COLORS["idle"]},
                {"id": "threads_4", "label": "4 threads", "title": "CPU · 4 threads", "subtitle": "Moderate multi-threaded CPU workload.", "duration": 90, "mode": "cpu_4", "color": STEP_COLORS["threads_4"]},
                {"id": "threads_high", "label": high_label, "title": f"CPU · {high_label}", "subtitle": "Sustained all-core CPU compute load.", "duration": 120, "mode": "cpu_high", "threads": high_threads, "color": STEP_COLORS["threads_high"]},
                {"id": "full_load", "label": "CPU + GPU", "title": "Full load · All CPU cores + GPU", "subtitle": "The hottest and loudest this Mac gets.", "duration": 120, "mode": "full_load", "threads": ncpu, "color": STEP_COLORS["full_load"]},
                {"id": "photo", "label": "Photo", "title": "Photo export burst", "subtitle": "Simulating heavy CoreImage filter & JPEG export.", "duration": 60, "mode": "photo", "color": STEP_COLORS["photo"]},
                {"id": "cooldown", "label": "Cooldown", "title": "Cooldown", "subtitle": "Load is off. How quickly do the fans go quiet?", "duration": 105, "mode": "idle", "color": STEP_COLORS["cooldown"]},
            ],
        },
        "full": {
            "id": "full",
            "name": "Full (~31.5 min)",
            "steps": [
                {"id": "settle", "label": "Settle", "title": "Settle", "subtitle": "Stabilizing baseline thermals before starting load.", "duration": 480, "mode": "idle", "color": STEP_COLORS["settle"]},
                {"id": "idle", "label": "Idle", "title": "Idle baseline", "subtitle": "Measuring quiet idle power and temperatures.", "duration": 90, "mode": "idle", "color": STEP_COLORS["idle"]},
                {"id": "threads_4", "label": "4 threads", "title": "CPU · 4 threads", "subtitle": "Moderate multi-threaded CPU workload.", "duration": 300, "mode": "cpu_4", "color": STEP_COLORS["threads_4"]},
                {"id": "threads_high", "label": high_label, "title": f"CPU · {high_label}", "subtitle": "Sustained all-core CPU compute load.", "duration": 300, "mode": "cpu_high", "threads": high_threads, "color": STEP_COLORS["threads_high"]},
                {"id": "full_load", "label": "CPU + GPU", "title": "Full load · All CPU cores + GPU", "subtitle": "The hottest and loudest this Mac gets.", "duration": 300, "mode": "full_load", "threads": ncpu, "color": STEP_COLORS["full_load"]},
                {"id": "photo", "label": "Photo", "title": "Photo export burst", "subtitle": "Simulating heavy CoreImage filter & JPEG export.", "duration": 120, "mode": "photo", "color": STEP_COLORS["photo"]},
                {"id": "cooldown", "label": "Cooldown", "title": "Cooldown", "subtitle": "Load is off. How quickly do the fans go quiet?", "duration": 205, "mode": "idle", "color": STEP_COLORS["cooldown"]},
            ],
        },
    }


def _sysctl(key: str, default: str = "") -> str:
    try:
        return subprocess.check_output(["sysctl", "-n", key], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return default


def get_system_info() -> dict:
    chip = _sysctl("machdep.cpu.brand_string", "Apple Silicon")
    ncpu = int(_sysctl("hw.ncpu", "8") or 8)
    p_cores = int(_sysctl("hw.perflevel0.physicalcpu", "0") or 0)
    e_cores = int(_sysctl("hw.perflevel1.physicalcpu", "0") or 0)
    hw_model = _sysctl("hw.model", "Mac")

    model_name = "MacBook"
    try:
        sp = subprocess.check_output(
            ["system_profiler", "SPHardwareDataType", "-json"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        data = json.loads(sp)
        hw = data.get("SPHardwareDataType", [{}])[0]
        model_name = hw.get("machine_name", model_name)
        chip = hw.get("chip_type", chip)
    except Exception:
        pass

    return {
        "model_name": model_name,
        "hw_model": hw_model,
        "chip": chip.replace("Apple ", ""),
        "chip_full": chip,
        "ncpu": ncpu,
        "p_cores": p_cores,
        "e_cores": e_cores,
        "has_powermetrics": os.geteuid() == 0,
    }


class TelemetryCollector:
    """Collects 1 Hz macOS telemetry from native sensors, iostat, and optional powermetrics."""

    def __init__(self, ncpu: int):
        self.ncpu = ncpu
        self.lock = threading.Lock()
        self.latest = {
            "cpu_temp": 0.0,
            "gpu_temp": 0.0,
            "chip_power_w": None,
            "cpu_power_w": None,
            "gpu_power_w": None,
            "cpu_load_pct": 0.0,
            "gpu_busy_pct": 0.0,
            "fan_count": 0,
            "fans": [],
            "power_source": "powermetrics" if os.geteuid() == 0 else "unavailable",
        }
        self._stop = False
        self._threads = []

    def start(self):
        t_sensors = threading.Thread(target=self._poll_sensors, daemon=True)
        t_cpu = threading.Thread(target=self._stream_iostat, daemon=True)
        self._threads.extend([t_sensors, t_cpu])
        t_sensors.start()
        t_cpu.start()

        if os.geteuid() == 0:
            t_pm = threading.Thread(target=self._stream_powermetrics, daemon=True)
            self._threads.append(t_pm)
            t_pm.start()

    def stop(self):
        self._stop = True

    def get_snapshot(self) -> dict:
        with self.lock:
            return dict(self.latest)

    def _poll_sensors(self):
        while not self._stop:
            try:
                if SENSORS_BIN.exists():
                    out = subprocess.check_output([str(SENSORS_BIN)], text=True, stderr=subprocess.DEVNULL, timeout=2)
                    data = json.loads(out)
                    with self.lock:
                        self.latest["cpu_temp"] = float(data.get("cpu_temp", 0.0))
                        self.latest["gpu_temp"] = float(data.get("gpu_temp", 0.0))
                        gpu_busy = float(data.get("gpu_busy", -1.0))
                        if gpu_busy >= 0:
                            self.latest["gpu_busy_pct"] = gpu_busy
                        self.latest["fan_count"] = int(data.get("fan_count", 0))
                        self.latest["fans"] = data.get("fans", [])
            except Exception:
                pass
            time.sleep(1.0)

    def _stream_iostat(self):
        while not self._stop:
            proc = None
            try:
                proc = subprocess.Popen(
                    ["iostat", "-w", "1", "-c", "999999"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
                for line in proc.stdout:
                    if self._stop:
                        break
                    parts = line.strip().split()
                    # Look for numeric lines; last 3 CPU columns in `iostat` are us sy id
                    if len(parts) >= 6:
                        try:
                            us = float(parts[-6])
                            sy = float(parts[-5])
                            idle = float(parts[-4])
                            # Sanity check that us + sy + idle ~= 100
                            if 90.0 <= (us + sy + idle) <= 110.0:
                                with self.lock:
                                    self.latest["cpu_load_pct"] = round(min(100.0, max(0.0, us + sy)), 1)
                        except ValueError:
                            pass
            except Exception:
                time.sleep(1.0)
            finally:
                if proc and proc.poll() is None:
                    proc.terminate()

    def _stream_powermetrics(self):
        while not self._stop:
            proc = None
            try:
                proc = subprocess.Popen(
                    ["powermetrics", "--samplers", "cpu_power,gpu_power", "-i", "1000"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
                cpu_w = None
                gpu_w = None
                comb_w = None
                gpu_busy = None

                for line in proc.stdout:
                    if self._stop:
                        break
                    s = line.strip()
                    if s.startswith("CPU Power:"):
                        m = re.search(r"([\d.]+)\s*mW", s)
                        if m:
                            cpu_w = float(m.group(1)) / 1000.0
                    elif s.startswith("GPU Power:"):
                        m = re.search(r"([\d.]+)\s*mW", s)
                        if m:
                            gpu_w = float(m.group(1)) / 1000.0
                    elif s.startswith("Combined Power (CPU + GPU + ANE):"):
                        m = re.search(r"([\d.]+)\s*mW", s)
                        if m:
                            comb_w = float(m.group(1)) / 1000.0
                    elif s.startswith("GPU HW active residency:"):
                        m = re.search(r"([\d.]+)%", s)
                        if m:
                            gpu_busy = float(m.group(1))
                    elif s.startswith("*** Sampled system activity"):
                        if comb_w is not None or cpu_w is not None:
                            with self.lock:
                                if cpu_w is not None:
                                    self.latest["cpu_power_w"] = round(cpu_w, 1)
                                if gpu_w is not None:
                                    self.latest["gpu_power_w"] = round(gpu_w, 1)
                                if comb_w is not None:
                                    self.latest["chip_power_w"] = round(comb_w, 1)
                                elif cpu_w is not None and gpu_w is not None:
                                    self.latest["chip_power_w"] = round(cpu_w + gpu_w, 1)
                                if gpu_busy is not None:
                                    self.latest["gpu_busy_pct"] = round(gpu_busy, 1)
                        cpu_w = gpu_w = comb_w = gpu_busy = None
            except Exception:
                time.sleep(2.0)
            finally:
                if proc and proc.poll() is None:
                    proc.terminate()


class BenchmarkRunner:
    """Orchestrates the 7-step benchmark, manages child stress processes, and logs history."""

    def __init__(self, sys_info: dict, telemetry: TelemetryCollector):
        self.sys_info = sys_info
        self.telemetry = telemetry
        self.presets = build_presets(sys_info["ncpu"])
        self.lock = threading.Lock()

        self.state = "idle"  # idle | running | completed | stopped
        self.preset_id = "quick"
        self.measure_noise = True
        self.tag_subtitle = "OLED · thermal & throttle test"
        self.run_start_ts = 0.0
        self.total_duration = sum(s["duration"] for s in self.presets["quick"]["steps"])
        self.current_step_index = 0
        self.step_start_ts = 0.0
        self.peak_cpu_temp = 0.0
        self.peak_gpu_temp = 0.0
        self.history = []
        self._workers = []
        self._thread = None
        self._stop_event = threading.Event()

    def stop_workers(self):
        for p in self._workers:
            if p.poll() is None:
                try:
                    p.terminate()
                except Exception:
                    pass
        deadline = time.time() + 1.5
        for p in self._workers:
            if p.poll() is None:
                remaining = max(0.05, deadline - time.time())
                try:
                    p.wait(timeout=remaining)
                except subprocess.TimeoutExpired:
                    try:
                        p.kill()
                    except Exception:
                        pass
        self._workers.clear()

    def _spawn_mode(self, mode: str, threads: int = 4):
        self.stop_workers()
        if mode == "idle":
            return
        if mode == "cpu_4":
            if CPU_STRESS_BIN.exists():
                self._workers.append(subprocess.Popen([str(CPU_STRESS_BIN), "4"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        elif mode == "cpu_high":
            if CPU_STRESS_BIN.exists():
                self._workers.append(subprocess.Popen([str(CPU_STRESS_BIN), str(threads)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        elif mode == "full_load":
            if CPU_STRESS_BIN.exists():
                self._workers.append(subprocess.Popen([str(CPU_STRESS_BIN), str(threads)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            if GPU_STRESS_BIN.exists():
                self._workers.append(subprocess.Popen([str(GPU_STRESS_BIN)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        elif mode == "photo":
            if PHOTO_STRESS_BIN.exists():
                self._workers.append(subprocess.Popen([str(PHOTO_STRESS_BIN)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))

    def start_run(self, preset_id: str = "quick", measure_noise: bool = True, tag_subtitle: str = ""):
        self.stop_run()
        with self.lock:
            if preset_id not in self.presets:
                preset_id = "quick"
            self.preset_id = preset_id
            self.measure_noise = measure_noise
            if tag_subtitle.strip():
                self.tag_subtitle = tag_subtitle.strip()
            steps = self.presets[preset_id]["steps"]
            self.total_duration = sum(s["duration"] for s in steps)
            self.current_step_index = 0
            self.run_start_ts = time.time()
            self.step_start_ts = self.run_start_ts
            self.peak_cpu_temp = 0.0
            self.peak_gpu_temp = 0.0
            self.history = []
            self.state = "running"
            self._stop_event.clear()

        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop_run(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self.stop_workers()
        with self.lock:
            if self.state == "running":
                self.state = "stopped"

    def _run_loop(self):
        steps = self.presets[self.preset_id]["steps"]
        try:
            for idx, step in enumerate(steps):
                if self._stop_event.is_set():
                    break
                with self.lock:
                    self.current_step_index = idx
                    self.step_start_ts = time.time()

                self._spawn_mode(step["mode"], step.get("threads", self.sys_info["ncpu"]))

                step_end = self.step_start_ts + step["duration"]
                while time.time() < step_end:
                    if self._stop_event.is_set():
                        break
                    snap = self.telemetry.get_snapshot()
                    now = time.time()
                    with self.lock:
                        if snap["cpu_temp"] > self.peak_cpu_temp:
                            self.peak_cpu_temp = snap["cpu_temp"]
                        if snap["gpu_temp"] > self.peak_gpu_temp:
                            self.peak_gpu_temp = snap["gpu_temp"]
                        elapsed = now - self.run_start_ts
                        self.history.append({
                            "t": round(elapsed, 1),
                            "step_idx": idx,
                            "step_id": step["id"],
                            "cpu_temp": snap["cpu_temp"],
                            "gpu_temp": snap["gpu_temp"],
                            "chip_power_w": snap["chip_power_w"],
                            "cpu_power_w": snap["cpu_power_w"],
                            "gpu_power_w": snap["gpu_power_w"],
                            "cpu_load_pct": snap["cpu_load_pct"],
                            "gpu_busy_pct": snap["gpu_busy_pct"],
                            "fan0_rpm": snap["fans"][0]["rpm"] if len(snap["fans"]) > 0 else 0,
                            "fan1_rpm": snap["fans"][1]["rpm"] if len(snap["fans"]) > 1 else 0,
                        })
                    self._stop_event.wait(1.0)
        finally:
            self.stop_workers()
            with self.lock:
                if not self._stop_event.is_set() and self.state == "running":
                    self.state = "completed"

    def get_status_payload(self) -> dict:
        snap = self.telemetry.get_snapshot()
        now = time.time()
        with self.lock:
            steps = self.presets[self.preset_id]["steps"]
            step = steps[min(self.current_step_index, len(steps) - 1)]
            if self.state == "running":
                elapsed = min(self.total_duration, max(0.0, now - self.run_start_ts))
                step_elapsed = max(0.0, now - self.step_start_ts)
                step_left = max(0.0, step["duration"] - step_elapsed)
            elif self.state == "completed":
                elapsed = self.total_duration
                step_left = 0.0
            else:
                elapsed = 0.0
                step_left = step["duration"]

            return {
                "state": self.state,
                "preset_id": self.preset_id,
                "measure_noise": self.measure_noise,
                "tag_subtitle": self.tag_subtitle,
                "elapsed_s": round(elapsed, 1),
                "total_duration_s": self.total_duration,
                "current_step_index": self.current_step_index,
                "step_left_s": round(step_left, 1),
                "step": step,
                "steps": steps,
                "peak_cpu_temp": round(self.peak_cpu_temp or snap["cpu_temp"], 1),
                "peak_gpu_temp": round(self.peak_gpu_temp or snap["gpu_temp"], 1),
                "telemetry": snap,
                "history_len": len(self.history),
                "history": self.history[-2400:],
            }

    def export_csv(self) -> str:
        with self.lock:
            rows = list(self.history)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["elapsed_s", "step_idx", "step_id", "cpu_temp_c", "gpu_temp_c", "chip_power_w", "cpu_power_w", "gpu_power_w", "cpu_load_pct", "gpu_busy_pct", "fan0_rpm", "fan1_rpm"])
        for r in rows:
            writer.writerow([
                r["t"], r["step_idx"], r["step_id"], r["cpu_temp"], r["gpu_temp"],
                r["chip_power_w"] if r["chip_power_w"] is not None else "",
                r["cpu_power_w"] if r["cpu_power_w"] is not None else "",
                r["gpu_power_w"] if r["gpu_power_w"] is not None else "",
                r["cpu_load_pct"], r["gpu_busy_pct"], r["fan0_rpm"], r["fan1_rpm"],
            ])
        return buf.getvalue()


SYS_INFO = get_system_info()
TELEMETRY = TelemetryCollector(SYS_INFO["ncpu"])
RUNNER = BenchmarkRunner(SYS_INFO, TELEMETRY)


class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, format, *args):
        pass

    def _send_json(self, data: dict, status: int = HTTPStatus.OK):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/system":
            self._send_json({
                "system": SYS_INFO,
                "presets": {k: {"id": v["id"], "name": v["name"], "total_duration": sum(s["duration"] for s in v["steps"]), "steps": v["steps"]} for k, v in RUNNER.presets.items()},
            })
            return

        if parsed.path == "/api/status":
            self._send_json(RUNNER.get_status_payload())
            return

        if parsed.path == "/api/stream":
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    payload = json.dumps(RUNNER.get_status_payload())
                    self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    time.sleep(1.0)
            except (BrokenPipeError, ConnectionResetError):
                return

        if parsed.path == "/api/export":
            qs = parse_qs(parsed.query)
            fmt = qs.get("format", ["csv"])[0]
            if fmt == "json":
                with RUNNER.lock:
                    data = {"system": SYS_INFO, "preset": RUNNER.preset_id, "history": RUNNER.history}
                body = json.dumps(data, indent=2).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Disposition", "attachment; filename=throttle-run.json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                csv_text = RUNNER.export_csv().encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv")
                self.send_header("Content-Disposition", "attachment; filename=throttle-run.csv")
                self.send_header("Content-Length", str(len(csv_text)))
                self.end_headers()
                self.wfile.write(csv_text)
            return

        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}

        if parsed.path == "/api/run/start":
            RUNNER.start_run(
                preset_id=body.get("preset_id", "quick"),
                measure_noise=bool(body.get("measure_noise", True)),
                tag_subtitle=str(body.get("tag_subtitle", "")),
            )
            self._send_json({"ok": True, "status": RUNNER.get_status_payload()})
            return

        if parsed.path == "/api/run/stop":
            RUNNER.stop_run()
            self._send_json({"ok": True, "status": RUNNER.get_status_payload()})
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)


def cleanup():
    RUNNER.stop_run()
    TELEMETRY.stop()


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    """Suppresses harmless browser disconnect/preconnect reset tracebacks."""

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


def main():
    port = int(os.environ.get("PORT", "8765"))
    atexit.register(cleanup)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    TELEMETRY.start()
    server = QuietThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    mode = "full telemetry (sudo/powermetrics active)" if SYS_INFO["has_powermetrics"] else "standard mode (run with sudo for Wattage)"
    print(f"Throttle Test Dashboard running at http://127.0.0.1:{port} [{mode}]")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        cleanup()
        server.server_close()


if __name__ == "__main__":
    main()
