(() => {
  const $ = (id) => document.getElementById(id);

  let presets = {};
  let lastPayload = null;
  let eventSource = null;

  function fmtMMSS(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
  }

  function fmtM_SS(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${String(r).padStart(2, '0')}`;
  }

  function hexToRgba(hex, alpha) {
    const clean = hex.replace('#', '');
    const r = parseInt(clean.substring(0, 2), 16);
    const g = parseInt(clean.substring(2, 4), 16);
    const b = parseInt(clean.substring(4, 6), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }

  async function initSystem() {
    const res = await fetch('/api/system');
    const data = await res.json();
    presets = data.presets || {};
    const sys = data.system || {};

    $('modelName').textContent = sys.model_name || 'MacBook';
    $('chipName').textContent = sys.chip || 'Apple Silicon';
    $('subtitleTag').textContent = `${sys.ncpu || '?'} cores (${sys.p_cores || '?'}P + ${sys.e_cores || '?'}E)`;

    const presetSel = $('presetSelect');
    presetSel.addEventListener('change', () => {
      if (!lastPayload || lastPayload.state !== 'running') {
        const p = presets[presetSel.value];
        if (p) {
          renderTimeline(p.steps, -1, 'idle');
          $('totalTime').textContent = `/ ${fmtMMSS(p.total_duration)}`;
        }
      }
    });

    if (presets.quick) {
      renderTimeline(presets.quick.steps, -1, 'idle');
      $('totalTime').textContent = `/ ${fmtMMSS(presets.quick.total_duration)}`;
    }
  }

  function renderTimeline(steps, activeIdx, state) {
    const bar = $('timelineBar');
    if (!steps || !steps.length) return;
    const total = steps.reduce((acc, s) => acc + s.duration, 0);

    // Rebuild only if step count/labels changed
    if (bar.children.length !== steps.length || bar.dataset.total !== String(total)) {
      bar.innerHTML = '';
      bar.dataset.total = String(total);
      steps.forEach((step, idx) => {
        const seg = document.createElement('div');
        seg.className = 'timeline-seg';
        seg.style.flexGrow = String(step.duration);
        seg.style.flexBasis = '0';
        seg.style.backgroundColor = step.color;
        seg.innerHTML = `<span class="seg-label">${step.label}</span><span class="seg-dur">${fmtM_SS(step.duration)}</span>`;
        bar.appendChild(seg);
      });
    }

    Array.from(bar.children).forEach((seg, idx) => {
      seg.classList.remove('active', 'done', 'pending');
      if (state === 'running') {
        if (idx < activeIdx) seg.classList.add('done');
        else if (idx === activeIdx) seg.classList.add('active');
        else seg.classList.add('pending');
      } else if (state === 'completed') {
        seg.classList.add('done');
      } else {
        seg.classList.add('pending');
      }
    });
  }

  function updateUI(payload) {
    lastPayload = payload;
    const { state, steps, current_step_index, step, elapsed_s, total_duration_s, step_left_s, peak_cpu_temp, telemetry, measure_noise, history } = payload;

    const isRunning = state === 'running';
    $('startBtn').disabled = isRunning;
    $('stopBtn').disabled = !isRunning;
    $('presetSelect').disabled = isRunning;

    // Noise pill
    const showNoise = isRunning && measure_noise && $('noiseToggle').checked;
    $('noisePill').classList.toggle('hidden', !showNoise);

    // Elapsed
    $('elapsedTime').textContent = fmtMMSS(elapsed_s);
    $('totalTime').textContent = `/ ${fmtMMSS(total_duration_s)}`;

    // Hero Card
    const heroCard = $('heroCard');
    const heroFill = $('heroProgressFill');
    if (isRunning && step) {
      $('stepKicker').textContent = `STEP ${current_step_index + 1} OF ${steps.length}`;
      $('stepKicker').style.color = step.color;
      $('stepTitle').textContent = step.title;
      $('stepSubtitle').textContent = step.subtitle;
      $('stepLeft').textContent = fmtM_SS(step_left_s);

      const pct = step.duration > 0 ? Math.min(100, Math.max(0, ((step.duration - step_left_s) / step.duration) * 100)) : 0;
      heroFill.style.width = `${pct.toFixed(1)}%`;
      heroFill.style.backgroundColor = step.color;
      heroCard.style.borderColor = hexToRgba(step.color, 0.38);
      heroCard.style.background = `linear-gradient(135deg, ${hexToRgba(step.color, 0.22)} 0%, rgba(15, 23, 35, 0.94) 72%)`;
    } else if (state === 'completed') {
      $('stepKicker').textContent = 'RUN COMPLETE';
      $('stepKicker').style.color = '#4ade80';
      $('stepTitle').textContent = 'Benchmark complete';
      $('stepSubtitle').textContent = `Peak CPU ${peak_cpu_temp.toFixed(1)} °C · Export CSV or start a new run.`;
      $('stepLeft').textContent = '0:00';
      heroFill.style.width = '100%';
      heroFill.style.backgroundColor = '#4ade80';
    } else if (state === 'stopped') {
      $('stepKicker').textContent = 'STOPPED';
      $('stepKicker').style.color = '#fbbf24';
      $('stepTitle').textContent = 'Run stopped';
      $('stepSubtitle').textContent = 'All stress workloads terminated safely.';
      $('stepLeft').textContent = '0:00';
      heroFill.style.width = '0%';
    } else {
      $('stepKicker').textContent = `READY · ${steps.length} STEPS`;
      $('stepKicker').style.color = '#7dd3fc';
      $('stepTitle').textContent = 'Ready to benchmark';
      $('stepSubtitle').textContent = 'Select a preset and press Start Run to begin thermal & throttle testing.';
      $('stepLeft').textContent = fmtM_SS(total_duration_s);
      heroFill.style.width = '0%';
    }

    renderTimeline(steps, current_step_index, state);

    // Chip Power
    if (telemetry.chip_power_w !== null && telemetry.chip_power_w !== undefined) {
      $('chipPowerVal').textContent = telemetry.chip_power_w.toFixed(1);
      const cpuW = telemetry.cpu_power_w !== null ? telemetry.cpu_power_w.toFixed(1) : '--';
      const gpuW = telemetry.gpu_power_w !== null ? telemetry.gpu_power_w.toFixed(1) : '--';
      $('chipPowerSub').textContent = `CPU ${cpuW} W · GPU ${gpuW} W`;
      $('chipPowerBar').style.width = `${Math.min(100, (telemetry.chip_power_w / 80) * 100)}%`;
    } else {
      $('chipPowerVal').textContent = '--';
      $('chipPowerSub').textContent = 'Run with sudo for live wattage';
      $('chipPowerBar').style.width = `${Math.min(100, telemetry.cpu_load_pct || 0)}%`;
    }

    // CPU Temp
    $('cpuTempVal').textContent = telemetry.cpu_temp ? telemetry.cpu_temp.toFixed(1) : '--';
    $('cpuTempSub').textContent = `peak this run ${peak_cpu_temp.toFixed(1)} °C · load ${Math.round(telemetry.cpu_load_pct || 0)}%`;
    $('cpuTempBar').style.width = `${Math.min(100, Math.max(0, telemetry.cpu_temp || 0))}%`;

    // GPU Temp
    $('gpuTempVal').textContent = telemetry.gpu_temp ? telemetry.gpu_temp.toFixed(1) : '--';
    $('gpuTempSub').textContent = `GPU busy ${Math.round(telemetry.gpu_busy_pct || 0)}%`;
    $('gpuTempBar').style.width = `${Math.min(100, Math.max(0, telemetry.gpu_temp || 0))}%`;

    // Fans
    const fans = telemetry.fans || [];
    const fansContainer = $('fansContainer');
    const fanlessBadge = $('fanlessBadge');
    if (fans.length === 0) {
      fanlessBadge.style.display = 'block';
      fansContainer.style.display = 'none';
    } else {
      fanlessBadge.style.display = 'none';
      fansContainer.style.display = 'flex';

      const f0 = fans[0];
      const f0MaxText = f0.max_rpm > 0 ? ` · max ${Math.round(f0.max_rpm).toLocaleString()}` : '';
      $('fan0Rpm').textContent = Math.round(f0.rpm).toLocaleString();
      $('fan0Sub').textContent = `${fans.length > 1 ? 'left' : 'fan'} · RPM${f0MaxText}`;
      const f0Icon = $('fan0Icon');
      if (f0.rpm > 50) {
        f0Icon.classList.add('spinning');
        f0Icon.style.setProperty('--spin-dur', `${Math.max(0.18, 2500 / f0.rpm).toFixed(2)}s`);
      } else {
        f0Icon.classList.remove('spinning');
      }

      if (fans.length > 1) {
        const f1 = fans[1];
        const f1MaxText = f1.max_rpm > 0 ? ` · max ${Math.round(f1.max_rpm).toLocaleString()}` : '';
        $('fan1Wrap').style.display = 'flex';
        $('fan1Rpm').textContent = Math.round(f1.rpm).toLocaleString();
        $('fan1Sub').textContent = `right · RPM${f1MaxText}`;
        const f1Icon = $('fan1Icon');
        if (f1.rpm > 50) {
          f1Icon.classList.add('spinning');
          f1Icon.style.setProperty('--spin-dur', `${Math.max(0.18, 2500 / f1.rpm).toFixed(2)}s`);
        } else {
          f1Icon.classList.remove('spinning');
        }
      } else {
        $('fan1Wrap').style.display = 'none';
      }
    }

    // Clock
    $('chartClock').textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

    // Draw Chart
    drawChart(history || [], steps, total_duration_s);
  }

  function drawChart(history, steps, totalDuration) {
    const canvas = $('telemetryChart');
    const rect = canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(300, Math.floor(rect.width));
    const h = Math.max(160, Math.floor(rect.height));

    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }

    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const padL = 42;
    const padR = 14;
    const padT = 10;
    const padB = 22;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const maxT = Math.max(60, totalDuration || 210);

    // 3 vertical bands: Temp (36%), Power (32%), Fans (32%)
    const bandGap = 10;
    const tempH = (plotH - bandGap * 2) * 0.38;
    const powH = (plotH - bandGap * 2) * 0.31;
    const fanH = (plotH - bandGap * 2) * 0.31;

    const tempTop = padT;
    const powTop = tempTop + tempH + bandGap;
    const fanTop = powTop + powH + bandGap;

    // Step background bands
    let accT = 0;
    steps.forEach((step) => {
      const x1 = padL + (accT / maxT) * plotW;
      const x2 = padL + (Math.min(maxT, accT + step.duration) / maxT) * plotW;
      ctx.fillStyle = hexToRgba(step.color, 0.08);
      ctx.fillRect(x1, padT, x2 - x1, plotH);
      accT += step.duration;
    });

    // Helper to draw horizontal grid & labels
    function drawBandGrid(top, height, title, ticks, maxVal) {
      ctx.fillStyle = '#94a3b8';
      ctx.font = '600 10px -apple-system, BlinkMacSystemFont, sans-serif';
      ctx.textAlign = 'left';
      ctx.fillText(title, padL + 6, top + 11);

      ticks.forEach((val) => {
        const y = top + height - (val / maxVal) * height;
        ctx.strokeStyle = 'rgba(148, 163, 184, 0.12)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(padL + plotW, y);
        ctx.stroke();

        ctx.fillStyle = '#64748b';
        ctx.font = '10px -apple-system, BlinkMacSystemFont, sans-serif';
        ctx.textAlign = 'right';
        const label = val >= 1000 ? `${val / 1000}k` : `${val}`;
        ctx.fillText(label, padL - 6, y + 3);
      });
    }

    drawBandGrid(tempTop, tempH, 'TEMPERATURE °C', [40, 70, 100], 110);
    drawBandGrid(powTop, powH, 'POWER W', [0, 50, 100], 100);
    drawBandGrid(fanTop, fanH, 'FANS rpm', [0, 5000, 9000], 9000);

    // X-axis time ticks
    const tickCount = 6;
    ctx.fillStyle = '#64748b';
    ctx.font = '10px -apple-system, BlinkMacSystemFont, sans-serif';
    ctx.textAlign = 'center';
    for (let i = 0; i <= tickCount; i++) {
      const t = (maxT / tickCount) * i;
      const x = padL + (t / maxT) * plotW;
      const label = maxT >= 600 ? `${Math.round(t / 60)} min` : fmtM_SS(t);
      ctx.fillText(label, x, h - 6);
    }

    if (!history.length) return;

    function plotLine(getVal, top, height, maxVal, color, lineWidth = 2) {
      ctx.strokeStyle = color;
      ctx.lineWidth = lineWidth;
      ctx.lineJoin = 'round';
      ctx.beginPath();
      let started = false;
      for (const pt of history) {
        const v = getVal(pt);
        if (v === null || v === undefined) continue;
        const x = padL + (Math.min(maxT, pt.t) / maxT) * plotW;
        const y = top + height - (Math.min(maxVal, Math.max(0, v)) / maxVal) * height;
        if (!started) {
          ctx.moveTo(x, y);
          started = true;
        } else {
          ctx.lineTo(x, y);
        }
      }
      if (started) ctx.stroke();
    }

    plotLine((p) => p.gpu_temp, tempTop, tempH, 110, '#c084fc', 2);
    plotLine((p) => p.cpu_temp, tempTop, tempH, 110, '#fb923c', 2.2);
    plotLine((p) => p.chip_power_w, powTop, powH, 100, '#facc15', 2);
    plotLine((p) => p.fan0_rpm, fanTop, fanH, 9000, '#60a5fa', 2);
    plotLine((p) => p.fan1_rpm, fanTop, fanH, 9000, '#2dd4bf', 1.8);

    // Current time playhead
    const lastT = history[history.length - 1].t;
    const headX = padL + (Math.min(maxT, lastT) / maxT) * plotW;
    ctx.strokeStyle = 'rgba(248, 250, 252, 0.35)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(headX, padT);
    ctx.lineTo(headX, padT + plotH);
    ctx.stroke();
  }

  function connectStream() {
    if (eventSource) eventSource.close();
    eventSource = new EventSource('/api/stream');
    eventSource.onmessage = (ev) => {
      try {
        const payload = JSON.parse(ev.data);
        updateUI(payload);
      } catch (e) {
        console.error(e);
      }
    };
    eventSource.onerror = () => {
      eventSource.close();
      setTimeout(connectStream, 2000);
    };
  }

  $('startBtn').addEventListener('click', async () => {
    const preset_id = $('presetSelect').value;
    const measure_noise = $('noiseToggle').checked;
    await fetch('/api/run/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ preset_id, measure_noise }),
    });
  });

  $('stopBtn').addEventListener('click', async () => {
    await fetch('/api/run/stop', { method: 'POST' });
  });

  $('exportBtn').addEventListener('click', () => {
    window.location.href = '/api/export?format=csv';
  });

  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  }

  $('fullscreenBtn').addEventListener('click', toggleFullscreen);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'f' || e.key === 'F') {
      if (document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'SELECT') {
        toggleFullscreen();
      }
    }
  });

  window.addEventListener('resize', () => {
    if (lastPayload) {
      drawChart(lastPayload.history || [], lastPayload.steps || [], lastPayload.total_duration_s || 210);
    }
  });

  initSystem().then(connectStream);
})();
