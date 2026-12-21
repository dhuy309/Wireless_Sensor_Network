// View Thống kê Chất lượng Mạng (PDR theo gap seq, RSSI/LQI, Retry & RTT Ping cho bài đo T2, T3, T4, T5)

import {
  apiFetch,
  downloadExport,
  escapeHtml,
  fmtTime,
  loadChartJs,
  showToast,
} from '../api.js';

export async function mount(root, ctx) {
  let rangeMs = 0; // Mặc định toàn bộ phiên đo
  let pingNode = '';
  let pdrChart = null;
  const cleanups = [];

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h2 class="panel-title">Đánh giá Chất lượng Mạng Không dây (PDR &amp; Vô tuyến)</h2>
          <div style="font-size:12px;color:var(--text-muted);margin-top:2px;">
            PDR được tính chính xác dựa trên khoảng trống số thứ tự gói <code>seq</code> trong từng phiên <code>boot_id</code> (expected = max_seq - min_seq + 1).
          </div>
        </div>
        <div class="toolbar">
          <select id="nw-range">
            <option value="0" selected>Toàn bộ dữ liệu</option>
            <option value="900000">15 phút gần đây</option>
            <option value="3600000">1 giờ gần đây</option>
            <option value="21600000">6 giờ gần đây</option>
            <option value="86400000">24 giờ gần đây</option>
          </select>
          <button class="btn btn-sm" id="nw-exp-readings" type="button">Xuất readings.csv</button>
          <button class="btn btn-sm" id="nw-exp-pings" type="button">Xuất pings.csv</button>
          <button class="btn btn-sm" id="nw-exp-events" type="button">Xuất events.csv</button>
          <button class="btn btn-sm btn-primary" id="nw-refresh" type="button">Làm mới</button>
        </div>
      </div>

      <div class="kpi-grid" id="nw-kpis"></div>

      <div class="chart-box" style="height:240px;margin-bottom:14px;">
        <canvas id="nw-pdr-chart"></canvas>
      </div>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Node</th>
              <th>Vai trò</th>
              <th>Số hop</th>
              <th>Gói kỳ vọng</th>
              <th>Gói nhận được</th>
              <th>Gói mất</th>
              <th>Đoạn đứt seq (gap_count)</th>
              <th>PDR (%)</th>
              <th>Retry TB</th>
              <th>RSSI TB</th>
              <th>LQI TB</th>
            </tr>
          </thead>
          <tbody id="nw-pdr-tbody"></tbody>
        </table>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Thống kê Độ trễ Khứ hồi RTT Ping (End-to-End &amp; APS ACK)</h3>
          <div style="font-size:12px;color:var(--text-muted);">So sánh độ trễ RTT 1-hop (Relay) và &ge;2-hop (Leaf qua Relay).</div>
        </div>
        <div class="toolbar">
          <select id="nw-ping-node">
            <option value="">Tất cả Node</option>
            <option value="1">Node #1 (Relay)</option>
            <option value="2">Node #2 (Relay)</option>
            <option value="3">Node #3 (Leaf)</option>
            <option value="4">Node #4 (Leaf)</option>
            <option value="5">Node #5 (Leaf)</option>
          </select>
          ${ctx.isAdmin ? `<button class="btn btn-sm btn-primary" id="nw-send-ping" type="button">Bắn 5 gói Ping</button>` : ''}
        </div>
      </div>

      <div class="kpi-grid" id="nw-ping-kpis"></div>

      <div class="table-scroll" style="max-height:280px;">
        <table class="data-table">
          <thead>
            <tr>
              <th>#ID</th>
              <th>Thời điểm</th>
              <th>Node</th>
              <th>Token</th>
              <th>RTT (ms)</th>
              <th>APS ACK (ms)</th>
              <th>Hops</th>
              <th>Kết quả</th>
            </tr>
          </thead>
          <tbody id="nw-ping-tbody"></tbody>
        </table>
      </div>
    </div>
  `;

  function getBounds() {
    if (!rangeMs || rangeMs <= 0) return {};
    const to = Date.now();
    return { from_ms: to - rangeMs, to_ms: to };
  }

  async function loadPdr() {
    const qs = new URLSearchParams();
    const b = getBounds();
    if (b.from_ms) qs.set('from_ms', String(b.from_ms));
    if (b.to_ms) qs.set('to_ms', String(b.to_ms));
    const res = await apiFetch(`/api/v1/stats/network?${qs}`);
    const sum = res.summary || {};
    const nodes = res.nodes || [];

    const pdrTxt = sum.pdr_pct !== null && sum.pdr_pct !== undefined ? `${sum.pdr_pct.toFixed(2)}%` : '--';
    document.getElementById('nw-kpis').innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">PDR Toàn mạng</div>
        <div class="kpi-value" style="color:${(sum.pdr_pct ?? 100) >= 95 ? 'var(--ok)' : 'var(--warn)'}">${pdrTxt}</div>
        <div class="kpi-sub">Mục tiêu thiết kế &ge; 95%</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Tổng gói Kỳ vọng</div>
        <div class="kpi-value">${sum.expected ?? 0}</div>
        <div class="kpi-sub">Tính theo khoảng seq mỗi boot_id</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Gói Nhận thành công</div>
        <div class="kpi-value">${sum.received ?? 0}</div>
        <div class="kpi-sub">Đã loại trùng idempotent</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Gói Mất / Đoạn đứt</div>
        <div class="kpi-value">${sum.lost ?? 0} <span style="font-size:14px;color:var(--text-muted)">(${sum.gap_count ?? 0} gaps)</span></div>
        <div class="kpi-sub">Số gói bị rớt trên đường truyền</div>
      </div>
    `;

    const tbody = document.getElementById('nw-pdr-tbody');
    tbody.innerHTML = nodes.length ? nodes.map((n) => {
      const pdrBadge = n.pdr_pct === null || n.pdr_pct === undefined
        ? '<span class="pill pill-muted">--</span>'
        : `<span class="pill ${n.pdr_pct >= 95 ? 'pill-ok' : (n.pdr_pct >= 80 ? 'pill-warn' : 'pill-danger')}">${n.pdr_pct.toFixed(2)}%</span>`;
      return `
        <tr>
          <td><a href="#/node/${n.node_id}"><strong>Node #${n.node_id}</strong></a></td>
          <td><span class="pill ${n.role === 'relay' ? 'pill-relay' : 'pill-accent'}">${escapeHtml(n.role)}</span></td>
          <td>${n.hops ?? '--'}-hop</td>
          <td class="mono">${n.expected}</td>
          <td class="mono">${n.received}</td>
          <td class="mono">${n.lost}</td>
          <td class="mono">${n.gap_count}</td>
          <td>${pdrBadge}</td>
          <td class="mono">${n.avg_retry ?? '--'}</td>
          <td class="mono">${n.avg_rssi !== null && n.avg_rssi !== undefined ? n.avg_rssi + ' dBm' : '--'}</td>
          <td class="mono">${n.avg_lqi ?? '--'}</td>
        </tr>
      `;
    }).join('') : `<tr><td colspan="11" style="text-align:center;color:var(--text-muted)">Chưa có bản tin nào</td></tr>`;

    const Chart = await loadChartJs();
    if (pdrChart) pdrChart.destroy();
    const canvas = document.getElementById('nw-pdr-chart');
    pdrChart = new Chart(canvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels: nodes.map((n) => `Node #${n.node_id} (${n.hops ?? '?'}h)`),
        datasets: [
          {
            label: 'PDR (%)',
            data: nodes.map((n) => n.pdr_pct ?? 0),
            backgroundColor: nodes.map((n) => n.role === 'relay' ? 'rgba(167,139,250,0.75)' : 'rgba(56,189,248,0.75)'),
            borderRadius: 6,
            yAxisID: 'y',
          },
          {
            label: 'LQI Trung bình (0..255)',
            data: nodes.map((n) => n.avg_lqi ?? 0),
            backgroundColor: 'rgba(34,197,94,0.55)',
            borderRadius: 6,
            yAxisID: 'y1',
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: '#94a3b8' } } },
        scales: {
          x: { ticks: { color: '#94a3b8' }, grid: { display: false } },
          y: { min: 0, max: 105, ticks: { color: '#94a3b8' }, title: { display: true, text: 'PDR (%)', color: '#94a3b8' } },
          y1: { position: 'right', min: 0, max: 255, grid: { drawOnChartArea: false }, ticks: { color: '#94a3b8' }, title: { display: true, text: 'LQI', color: '#94a3b8' } },
        },
      },
    });
  }

  async function loadPings() {
    const qs = new URLSearchParams({ limit: '100' });
    if (pingNode) qs.set('node_id', pingNode);
    const res = await apiFetch(`/api/v1/stats/pings?${qs}`);

    document.getElementById('nw-ping-kpis').innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">Số mẫu Ping (n)</div>
        <div class="kpi-value">${res.n ?? 0}</div>
        <div class="kpi-sub">Loss: ${res.loss_pct !== null && res.loss_pct !== undefined ? res.loss_pct + '%' : '--'}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">RTT Trung bình (avg)</div>
        <div class="kpi-value">${res.avg !== null && res.avg !== undefined ? res.avg + ' ms' : '--'}</div>
        <div class="kpi-sub">Min: ${res.min ?? '--'} ms</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Trung vị P50 / P95</div>
        <div class="kpi-value">${res.p50 ?? '--'} / ${res.p95 ?? '--'} <span style="font-size:14px">ms</span></div>
        <div class="kpi-sub">Phân vị độ trễ 50% &amp; 95%</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">RTT Cực đại (max)</div>
        <div class="kpi-value">${res.max !== null && res.max !== undefined ? res.max + ' ms' : '--'}</div>
        <div class="kpi-sub">Thành công: ${res.ok_count ?? 0}/${res.n ?? 0}</div>
      </div>
    `;

    const items = res.items || [];
    document.getElementById('nw-ping-tbody').innerHTML = items.length ? items.map((p) => `
      <tr>
        <td class="mono">${p.id}</td>
        <td>${fmtTime(p.ts_ms)}</td>
        <td><a href="#/node/${p.node_id}">Node #${p.node_id}</a></td>
        <td class="mono">${p.token ?? '--'}</td>
        <td class="mono" style="font-weight:700;">${p.rtt_ms !== null && p.rtt_ms !== undefined ? p.rtt_ms + ' ms' : '--'}</td>
        <td class="mono">${p.aps_ack_ms !== null && p.aps_ack_ms !== undefined ? p.aps_ack_ms + ' ms' : '--'}</td>
        <td>${p.hops ?? '--'}</td>
        <td><span class="pill ${p.ok ? 'pill-ok' : 'pill-danger'}">${p.ok ? 'OK' : 'TIMEOUT'}</span></td>
      </tr>
    `).join('') : `<tr><td colspan="8" style="text-align:center;color:var(--text-muted)">Chưa có dữ liệu đo Ping</td></tr>`;
  }

  document.getElementById('nw-range').addEventListener('change', (e) => {
    rangeMs = Number(e.target.value);
    loadPdr();
  });

  document.getElementById('nw-ping-node').addEventListener('change', (e) => {
    pingNode = e.target.value;
    loadPings();
  });

  document.getElementById('nw-refresh').addEventListener('click', () => {
    loadPdr();
    loadPings();
  });

  document.getElementById('nw-exp-readings').addEventListener('click', () =>
    downloadExport('/api/v1/export/readings.csv', 'readings.csv').catch((e) => showToast(e.message, 'danger'))
  );
  document.getElementById('nw-exp-pings').addEventListener('click', () =>
    downloadExport('/api/v1/export/pings.csv', 'pings.csv').catch((e) => showToast(e.message, 'danger'))
  );
  document.getElementById('nw-exp-events').addEventListener('click', () =>
    downloadExport('/api/v1/export/events.csv', 'events.csv').catch((e) => showToast(e.message, 'danger'))
  );

  document.getElementById('nw-send-ping')?.addEventListener('click', async () => {
    const target = Number(pingNode || 3);
    try {
      const cmd = await apiFetch(`/api/v1/nodes/${target}/ping`, {
        method: 'POST',
        body: JSON.stringify({ count: 5 }),
      });
      showToast(`Đã gửi lệnh Ping #${cmd.cmd_id} (5 gói) tới Node #${target}`, 'ok');
    } catch (e) {
      showToast(e.message, 'danger');
    }
  });

  cleanups.push(
    ctx.liveSocket.on('ping', () => loadPings().catch(() => {}))
  );

  await Promise.all([loadPdr(), loadPings()]);

  return () => {
    for (const fn of cleanups) fn();
    if (pdrChart) pdrChart.destroy();
  };
}
