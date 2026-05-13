// Wooden Mirror — Control Panel UI
// Talks WebSocket to the controller Pico W on ws://<host>:81.
// All persistent state lives on the firmware: this file just renders
// the live grid, sends commands, and animates client-driven patterns.

const ANGLES = [30, 60, 90, 120, 150];
const WS_MARKER_GRID = 0xFE;
const ANIM_INTERVAL_MS = 100;
const HEARTBEAT_MS = 8000;

// On the Pico the UI is served from http://192.168.4.1, and WS is on
// the same host port 81. When opened from a mock server (testing),
// fall back to the same host/port the page came from.
function wsUrl() {
  if (location.protocol === 'file:') return 'ws://localhost:8081';
  if (location.port && location.port !== '80')
    return `ws://${location.hostname}:${location.port}`;
  return `ws://${location.hostname}:81`;
}

const state = {
  ws: null,
  connected: false,
  cameraOn: false,
  sweepOn: false,
  liveGrid: Array.from({ length: 8 }, () => Array(8).fill(90)),
  patternsGrid: Array.from({ length: 8 }, () => Array(8).fill(90)),
  animTimer: null,
  animFn: null,
  animT: 0,
  reconnectTimer: null,
};

// ── DOM helpers ───────────────────────────────────────────────
function $(id) { return document.getElementById(id); }
function el(tag, cls) { const e = document.createElement(tag); if (cls) e.className = cls; return e; }

function buildGrid(containerId, clickable) {
  const c = $(containerId);
  c.innerHTML = '';
  for (let r = 0; r < 8; r++) {
    for (let cc = 0; cc < 8; cc++) {
      const cell = el('div', 'cell a-90');
      cell.dataset.r = r;
      cell.dataset.c = cc;
      cell.id = `${containerId}-${r}-${cc}`;
      if (clickable) cell.addEventListener('click', () => cyclePatternsCell(r, cc));
      c.appendChild(cell);
    }
  }
}

function buildLegend() {
  const labels = [
    ['30° bright', 'a-30'],
    ['60°', 'a-60'],
    ['90° flat', 'a-90'],
    ['120°', 'a-120'],
    ['150° dark', 'a-150'],
  ];
  document.querySelectorAll('.legend').forEach(container => {
    container.innerHTML = '';
    for (const [label, klass] of labels) {
      const wrap = el('span');
      const sw = el('span', `swatch ${klass}`);
      sw.classList.add('cell');
      wrap.appendChild(sw);
      const t = document.createTextNode(' ' + label);
      wrap.appendChild(t);
      container.appendChild(wrap);
    }
  });
}

function angleToClass(a) {
  // snap to nearest valid angle
  let best = ANGLES[0], diff = Math.abs(a - ANGLES[0]);
  for (const v of ANGLES) {
    const d = Math.abs(a - v);
    if (d < diff) { best = v; diff = d; }
  }
  return `a-${best}`;
}

function renderGrid(containerId, grid, activeRC) {
  for (let r = 0; r < 8; r++) {
    for (let c = 0; c < 8; c++) {
      const cell = $(`${containerId}-${r}-${c}`);
      if (!cell) continue;
      const klass = angleToClass(grid[r][c]);
      // Replace any existing a-* class
      cell.className = 'cell ' + klass;
      if (activeRC && activeRC.r === r && activeRC.c === c) {
        cell.classList.add('active');
      }
    }
  }
}

function findActiveCell(grid) {
  // The firmware sweep sets one cell to a non-90 value; find it
  for (let r = 0; r < 8; r++)
    for (let c = 0; c < 8; c++)
      if (grid[r][c] !== 90) return { r, c };
  return null;
}

// ── Toast ─────────────────────────────────────────────────────
function toast(msg, kind = '') {
  const t = el('div', 't ' + kind);
  t.textContent = msg;
  $('toast').appendChild(t);
  setTimeout(() => t.remove(), 2200);
}

// ── WebSocket ─────────────────────────────────────────────────
function connect() {
  if (state.ws && state.ws.readyState <= WebSocket.OPEN) return;
  const url = wsUrl();
  setConnUI(false, 'connecting…');
  try {
    state.ws = new WebSocket(url);
    state.ws.binaryType = 'arraybuffer';
  } catch (e) {
    toast('WebSocket error: ' + e.message, 'warn');
    return;
  }

  state.ws.onopen = () => {
    state.connected = true;
    setConnUI(true, location.host || 'mock');
    state.ws.send('status');
    schedulePing();
  };

  state.ws.onmessage = (ev) => {
    if (typeof ev.data === 'string') return handleText(ev.data);
    handleBinary(new Uint8Array(ev.data));
  };

  state.ws.onclose = () => {
    state.connected = false;
    setConnUI(false, 'disconnected');
    if (!state.reconnectTimer) {
      state.reconnectTimer = setTimeout(() => {
        state.reconnectTimer = null;
        connect();
      }, 2000);
    }
  };

  state.ws.onerror = () => { /* will close shortly */ };
}

function setConnUI(ok, label) {
  const dot = $('dot');
  if (ok) dot.classList.add('ok'); else dot.classList.remove('ok');
  $('conn-text').textContent = label;
}

let pingTimer = null;
function schedulePing() {
  if (pingTimer) clearInterval(pingTimer);
  pingTimer = setInterval(() => {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) state.ws.send('ping');
  }, HEARTBEAT_MS);
}

function sendText(cmd) {
  if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
    toast('Not connected', 'warn'); return false;
  }
  state.ws.send(cmd);
  return true;
}

function sendGridBinary(grid) {
  if (!state.ws || state.ws.readyState !== WebSocket.OPEN) return false;
  const buf = new Uint8Array(65);
  buf[0] = WS_MARKER_GRID;
  let i = 1;
  for (let r = 0; r < 8; r++)
    for (let c = 0; c < 8; c++)
      buf[i++] = grid[r][c];
  state.ws.send(buf);
  return true;
}

// ── Server messages ───────────────────────────────────────────
function updateCamPills(t) {
  const linkMatch = /camlink=(\w+)/.exec(t);
  const camMatch  = /cam=(on|off)/.exec(t);
  const framesMatch = /frames=(\d+)/.exec(t);

  const link = linkMatch ? linkMatch[1] : 'off';
  const cam  = camMatch ? camMatch[1] : 'off';
  const pill = $('cam-status');
  if (pill) {
    let label = 'Camera: off';
    let kind  = '';
    if (cam === 'on') {
      if (link === 'streaming') {
        label = 'Camera: streaming'; kind = 'ok';
      } else if (link === 'subscribing' || link === 'waiting') {
        label = 'Camera: subscribing…'; kind = 'subbing';
      } else if (link === 'timeout') {
        label = 'Camera: timeout'; kind = 'warn';
      } else {
        label = 'Camera: ' + link; kind = 'subbing';
      }
    }
    pill.textContent = label;
    pill.className = 'pill ' + kind;
  }
  const frames = $('frames-status');
  if (frames && framesMatch) {
    frames.textContent = `Frames: ${framesMatch[1]}`;
  }
}

function handleText(t) {
  if (t === 'pong') return;
  if (t.startsWith('status:')) {
    $('status').textContent = t.replace(/,/g, '\n');
    const camMatch = /cam=(on|off)/.exec(t);
    if (camMatch) updateCamButton(camMatch[1] === 'on');
    const swMatch = /sweep=(on|off)/.exec(t);
    if (swMatch) state.sweepOn = swMatch[1] === 'on';
    updateCamPills(t);
    return;
  }
  if (t === 'sweep:done') {
    toast('Sweep complete', 'ok');
    state.sweepOn = false;
    return;
  }
  if (t.startsWith('ok:cam:on'))  { updateCamButton(true);  toast('Camera mirror ON', 'ok'); return; }
  if (t.startsWith('ok:cam:off')) { updateCamButton(false); toast('Camera mirror OFF'); return; }
  if (t.startsWith('ok:sweep:start')) { state.sweepOn = true;  toast('Sweep started', 'ok'); return; }
  if (t.startsWith('ok:sweep:stop'))  { state.sweepOn = false; toast('Sweep stopped'); return; }
  if (t.startsWith('ok:reset')) { toast('Reset to 90°', 'ok'); return; }
}

function handleBinary(bytes) {
  if (bytes.length === 65 && bytes[0] === WS_MARKER_GRID) {
    for (let r = 0; r < 8; r++)
      for (let c = 0; c < 8; c++)
        state.liveGrid[r][c] = bytes[1 + r * 8 + c];
    const active = state.sweepOn ? findActiveCell(state.liveGrid) : null;
    renderGrid('grid-live', state.liveGrid, active);
    renderGrid('grid-sweep', state.liveGrid, active);
  }
}

// ── Tabs ──────────────────────────────────────────────────────
document.querySelectorAll('.tab').forEach(b => {
  b.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(x => x.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(x => x.classList.remove('active'));
    b.classList.add('active');
    $('tab-' + b.dataset.tab).classList.add('active');
  });
});

// ── Live tab: Connect Camera toggle ───────────────────────────
function updateCamButton(on) {
  state.cameraOn = on;
  const b = $('btn-cam');
  if (on) {
    b.textContent = 'Disconnect Camera';
    b.classList.remove('off'); b.classList.add('on');
  } else {
    b.textContent = 'Connect Camera';
    b.classList.remove('on'); b.classList.add('off');
  }
}

$('btn-cam').addEventListener('click', () => {
  stopAnim();
  sendText(state.cameraOn ? 'cam:off' : 'cam:on');
});

$('btn-reset').addEventListener('click', () => {
  stopAnim();
  sendText('reset');
});

// ── Patterns tab ──────────────────────────────────────────────
function cyclePatternsCell(r, c) {
  stopAnim();
  const cur = state.patternsGrid[r][c];
  const idx = ANGLES.indexOf(cur);
  state.patternsGrid[r][c] = ANGLES[(idx + 1) % ANGLES.length];
  renderGrid('grid-patterns', state.patternsGrid);
  sendGridBinary(state.patternsGrid);
}

function patFill(angle) {
  state.patternsGrid = Array.from({ length: 8 }, () => Array(8).fill(angle));
}
function patChecker() {
  state.patternsGrid = Array.from({ length: 8 }, (_, r) =>
    Array.from({ length: 8 }, (_, c) => (r + c) % 2 ? 30 : 150)
  );
}
function patGradient() {
  state.patternsGrid = Array.from({ length: 8 }, (_, r) =>
    Array.from({ length: 8 }, (_, c) => {
      const t = (r + c) / 14;
      return ANGLES[Math.min(4, Math.floor(t * 5))];
    })
  );
}
function patRandom() {
  state.patternsGrid = Array.from({ length: 8 }, () =>
    Array.from({ length: 8 }, () => ANGLES[Math.floor(Math.random() * 5)])
  );
}

// Animated patterns: each takes a phase t (seconds since start) and returns 8x8 grid
function animDiagonalWave(t) {
  // bright band moves diagonally (+row+col)
  return Array.from({ length: 8 }, (_, r) =>
    Array.from({ length: 8 }, (_, c) => {
      const phase = ((r + c) / 8 - t * 0.6) * Math.PI * 2;
      const v = Math.sin(phase);
      const idx = Math.max(0, Math.min(4, Math.round(2 + 2 * v)));
      return ANGLES[idx];
    })
  );
}
function animSlidingGradient(t) {
  return Array.from({ length: 8 }, (_, r) =>
    Array.from({ length: 8 }, (_, c) => {
      const x = ((c - t * 4) % 8 + 8) % 8;
      const idx = Math.min(4, Math.floor((x / 7) * 5));
      return ANGLES[idx];
    })
  );
}
function animRipple(t) {
  return Array.from({ length: 8 }, (_, r) =>
    Array.from({ length: 8 }, (_, c) => {
      const dx = c - 3.5, dy = r - 3.5;
      const d = Math.sqrt(dx * dx + dy * dy);
      const v = Math.sin(d * 1.4 - t * 4);
      const idx = Math.max(0, Math.min(4, Math.round(2 + 2 * v)));
      return ANGLES[idx];
    })
  );
}

function startAnim(fn) {
  stopAnim();
  state.animFn = fn;
  state.animT = 0;
  state.animTimer = setInterval(() => {
    state.animT += ANIM_INTERVAL_MS / 1000;
    state.patternsGrid = state.animFn(state.animT);
    renderGrid('grid-patterns', state.patternsGrid);
    sendGridBinary(state.patternsGrid);
  }, ANIM_INTERVAL_MS);
}

function stopAnim() {
  if (state.animTimer) clearInterval(state.animTimer);
  state.animTimer = null;
  state.animFn = null;
}

document.querySelectorAll('[data-pat]').forEach(b => {
  b.addEventListener('click', () => {
    const k = b.dataset.pat;
    switch (k) {
      case 'off':      stopAnim(); patFill(90); break;
      case 'bright':   stopAnim(); patFill(30); break;
      case 'dark':     stopAnim(); patFill(150); break;
      case 'checker':  stopAnim(); patChecker(); break;
      case 'gradient': stopAnim(); patGradient(); break;
      case 'random':   stopAnim(); patRandom(); break;
      case 'anim-wave':     startAnim(animDiagonalWave); return;
      case 'anim-gradient': startAnim(animSlidingGradient); return;
      case 'anim-ripple':   startAnim(animRipple); return;
      case 'stop':     stopAnim(); patFill(90); break;
    }
    renderGrid('grid-patterns', state.patternsGrid);
    sendGridBinary(state.patternsGrid);
  });
});

// ── Sweep tab ─────────────────────────────────────────────────
$('btn-sweep-start').addEventListener('click', () => {
  stopAnim();
  if (sendText('sweep:start')) state.sweepOn = true;
});
$('btn-sweep-stop').addEventListener('click', () => {
  if (sendText('sweep:stop')) state.sweepOn = false;
});

const speed = $('sweep-speed');
const speedVal = $('sweep-speed-val');
speed.addEventListener('input', () => {
  speedVal.textContent = `${speed.value} ms`;
});
speed.addEventListener('change', () => {
  sendText(`sweep:speed:${speed.value}`);
});

// ── Boot ──────────────────────────────────────────────────────
buildGrid('grid-live', false);
buildGrid('grid-patterns', true);
buildGrid('grid-sweep', false);
buildLegend();
updateCamButton(false);
connect();
