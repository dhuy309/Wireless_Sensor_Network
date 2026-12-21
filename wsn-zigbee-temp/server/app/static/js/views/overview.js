// View Tổng quan 5 Node — Áp dụng Tier-2 Viewport Lazy Loading cho biểu đồ mini của từng thẻ Node

import {
  apiFetch,
  decodeFlags,
  escapeHtml,
  fmtAgo,
  fmtHexShort,
  fmtShortTime,
  fmtTemp,
  loadChartJs,
  observeInViewport,
} from '../api.js';

const EXPECTED_DEFAULTS = [
  { node_id: 1, role: 'relay', hops: 1, parent_node_id: 0 },
  { node_id: 2, role: 'relay', hops: 1, parent_node_id: 0 },
  { node_id: 3, role: 'leaf', hops: 2, parent_node_id: 1 },
  { node_id: 4, role: 'leaf', hops: 2, parent_node_id: 2 },
  { node_id: 5, role: 'leaf', hops: 2, parent_node_id: 2 },
];

export async function mount(root, ctx) {
  const cleanups = [];
  const charts = new Map(); // node_id -> Chart instance
  const nodesMap = new Map();
  let gwInfo = null;

  root.innerHTML = `
    <div class="kpi-grid" id="ov-kpis">
      <div class="kpi-card">
        <div class="kpi-label">Node Trực tuyến</div>
        <div class="kpi-value" id="kpi-online">-- / 5</div>
        <div class="kpi-sub" id="kpi-gw-sub">Gateway: đang kiểm tra...</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Nhiệt độ Trung bình</div>
        <div class="kpi-value" id="kpi-avg-temp">-- °C</div>
        <div class="kpi-sub" id="kpi-minmax-temp">Min/Max: --</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Tuyến Đa chặng (&ge; 2-hop)</div>
        <div class="kpi-value" id="kpi-multihop">0 node</div>
        <div class="kpi-sub">Leaf đi qua Relay Router 1 / 2</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Cảnh báo Đang mở</div>
        <div class="kpi-value" id="kpi-alerts">0</div>
        <div class="kpi-sub">Hysteresis 0.5°C &amp; Watchdog mất nút</div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <h2 class="panel-title">Giám sát Thời gian thực Mạng 5 Nút Cảm biến Zigbee</h2>
          <div style="font-size:12px;color:var(--text-muted);margin-top:2px;">
            Node 1–2: <strong>Relay Router</strong> (ESP32-H2, 1-hop) · Node 3–5: <strong>Leaf Sleepy End Device</strong> (ESP32-H2, 2-hop). Biểu đồ mini chỉ nạp khi thẻ cuộn vào khung nhìn.
          </div>
        </div>
        <div class="toolbar">
          <button class="btn btn-sm" id="ov-refresh-btn" type="button">Làm mới</button>
        </div>
      </div>
      <div class="nodes-grid" id="ov-nodes-grid"></div>
    </div>
  `;

  function parentLabel(n) {
    if (n.parent_node_id === 0) return 'Gateway #0 (C6)';
    if (n.parent_node_id) return `Relay #${n.parent_node_id}`;
    if (n.parent_short !== null && n.parent_short !== undefined) return fmtHexShort(n.parent_short);
    return n.role === 'relay' ? 'Gateway #0' : '--';
  }

  function renderKpis() {
    const all = Array.from(nodesMap.values());
    const online = all.filter((n) => n.online);
    const temps = online.map((n) => n.last_temp_c).filter((t) => t !== null && t !== undefined);
    const multiHop = all.filter((n) => (n.hops || 0) >= 2);
    const alertCount = all.reduce((acc, n) => acc + (n.open_alerts ? n.open_alerts.length : 0), 0);

    document.getElementById('kpi-online').textContent = `${online.length} / ${Math.max(5, all.length)}`;
    if (gwInfo) {
      const ch = gwInfo.channel ? `CH ${gwInfo.channel}` : 'CH --';
      const pan = gwInfo.pan_id ? `0x${Number(gwInfo.pan_id).toString(16).toUpperCase()}` : '--';
      document.getElementById('kpi-gw-sub').textContent = `${gwInfo.gw_id} (${gwInfo.online ? 'Online' : 'Chờ sync'}) · PAN ${pan} · ${ch}`;
    }

    if (temps.length > 0) {
      const avg = temps.reduce((a, b) => a + b, 0) / temps.length;
      const mn = Math.min(...temps);
      const mx = Math.max(...temps);
      document.getElementById('kpi-avg-temp').textContent = `${avg.toFixed(2)} °C`;
      document.getElementById('kpi-minmax-temp').textContent = `Thấp nhất ${mn.toFixed(2)}°C · Cao nhất ${mx.toFixed(2)}°C`;
    } else {
      document.getElementById('kpi-avg-temp').textContent = '-- °C';
      document.getElementById('kpi-minmax-temp').textContent = 'Chưa có số đo trực tuyến';
    }

    document.getElementById('kpi-multihop').textContent = `${multiHop.length} node`;
    const alertEl = document.getElementById('kpi-alerts');
    alertEl.textContent = String(alertCount);
    alertEl.style.color = alertCount > 0 ? 'var(--danger)' : 'var(--ok)';
  }

  function cardBadgesHtml(n) {
    const flags = n.last_reading ? decodeFlags(n.last_reading.flags || 0) : [];
    const alerts = (n.open_alerts || []).map(
      (a) => `<span class="pill pill-danger">${escapeHtml(a)}</span>`
    );
    const flagPills = flags
      .filter((f) => f.code !== 'IS_RELAY')
      .map((f) => `<span class="pill ${f.cls}">${escapeHtml(f.code)}</span>`);
    if (alerts.length === 0 && flagPills.length === 0) {
      return `<span class="pill pill-muted">Bình thường</span>`;
    }
    return [...alerts, ...flagPills].join('');
  }

  function updateCardDom(card, n) {
    const hasAlert = (n.open_alerts && n.open_alerts.length > 0);
    card.className = `node-card ${hasAlert ? 'has-alert' : ''} ${!n.online ? 'is-offline' : ''}`;

    const rolePill = n.role === 'relay'
      ? `<span class="pill pill-relay">Relay Router</span>`
      : `<span class="pill pill-accent">Leaf (SED)</span>`;
    const statusPill = n.online
      ? `<span class="pill pill-ok"><span class="dot"></span>Online</span>`
      : `<span class="pill pill-warn"><span class="dot"></span>${n.last_seen_ms ? 'Offline' : 'Chưa kết nối'}</span>`;
    const hopVal = n.hops ? `${n.hops}-hop` : '--';
    const hopCls = (n.hops || 0) >= 2 ? 'pill-accent' : 'pill-muted';

    card.querySelector('[data-slot="header"]').innerHTML = `
      <div>
        <div class="node-title">
          <span>Node #${n.node_id}</span>
          ${rolePill}
          <span class="pill ${hopCls}">${hopVal}</span>
        </div>
        <div class="node-addr mono">
          IEEE: ${escapeHtml(n.ieee || 'chưa ghi nhận')} · Short: ${fmtHexShort(n.short_addr)}
        </div>
      </div>
      <div>${statusPill}</div>
    `;

    card.querySelector('[data-slot="temp"]').innerHTML = `
      <div class="node-temp">
        ${fmtTemp(n.last_temp_c)} <span class="unit">°C</span>
      </div>
      <div class="flag-list">${cardBadgesHtml(n)}</div>
    `;

    card.querySelector('[data-slot="meta"]').innerHTML = `
      <div class="meta-item"><span class="meta-key">Nút cha (Parent)</span><span class="meta-val">${escapeHtml(parentLabel(n))}</span></div>
      <div class="meta-item"><span class="meta-key">RSSI / LQI</span><span class="meta-val mono">${n.rssi ?? '--'} dBm / ${n.lqi ?? '--'}</span></div>
      <div class="meta-item"><span class="meta-key">Chu kỳ gửi</span><span class="meta-val">${n.period_s ?? 30} s</span></div>
      <div class="meta-item"><span class="meta-key">Thấy lần cuối</span><span class="meta-val">${escapeHtml(fmtAgo(n.last_seen_ms))}</span></div>
    `;
  }

  async function lazyLoadMiniChart(nodeId, wrapEl) {
    try {
      const [Chart, series] = await Promise.all([
        loadChartJs(),
        apiFetch(`/api/v1/nodes/${nodeId}/series?max_points=50`),
      ]);
      if (!wrapEl.isConnected) return;
      const pts = series.points || [];
      wrapEl.innerHTML = `<canvas></canvas>`;
      const canvas = wrapEl.querySelector('canvas');
      const color = (nodesMap.get(nodeId)?.role === 'relay') ? '#a78bfa' : '#38bdf8';

      const chart = new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: {
          labels: pts.map((p) => fmtShortTime(p.ts_ms)),
          datasets: [{
            data: pts.map((p) => p.avg_c),
            borderColor: color,
            backgroundColor: color + '22',
            borderWidth: 1.8,
            pointRadius: 0,
            fill: true,
            tension: 0.3,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          plugins: { legend: { display: false }, tooltip: { enabled: true } },
          scales: {
            x: { display: false },
            y: {
              ticks: { color: '#94a3b8', maxTicksLimit: 3, font: { size: 10 } },
              grid: { color: 'rgba(148,163,184,0.12)' },
            },
          },
        },
      });
      charts.set(nodeId, chart);
    } catch {
      wrapEl.innerHTML = `<div class="mini-chart-placeholder">Chưa có chuỗi nhiệt độ</div>`;
    }
  }

  function ensureCard(n) {
    const grid = document.getElementById('ov-nodes-grid');
    let card = grid.querySelector(`[data-node-id="${n.node_id}"]`);
    if (!card) {
      card = document.createElement('div');
      card.dataset.nodeId = String(n.node_id);
      card.innerHTML = `
        <div class="node-card-top" data-slot="header"></div>
        <div class="node-temp-row" data-slot="temp"></div>
        <div class="node-meta-grid" data-slot="meta"></div>
        <div class="mini-chart-wrap" data-slot="chart">
          <div class="mini-chart-placeholder">Cuộn tới thẻ để nạp biểu đồ (Lazy Viewport)...</div>
        </div>
      `;
      card.addEventListener('click', () => {
        location.hash = `#/node/${n.node_id}`;
      });
      grid.appendChild(card);

      const chartWrap = card.querySelector('[data-slot="chart"]');
      const stopObs = observeInViewport(card, () => lazyLoadMiniChart(n.node_id, chartWrap));
      cleanups.push(stopObs);
    }
    updateCardDom(card, n);
  }

  async function loadAll() {
    const [nodesRes, topoRes] = await Promise.all([
      apiFetch('/api/v1/nodes'),
      apiFetch('/api/v1/topology').catch(() => null),
    ]);
    if (topoRes && topoRes.gateway) {
      gwInfo = topoRes.gateway;
    }

    nodesMap.clear();
    for (const def of EXPECTED_DEFAULTS) {
      nodesMap.set(def.node_id, {
        ...def,
        online: false,
        last_temp_c: null,
        open_alerts: [],
        period_s: 30,
      });
    }
    for (const item of (nodesRes.items || [])) {
      nodesMap.set(item.node_id, item);
    }

    const sorted = Array.from(nodesMap.values()).sort((a, b) => a.node_id - b.node_id);
    for (const n of sorted) {
      ensureCard(n);
    }
    renderKpis();
  }

  document.getElementById('ov-refresh-btn')?.addEventListener('click', () => loadAll());

  cleanups.push(
    ctx.liveSocket.on('node', (n) => {
      if (!n || !n.node_id) return;
      nodesMap.set(n.node_id, n);
      ensureCard(n);
      renderKpis();
    }),
    ctx.liveSocket.on('reading', (r) => {
      if (!r || !r.node_id) return;
      const chart = charts.get(r.node_id);
      if (chart && r.temp_c !== null && r.temp_c !== undefined) {
        chart.data.labels.push(fmtShortTime(r.gw_rx_ms));
        chart.data.datasets[0].data.push(r.temp_c);
        if (chart.data.labels.length > 50) {
          chart.data.labels.shift();
          chart.data.datasets[0].data.shift();
        }
        chart.update('none');
      }
    })
  );

  await loadAll();

  return () => {
    for (const fn of cleanups) fn();
    for (const ch of charts.values()) ch.destroy();
    charts.clear();
  };
}
