// app.js — Wooden Mirror control panel (lives on the controller Pico 2W).
//
// Talks to the controller over WebSocket on port 81.
// Talks to the camera Pico over plain HTTP (MJPEG <img>) directly.

// SG90 hardware degrees — five palette indices 0..4 (matches controller/worker firmware).
const ANGLES = [30, 60, 90, 120, 150];
const PALETTE_COLORS = ['#ffffff', '#bfbfbf', '#7f7f7f', '#3f3f3f', '#000000'];

const app = {
  ws: null,
  wsUrl: `ws://${location.hostname || '192.168.4.1'}:81/`,
  apiBase: `http://${location.hostname || '192.168.4.1'}`,
  pollTimer: null,
  pollMs: 1500,
  selRow: 0, selCol: 0, selAngle: 2,
  grid: Array.from({ length: 8 }, () => Array(8).fill(2)),
  camTimer: null,
  camFps: 3,
  camAutoSend: true,
  processor: null,
  reconnectAttempts: 0,

  init() {
    this.processor = new ImageProcessor();
    this.buildGrid();
    this.buildPalette();
    this.buildPreviewGrid();
    this.bindTabs();
    this.bindButtons();
    this.connect();
  },

  // ───── tabs ─────
  bindTabs() {
    document.querySelectorAll('.tab').forEach(b => {
      b.addEventListener('click', () => {
        document.querySelectorAll('.tab').forEach(x => x.classList.remove('active'));
        document.querySelectorAll('.tab-pane').forEach(x => x.classList.remove('active'));
        b.classList.add('active');
        document.getElementById('tab-' + b.dataset.tab).classList.add('active');
      });
    });
  },

  // ───── grid ─────
  buildGrid() {
    const g = document.getElementById('grid');
    g.innerHTML = '';
    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const cell = document.createElement('div');
        cell.className = 'cell';
        cell.dataset.row = r;
        cell.dataset.col = c;
        cell.id = `cell-${r}-${c}`;
        cell.addEventListener('click', () => this.selectCell(r, c));
        g.appendChild(cell);
      }
    }
    this.renderGrid();
    this.refreshSelection();
  },
  buildPreviewGrid() {
    const g = document.getElementById('cam-preview');
    g.innerHTML = '';
    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const cell = document.createElement('div');
        cell.className = 'cell';
        cell.id = `pcell-${r}-${c}`;
        cell.style.background = PALETTE_COLORS[2];
        g.appendChild(cell);
      }
    }
  },
  buildPalette() {
    const p = document.getElementById('palette');
    p.innerHTML = '';
    for (let i = 0; i < ANGLES.length; i++) {
      const s = document.createElement('div');
      s.className = 'swatch';
      s.style.background = PALETTE_COLORS[i];
      s.textContent = `${ANGLES[i]}\u00b0`;
      s.addEventListener('click', () => this.pickAngle(i));
      p.appendChild(s);
    }
    this.pickAngle(2);
  },
  renderGrid() {
    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const cell = document.getElementById(`cell-${r}-${c}`);
        const idx = this.grid[r][c];
        cell.style.background = PALETTE_COLORS[idx];
        cell.dataset.angle = `${ANGLES[idx]}\u00b0`;
      }
    }
    document.getElementById('footer-grid').textContent =
      `Grid sum=${this.grid.flat().reduce((a, b) => a + b, 0)}`;
  },
  refreshSelection() {
    document.querySelectorAll('.cell').forEach(c => c.classList.remove('selected'));
    const sel = document.getElementById(`cell-${this.selRow}-${this.selCol}`);
    if (sel) sel.classList.add('selected');
    document.getElementById('cells-status').textContent =
      `Selected: row ${this.selRow}, col ${this.selCol} \u2014 angle ${ANGLES[this.selAngle]}\u00b0`;
  },
  selectCell(r, c) {
    this.selRow = r; this.selCol = c;
    this.grid[r][c] = this.selAngle;
    this.renderGrid();
    this.refreshSelection();
    this.send(`set ${r} ${c} ${this.selAngle}`);
  },
  pickAngle(i) {
    this.selAngle = i;
    document.querySelectorAll('.swatch').forEach((s, k) => {
      s.classList.toggle('active', k === i);
    });
    this.refreshSelection();
  },

  bindButtons() {
    document.getElementById('btn-default').addEventListener('click', () => {
      this.fillAll(2); this.send('default');
    });
    document.getElementById('btn-fill-min').addEventListener('click', () => {
      this.fillAll(0); this.send('fill 0');
    });
    document.getElementById('btn-fill-max').addEventListener('click', () => {
      this.fillAll(4); this.send('fill 4');
    });
    document.querySelectorAll('[data-pattern]').forEach(b => {
      b.addEventListener('click', () => this.send('pattern ' + b.dataset.pattern));
    });
    document.getElementById('pattern-speed').addEventListener('input', e => {
      document.getElementById('pattern-speed-label').textContent = `${e.target.value} ms / step`;
      this.send('speed ' + e.target.value);
    });
    document.getElementById('btn-sweep-on').addEventListener('click', () => {
      this.send('sweep on');
      document.getElementById('sweep-status').textContent = 'Sweep started.';
    });
    document.getElementById('btn-sweep-off').addEventListener('click', () => {
      this.send('sweep off');
      document.getElementById('sweep-status').textContent = 'Sweep stopped.';
    });
    document.getElementById('btn-scan').addEventListener('click', () => this.send('scan'));
    document.getElementById('btn-status').addEventListener('click', () => this.send('status'));
    document.getElementById('btn-blink').addEventListener('click', () => this.send('blink 200'));
    document.getElementById('reconnect').addEventListener('click', () => this.connect(true));

    document.getElementById('cam-connect').addEventListener('click', () => this.startCamera());
    document.getElementById('cam-disconnect').addEventListener('click', () => this.stopCamera());
    document.getElementById('cam-fps').addEventListener('input', e => {
      this.camFps = parseInt(e.target.value, 10) || 1;
      document.getElementById('cam-fps-label').textContent = e.target.value;
      if (this.camTimer) this.startCameraLoop();
    });
    document.getElementById('cam-autosend').addEventListener('change', e => {
      this.camAutoSend = e.target.checked;
    });
    document.getElementById('cam-brightness').addEventListener('input', e => this.processor.setBrightness(e.target.value));
    document.getElementById('cam-contrast').addEventListener('input', e => this.processor.setContrast(e.target.value));
    document.getElementById('cam-send-once').addEventListener('click', () => this.captureAndSend(true));
  },
  fillAll(idx) {
    for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) this.grid[r][c] = idx;
    this.renderGrid();
  },

  // ───── WebSocket ─────
  connect(force = false) {
    if (this.ws && !force && this.ws.readyState <= 1) return;
    if (this.ws) try { this.ws.close(); } catch (e) {}
    this.toast('Connecting to controller...', 'ok');
    this.ws = new WebSocket(this.wsUrl);
    this.ws.binaryType = 'arraybuffer';
    this.ws.onopen = () => {
      this.reconnectAttempts = 0;
      this.stopHttpPolling();
      this.setConn(true);
      this.toast('Connected', 'ok');
      this.send('status');
    };
    this.ws.onclose = () => {
      this.setConn(false);
      this.reconnectAttempts++;
      const wait = Math.min(8000, 1000 * this.reconnectAttempts);
      setTimeout(() => this.connect(true), wait);
    };
    this.ws.onerror = () => {
      this.toast('WebSocket error — using HTTP fallback', 'err');
      this.startHttpPolling();
    };
    this.ws.onmessage = e => this.onMessage(e.data);
    // If WS isn't open within 2.5s (e.g. captive-portal browser blocks port 81),
    // start the HTTP polling fallback so the UI works regardless.
    setTimeout(() => {
      if (!this.ws || this.ws.readyState !== 1) this.startHttpPolling();
    }, 2500);
  },
  setConn(ok) {
    document.getElementById('dot').classList.toggle('ok', ok);
    const label = ok ? `Connected (${this.wsUrl})`
                     : (this.pollTimer ? `HTTP fallback (polling ${this.apiBase}/api/status)` : 'Disconnected');
    document.getElementById('conn-text').textContent = label;
  },
  send(cmd) {
    if (this.ws && this.ws.readyState === 1) { this.ws.send(cmd); return true; }
    // Fallback: HTTP GET /api/cmd?c=...
    fetch(`${this.apiBase}/api/cmd?c=${encodeURIComponent(cmd)}`).catch(() => {});
    return true;
  },
  sendBinary(grid) {
    if (this.ws && this.ws.readyState === 1) {
      const buf = new Uint8Array(65);
      buf[0] = 0xFE;
      for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) buf[1 + r * 8 + c] = grid[r][c] & 7;
      this.ws.send(buf);
      return true;
    }
    return false;   // binary frame is WS-only (camera HTTP fallback would be too heavy)
  },
  startHttpPolling() {
    if (this.pollTimer) return;
    this.setConn(false);
    this.pollTimer = setInterval(() => this.pollStatus(), this.pollMs);
    this.pollStatus();
  },
  stopHttpPolling() {
    if (this.pollTimer) { clearInterval(this.pollTimer); this.pollTimer = null; }
  },
  async pollStatus() {
    try {
      const r = await fetch(`${this.apiBase}/api/status`, { cache: 'no-store' });
      if (!r.ok) return;
      const j = await r.json();
      if (j.grid && j.grid.length === 8) {
        for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) this.grid[r][c] = (j.grid[r][c] | 0) & 7;
        this.renderGrid();
      }
      const wstr = (j.workers || []).map((v, i) => `${i}=${v}`).join(',');
      this.renderWorkers(wstr);
      const sstr = `frames=${j.frames},fails=${j.fails},mode=${j.mode},clients=${j.clients}`;
      document.getElementById('status-out').textContent = sstr;
    } catch (e) {}
  },
  onMessage(data) {
    if (typeof data !== 'string') return;
    if (data.startsWith('grid:')) {
      const bytes = data.slice(5).split(',').map(s => parseInt(s, 10));
      if (bytes.length === 64) {
        for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) this.grid[r][c] = bytes[r * 8 + c] & 7;
        this.renderGrid();
      }
      return;
    }
    if (data.startsWith('status:')) {
      document.getElementById('status-out').textContent = data.slice(7);
      return;
    }
    if (data.startsWith('workers:')) {
      this.renderWorkers(data.slice(8));
      return;
    }
    if (data.startsWith('sweep:')) {
      document.getElementById('sweep-status').textContent = 'Sweep at ' + data.slice(6);
      return;
    }
    document.getElementById('status-out').textContent = data;
  },
  renderWorkers(s) {
    const w = document.getElementById('workers');
    w.innerHTML = '';
    s.split(',').forEach((entry, i) => {
      const [id, ok] = entry.split('=');
      const el = document.createElement('div');
      el.className = 'worker ' + (ok === '1' ? 'ok' : 'bad');
      el.textContent = `Worker ${id} (0x${(0x10 + parseInt(id, 10)).toString(16)}) cols ${id*2}-${id*2+1} ${ok === '1' ? 'ONLINE' : 'OFFLINE'}`;
      w.appendChild(el);
    });
  },

  // ───── camera ─────
  startCamera() {
    const ip = document.getElementById('cam-ip').value.trim();
    if (!ip) { this.toast('Enter camera IP', 'err'); return; }
    const img = document.getElementById('cam-stream');
    img.src = `http://${ip}/stream?t=${Date.now()}`;
    img.onerror = () => this.toast('Camera not reachable', 'err');
    this.toast('Camera connected', 'ok');
    this.startCameraLoop();
  },
  stopCamera() {
    const img = document.getElementById('cam-stream');
    img.removeAttribute('src');
    img.src = '';
    if (this.camTimer) { clearInterval(this.camTimer); this.camTimer = null; }
    this.toast('Camera disconnected', 'ok');
  },
  startCameraLoop() {
    if (this.camTimer) clearInterval(this.camTimer);
    const period = Math.max(100, Math.floor(1000 / this.camFps));
    this.camTimer = setInterval(() => this.captureAndSend(this.camAutoSend), period);
  },
  captureAndSend(send) {
    const img = document.getElementById('cam-stream');
    if (!img.complete || img.naturalWidth === 0) return;
    const grid = this.processor.process(img);
    for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
      document.getElementById(`pcell-${r}-${c}`).style.background = PALETTE_COLORS[grid[r][c]];
    }
    if (send) this.sendBinary(grid);
  },

  // ───── toast ─────
  toast(msg, kind = '') {
    const t = document.getElementById('toast');
    t.textContent = msg;
    t.className = 'show ' + kind;
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => { t.className = ''; }, 2000);
  },
};

document.addEventListener('DOMContentLoaded', () => app.init());
