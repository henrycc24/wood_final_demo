// Wooden Mirror — Premium Control Panel UI
// Pure WebSocket architecture targeting the Pico W ap_server.cpp

// ANGLES is defined in image_processor.js
const PALETTE_COLORS = [
  '#2a1e16',   // -30° (darkest wood)
  '#4a3222',   //   0° (dark wood)
  '#f4e7d3',   //  30° (brightest)
  '#d6c5af',   //  60° (light)
  '#888078',   //  90° (mid / default)
  '#484440',   // 120° (dark)
  '#1a1816',   // 150° (near black)
];
const WS_MARKER_GRID = 0xFE;

const app = {
  // ─── State ──────────────────────────────────────────────────
  ws: null,
  wsConnected: false,
  wsUrl: `ws://${location.hostname || '192.168.4.1'}:81/`,
  
  selRow: 0,
  selCol: 0,
  selAngle: 4, // 90 degrees
  grid: Array.from({ length: 8 }, () => Array(8).fill(4)),
  
  camTimer: null,
  camFps: 2,
  camAutoSend: true,
  processor: null,
  
  statusLines: [],
  reconnectTimer: null,
  pingTimer: null,

  // ─── Initialization ─────────────────────────────────────────
  init() {
    this.processor = new ImageProcessor();
    this.buildGrid('grid-live', true);
    this.buildGrid('cam-preview', false, 'pcell');
    this.buildPalette();
    this.buildWorkers();
    
    this.bindTabs();
    this.bindButtons();
    
    this.log('System initializing…');
    this.connectWS();
  },

  // ─── DOM & Builders ─────────────────────────────────────────
  $(id) { return document.getElementById(id); },

  bindTabs() {
    document.querySelectorAll('.tab-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.tab-btn').forEach(b => {
          b.classList.remove('active');
          b.setAttribute('aria-selected', 'false');
        });
        document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
        
        btn.classList.add('active');
        btn.setAttribute('aria-selected', 'true');
        const pane = this.$('tab-' + btn.dataset.tab);
        if (pane) pane.classList.add('active');
      });
    });
  },

  buildGrid(containerId, clickable, prefix = 'cell') {
    const g = this.$(containerId);
    if (!g) return;
    g.innerHTML = '';
    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const cell = document.createElement('div');
        cell.className = 'cell';
        cell.id = `${prefix}-${r}-${c}`;
        if (clickable) cell.addEventListener('click', () => this.selectCell(r, c));
        g.appendChild(cell);
      }
    }
    this.renderGrid();
  },

  buildPalette() {
    const p = this.$('palette');
    if (!p) return;
    p.innerHTML = '';
    for (let i = 0; i < 7; i++) {
      const s = document.createElement('div');
      s.className = 'swatch';
      s.style.background = PALETTE_COLORS[i];
      s.textContent = `${ANGLES[i]}°`;
      s.addEventListener('click', () => this.pickAngle(i));
      p.appendChild(s);
    }
    this.pickAngle(4);
  },

  buildWorkers() {
    const container = this.$('workers-grid');
    if (!container) return;
    container.innerHTML = '';
    for (let i = 0; i < 4; i++) {
      const card = document.createElement('div');
      card.className = 'worker-card bad';
      card.id = `worker-${i}`;
      card.innerHTML = `
        <div class="worker-title">Worker ${i}</div>
        <div class="worker-detail">I2C 0x${(0x10 + i).toString(16)} · cols ${i * 2}–${i * 2 + 1}</div>
        <div class="worker-status">OFFLINE</div>
      `;
      container.appendChild(card);
    }
  },

  // ─── Rendering ──────────────────────────────────────────────
  renderGrid() {
    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const cell = this.$(`cell-${r}-${c}`);
        if (!cell) continue;
        const idx = this.grid[r][c] & 7;
        cell.style.background = PALETTE_COLORS[idx];
      }
    }
  },

  refreshSelection() {
    document.querySelectorAll('#grid-live .cell').forEach(c => c.classList.remove('selected'));
    const sel = this.$(`cell-${this.selRow}-${this.selCol}`);
    if (sel) sel.classList.add('selected');
  },

  selectCell(r, c) {
    this.selRow = r;
    this.selCol = c;
    this.grid[r][c] = this.selAngle;
    this.renderGrid();
    this.refreshSelection();
    this.sendText(`set ${r} ${c} ${this.selAngle}`);
  },

  pickAngle(i) {
    this.selAngle = i;
    document.querySelectorAll('.swatch').forEach((s, k) => {
      s.classList.toggle('active', k === i);
    });
    this.refreshSelection();
  },

  // ─── WebSocket Networking ───────────────────────────────────
  connectWS() {
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) return;
    this.setConnState('connecting');
    this.log(`Connecting to ${this.wsUrl}...`);
    
    try {
      this.ws = new WebSocket(this.wsUrl);
      this.ws.binaryType = 'arraybuffer';
    } catch (e) {
      this.toast('WebSocket connection blocked', 'err');
      this.setConnState('disconnected');
      return;
    }

    this.ws.onopen = () => {
      this.wsConnected = true;
      this.setConnState('connected');
      this.toast('Connected to Mirror', 'ok');
      this.log('WebSocket Connected');
      this.sendText('status');
      this.startPing();
    };

    this.ws.onclose = () => {
      this.wsConnected = false;
      this.setConnState('disconnected');
      this.stopPing();
      this.log('WebSocket Disconnected');
      
      if (!this.reconnectTimer) {
        this.reconnectTimer = setTimeout(() => {
          this.reconnectTimer = null;
          this.connectWS();
        }, 2000);
      }
    };

    this.ws.onerror = () => {
      this.log('WebSocket Error');
    };

    this.ws.onmessage = (ev) => {
      if (typeof ev.data === 'string') {
        this.handleText(ev.data);
      } else {
        this.handleBinary(new Uint8Array(ev.data));
      }
    };
  },

  startPing() {
    this.stopPing();
    this.pingTimer = setInterval(() => {
      if (this.wsConnected) this.sendText('ping');
    }, 8000);
  },

  stopPing() {
    if (this.pingTimer) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  },

  sendText(cmd) {
    if (!this.wsConnected) {
      this.toast('Not connected', 'err');
      return false;
    }
    this.ws.send(cmd);
    return true;
  },

  sendBinary(gridArray) {
    if (!this.wsConnected) return false;
    const buf = new Uint8Array(65);
    buf[0] = WS_MARKER_GRID;
    for (let r = 0; r < 8; r++)
      for (let c = 0; c < 8; c++)
        buf[1 + r * 8 + c] = gridArray[r][c] & 7;
    this.ws.send(buf);
    return true;
  },

  // ─── Message Handlers ───────────────────────────────────────
  handleText(data) {
    if (data === 'pong') return;
    
    // Status format: status:frames=10,fails=0,mode=wave,speed=200,clients=1
    if (data.startsWith('status:')) {
      const parts = data.slice(7);
      const fields = {};
      parts.split(',').forEach(kv => {
        const [k, v] = kv.split('=');
        fields[k] = v;
      });
      
      if (fields.mode) {
        const modeBadge = this.$('status-mode-badge');
        if (modeBadge) modeBadge.textContent = `mode: ${fields.mode}`;
        
        // Update pattern highlighting
        document.querySelectorAll('.btn-pattern').forEach(btn => {
          btn.classList.toggle('active-pattern', btn.dataset.pattern === fields.mode);
        });
        
        // Update sweep badge
        const sweepBadge = this.$('sweep-status-badge');
        if (sweepBadge) {
          if (fields.mode === 'sweep') {
            sweepBadge.textContent = 'Sweeping';
            sweepBadge.className = 'badge pulse-badge accent';
          } else {
            sweepBadge.textContent = 'Idle';
            sweepBadge.className = 'badge';
          }
        }
      }
      return;
    }

    // Workers format: workers:0=1,1=1,2=0,3=1
    if (data.startsWith('workers:')) {
      const pairs = data.slice(8).split(',');
      pairs.forEach(entry => {
        const [id, ok] = entry.split('=');
        const card = this.$(`worker-${id}`);
        if (card) {
          const isOk = parseInt(ok) === 1;
          card.className = 'worker-card ' + (isOk ? 'ok' : 'bad');
          card.querySelector('.worker-status').textContent = isOk ? 'ONLINE' : 'OFFLINE';
        }
      });
      return;
    }

    // Echoes / Logs
    this.log(`Controller: ${data}`);
  },

  handleBinary(bytes) {
    // 65-byte broadcast format: [0xFE, 64 bytes of grid]
    if (bytes.length === 65 && bytes[0] === WS_MARKER_GRID) {
      for (let r = 0; r < 8; r++)
        for (let c = 0; c < 8; c++)
          this.grid[r][c] = bytes[1 + r * 8 + c];
      this.renderGrid();
    }
  },

  // ─── UI Actions ─────────────────────────────────────────────
  bindButtons() {
    // Live Control Tab
    this.$('btn-default').addEventListener('click', () => this.sendText('default'));
    this.$('btn-fill-min').addEventListener('click', () => this.sendText('fill 0'));
    this.$('btn-fill-max').addEventListener('click', () => this.sendText('fill 6'));

    // Patterns Tab
    document.querySelectorAll('[data-pattern]').forEach(btn => {
      btn.addEventListener('click', () => {
        const pat = btn.dataset.pattern;
        this.sendText('pattern ' + pat);
      });
    });

    // Sweep 
    this.$('btn-sweep-on').addEventListener('click', () => this.sendText('sweep on'));
    this.$('btn-sweep-off').addEventListener('click', () => this.sendText('sweep off'));

    const speedEl = this.$('pattern-speed');
    if (speedEl) {
      speedEl.addEventListener('input', e => {
        this.$('speed-value').textContent = `${e.target.value}ms`;
      });
      speedEl.addEventListener('change', e => {
        this.sendText('speed ' + e.target.value);
      });
    }

    // Camera Tab
    this.$('cam-connect').addEventListener('click', () => this.startCamera());
    this.$('cam-disconnect').addEventListener('click', () => this.stopCamera());
    
    this.$('cam-fps').addEventListener('input', e => {
      this.camFps = parseInt(e.target.value, 10) || 1;
      this.$('cam-fps-label').textContent = e.target.value;
      if (this.camTimer) this.startCameraLoop();
    });
    this.$('cam-autosend').addEventListener('change', e => {
      this.camAutoSend = e.target.checked;
    });
    this.$('cam-brightness').addEventListener('input', e => this.processor.setBrightness(e.target.value));
    this.$('cam-contrast').addEventListener('input', e => this.processor.setContrast(e.target.value));
    this.$('cam-send-once').addEventListener('click', () => this.captureAndSend(true));

    // System Tab
    this.$('btn-scan').addEventListener('click', () => this.sendText('scan'));
    this.$('btn-status').addEventListener('click', () => this.sendText('status'));
    this.$('btn-blink').addEventListener('click', () => this.sendText('blink 200'));
    this.$('btn-reconnect').addEventListener('click', () => {
      this.toast('Reconnecting…', 'ok');
      this.connectWS();
    });
  },

  // ─── Camera Logic ───────────────────────────────────────────
  // Browser talks only to the controller; the Pico W HTTP GETs the camera
  // (works when direct STA-to-STA from the phone to the camera is blocked).
  async startCamera() {
    const host = this.$('cam-ip').value.trim();
    if (!host) { this.toast('Enter camera IP', 'err'); return; }

    const infoUrl = `/api/cam/info?ip=${encodeURIComponent(host)}`;
    try {
      const res = await fetch(infoUrl, { cache: 'no-store' });
      if (!res.ok) {
        const t = await res.text();
        this.toast(`Camera unreachable via controller (${res.status})`, 'err');
        this.log(`Camera proxy /info failed: ${res.status} ${t.slice(0, 120)}`);
        return;
      }
      const j = await res.json();
      this.log(`Camera /info: ${JSON.stringify(j)}`);
    } catch (e) {
      this.toast('Camera unreachable via controller', 'err');
      this.log(`Camera proxy /info error: ${e}`);
      return;
    }

    this.toast('Camera OK — starting preview', 'ok');
    this.startCameraLoop();
  },

  stopCamera() {
    const img = this.$('cam-stream');
    const placeholder = this.$('cam-placeholder');
    img.onload = null;
    img.onerror = null;
    img.removeAttribute('src');
    img.src = '';
    if (placeholder) placeholder.classList.remove('hidden');
    if (this.camTimer) { clearInterval(this.camTimer); this.camTimer = null; }
  },

  startCameraLoop() {
    if (this.camTimer) clearInterval(this.camTimer);
    const period = Math.max(100, Math.floor(1000 / this.camFps));
    const host = this.$('cam-ip').value.trim();
    if (!host) return;

    const img = this.$('cam-stream');
    const placeholder = this.$('cam-placeholder');

    const poll = () => {
      const url = `/api/cam/snapshot?ip=${encodeURIComponent(host)}&t=${Date.now()}`;
      img.onload = () => {
        if (placeholder) placeholder.classList.add('hidden');
        this.captureAndSend(this.camAutoSend);
      };
      img.onerror = () => {
        this.toast('Camera snapshot failed (see System log)', 'err');
        this.stopCamera();
      };
      img.src = url;
    };

    poll();
    this.camTimer = setInterval(poll, period);
  },

  captureAndSend(shouldSend) {
    const img = this.$('cam-stream');
    if (!img.complete || img.naturalWidth === 0) return;
    
    const processedGrid = this.processor.process(img);
    
    // Update preview grid
    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const pcell = this.$(`pcell-${r}-${c}`);
        if (pcell) pcell.style.background = PALETTE_COLORS[processedGrid[r][c]];
      }
    }
    
    if (shouldSend) {
      this.sendBinary(processedGrid);
    }
  },

  // ─── Utilities ──────────────────────────────────────────────
  setConnState(state) {
    const dot = this.$('conn-dot');
    const label = this.$('conn-label');
    if (!dot || !label) return;
    
    dot.className = 'conn-dot';
    if (state === 'connected') {
      dot.classList.add('ok');
      label.textContent = 'Connected';
    } else if (state === 'connecting') {
      label.textContent = 'Connecting…';
    } else {
      label.textContent = 'Disconnected';
    }
  },

  log(msg) {
    const time = new Date().toLocaleTimeString();
    this.statusLines.push(`[${time}] ${msg}`);
    if (this.statusLines.length > 50) this.statusLines.shift();
    const el = this.$('status-log');
    if (el) {
      el.textContent = this.statusLines.join('\n');
      el.scrollTop = el.scrollHeight;
    }
  },

  toast(msg, kind = '') {
    const t = this.$('toast');
    t.textContent = msg;
    t.className = 'show ' + kind;
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => { t.className = ''; }, 2500);
  }
};

document.addEventListener('DOMContentLoaded', () => app.init());
