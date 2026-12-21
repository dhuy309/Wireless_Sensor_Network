// View Chi tiết Node: Biểu đồ downsample (min/avg/max), Ước lượng năng lượng/pin (T7), Xuất CSV/XLSX và Tier-3 Cursor Infinite Scroll

import {
  apiFetch,
  createCursorScroller,
  decodeFlags,
  downloadExport,
  escapeHtml,
  fmtHexShort,
  fmtShortTime,
  fmtTemp,
  fmtTime,
  loadChartJs,
  showToast,
} from '../api.js';

function estimateBattery(role, reportS, sampleS, capMah = 2500, avgRetry = 0.05) {
  // Mô hình dòng tiêu thụ ESP32-H2 + MCP9808 @ 3.3V
  const rep = Math.max(5, Number(reportS) || 30);
  const smp = Math.max(2, Math.min(rep, Number(sampleS) || 10));
  const cap = Math.max(100, Number(capMah) || 2500);

  if (role === 'relay') {
    // Relay Router luôn bật thu (RX idle ~ 18.5 mA) + phát định kỳ
    const iBaseMa = 18.5;
    const iTxAvgMa = (32.0 * 0.03 * (1 + avgRetry)) / rep;
    const iAvgMa = iBaseMa + iTxAvgMa;
    const mahPerDay = iAvgMa * 24;
    const days = cap / mahPerDay;
    return { iAvgUa: iAvgMa * 1000, mahPerDay, mwhPerDay: mahPerDay * 3.3, days };
  }

  // Sleepy End Device (Leaf): Deep/Light sleep ~ 12 uA, đọc MCP9808 4.5 mA trong 35 ms, phát Zigbee + Poll ACK 32 mA trong 28 ms
  const iSleepMa = 0.012;
  const qSampleMas = 4.5 * 0.035; // mA*s mỗi lần đo
  const qTxMas = 32.0 * 0.028 * (1 + avgRetry); // mA*s mỗi lần gửi
  const iAvgMa = iSleepMa + (qSampleMas / smp) + (qTxMas / rep);
  const mahPerDay = iAvgMa * 24;
  const days = cap / mahPerDay;
  return { iAvgUa: iAvgMa * 1000, mahPerDay, mwhPerDay: mahPerDay * 3.3, days };
}

function fmtDurationDays(days) {
  if (!Number.isFinite(days) || days <= 0) return '--';
  if (days < 3) return `${(days * 24).toFixed(1)} giờ`;
  if (days < 90) return `${days.toFixed(1)} ngày`;
  if (days < 730) return `${(days / 30.4).toFixed(1)} tháng (${Math.round(days)} ngày)`;
  return `${(days / 365).toFixed(2)} năm (${Math.round(days)} ngày)`;
}

export async function mount(root, ctx) {
  let nodeId = Number(ctx.params.nodeId || 1);
  let rangeMs = 3600 * 1000; // Mặc định 1 giờ
  let nodeData = null;
  let mainChart = null;
  let scroller = null;
  const cleanups = [];
  const seenIds = new Set();

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div class="toolbar">
          <a href="#/overview" class="btn btn-sm">&larr; Tổng quan</a>
          <label for="nd-select" style="font-weight:700;">Chọn Node:</label>
          <select id="nd-select">
            <option value="1">Node #1 (Relay Router)</option>
            <option value="2">Node #2 (Relay Router)</option>
            <option value="3">Node #3 (Leaf SED)</option>
            <option value="4">Node #4 (Leaf SED)</option>
            <option value="5">Node #5 (Leaf SED)</option>
          </select>
          <select id="nd-range">
            <option value="900000">15 phút gần đây</option>
            <option value="3600000" selected>1 giờ gần đây</option>
            <option value="21600000">6 giờ gần đây</option>
            <option value="86400000">24 giờ gần đây</option>
            <option value="0">Toàn bộ lịch sử</option>
          </select>
        </div>
        <div class="toolbar">
          <button class="btn btn-sm" id="nd-csv-btn" type="button">Xuất CSV (Excel BOM)</button>
          <button class="btn btn-sm btn-primary" id="nd-xlsx-btn" type="button">Xuất Excel (.xlsx)</button>
        </div>
      </div>

      <div class="kpi-grid" id="nd-summary"></div>

      <div class="chart-box">
        <canvas id="nd-chart"></canvas>
      </div>
    </div>

    <div class="split-2">
      <div class="panel">
        <div class="panel-header">
          <h3 class="panel-title">Ước lượng Năng lượng &amp; Tuổi thọ Pin (Bài đo T7)</h3>
          <span class="pill pill-accent" id="nd-bat-role-pill">ESP32-H2</span>
        </div>
        <div class="form-grid" style="margin-bottom:12px;">
          <div class="form-group">
            <label for="bat-cap">Dung lượng pin (mAh)</label>
            <input id="bat-cap" type="number" min="100" max="20000" step="100" value="2500" />
          </div>
          <div class="form-group">
            <label for="bat-rep">Chu kỳ gửi report_period_s</label>
            <input id="bat-rep" type="number" min="5" max="3600" value="30" />
          </div>
          <div class="form-group">
            <label for="bat-smp">Chu kỳ đo sample_period_s</label>
            <input id="bat-smp" type="number" min="2" max="600" value="10" />
          </div>
        </div>
        <div id="nd-bat-result" class="node-meta-grid" style="margin-bottom:10px;"></div>
        <div class="table-scroll" style="max-height:190px;">
          <table class="data-table">
            <thead>
              <tr>
                <th>Kịch bản Chu kỳ gửi</th>
                <th>Dòng TB</th>
                <th>Tiêu thụ / ngày</th>
                <th>Tuổi thọ ước tính</th>
              </tr>
            </thead>
            <tbody id="nd-bat-compare"></tbody>
          </table>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <h3 class="panel-title">Tác vụ Điều khiển Nhanh Node #<span id="nd-ctrl-id">${nodeId}</span></h3>
          <span class="pill ${ctx.isAdmin ? 'pill-relay' : 'pill-muted'}">${ctx.isAdmin ? 'Quyền ADMIN' : 'Chế độ VIEWER (Khóa ghi)'}</span>
        </div>
        ${ctx.isAdmin ? `
          <div class="form-grid" style="margin-bottom:12px;">
            <div class="form-group">
              <label for="nd-quick-rep">Đổi report_period_s (5..3600s)</label>
              <input id="nd-quick-rep" type="number" min="5" max="3600" value="30" />
            </div>
            <div class="form-group">
              <label for="nd-quick-smp">Đổi sample_period_s (2..600s)</label>
              <input id="nd-quick-smp" type="number" min="2" max="600" value="10" />
            </div>
          </div>
          <div class="toolbar">
            <button class="btn btn-primary btn-sm" id="nd-apply-cfg" type="button">Gửi lệnh set_config</button>
            <button class="btn btn-sm" id="nd-ping-btn" type="button">Bắn 5 gói Ping RTT</button>
            <button class="btn btn-sm" id="nd-id-btn" type="button">Nháy LED Identify (10s)</button>
          </div>
          <div id="nd-cmd-feedback" style="margin-top:10px;font-size:12.5px;color:var(--text-muted);">
            Lệnh sẽ được xếp vào hàng đợi và trả xuống Gateway ở chu kỳ sync kế tiếp.
          </div>
        ` : `
          <div class="banner-readonly" style="margin-bottom:0;">
            Tài khoản <strong>viewer</strong> chỉ có quyền giám sát và xuất báo cáo CSV/Excel. Đăng nhập <strong>admin</strong> để thay đổi chu kỳ gửi hoặc bắn Ping.
          </div>
        `}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Bảng Lịch sử Bản tin Nhiệt độ (Tier-3 Cursor Infinite Scroll)</h3>
          <div style="font-size:12px;color:var(--text-muted);">Nạp từng trang 50 bản ghi bằng con trỏ <code>before_id</code> — không dùng OFFSET.</div>
        </div>
        <span class="pill pill-muted" id="nd-row-count">0 bản ghi đang hiển thị</span>
      </div>
      <div class="table-scroll" id="nd-table-container">
        <table class="data-table">
          <thead>
            <tr>
              <th>#ID</th>
              <th>Thời gian nhận</th>
              <th>Boot</th>
              <th>Seq</th>
              <th>Nhiệt độ</th>
              <th>Retry</th>
              <th>Hops</th>
              <th>Parent</th>
              <th>RSSI</th>
              <th>LQI</th>
              <th>Cờ (Flags)</th>
            </tr>
          </thead>
          <tbody id="nd-tbody"></tbody>
        </table>
        <div id="nd-sentinel" class="scroll-sentinel">Đang tải dữ liệu...</div>
      </div>
    </div>
  `;

  const selNode = document.getElementById('nd-select');
  selNode.value = String(nodeId);
  const selRange = document.getElementById('nd-range');

  function getRangeBounds() {
    if (!rangeMs || rangeMs <= 0) return {};
    const to = Date.now();
    return { from_ms: to - rangeMs, to_ms: to };
  }

  function renderSummary() {
    const box = document.getElementById('nd-summary');
    if (!nodeData) {
      box.innerHTML = `<div class="kpi-card"><div class="kpi-label">Trạng thái</div><div class="kpi-value">Chưa có dữ liệu Node #${nodeId}</div></div>`;
      return;
    }
    const n = nodeData;
    const parentTxt = n.parent_node_id === 0 ? 'Gateway #0' : (n.parent_node_id ? `Relay #${n.parent_node_id}` : fmtHexShort(n.parent_short));
    box.innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">Nhiệt độ Hiện tại</div>
        <div class="kpi-value">${fmtTemp(n.last_temp_c)} °C</div>
        <div class="kpi-sub">Ngưỡng hiệu lực: ${n.effective_low_c ?? 10}°C .. ${n.effective_high_c ?? 35}°C</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Vai trò &amp; Trạng thái</div>
        <div class="kpi-value">${n.role === 'relay' ? 'Relay Router' : 'Leaf SED'}</div>
        <div class="kpi-sub">${n.online ? 'Đang Online' : 'Đang Offline'} · FW ${escapeHtml(n.fw || '1.0.0')}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Định tuyến Đa chặng</div>
        <div class="kpi-value">${n.hops ?? '--'}-hop</div>
        <div class="kpi-sub">Parent: ${escapeHtml(parentTxt)} · Short ${fmtHexShort(n.short_addr)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label"> Vô tuyến &amp; Chu kỳ</div>
        <div class="kpi-value">${n.rssi ?? '--'} dBm</div>
        <div class="kpi-sub">LQI ${n.lqi ?? '--'} · Gửi mỗi ${n.period_s ?? 30}s</div>
      </div>
    `;
  }

  function renderBatteryCalc() {
    const role = nodeData?.role || (nodeId <= 2 ? 'relay' : 'leaf');
    const cap = Number(document.getElementById('bat-cap').value) || 2500;
    const rep = Number(document.getElementById('bat-rep').value) || 30;
    const smp = Number(document.getElementById('bat-smp').value) || 10;

    document.getElementById('nd-bat-role-pill').textContent =
      role === 'relay' ? 'Relay Router (RX Always-On)' : 'Leaf Sleepy End Device';

    const cur = estimateBattery(role, rep, smp, cap);
    document.getElementById('nd-bat-result').innerHTML = `
      <div class="meta-item"><span class="meta-key">Dòng trung bình</span><span class="meta-val mono">${cur.iAvgUa >= 1000 ? (cur.iAvgUa / 1000).toFixed(2) + ' mA' : cur.iAvgUa.toFixed(1) + ' µA'}</span></div>
      <div class="meta-item"><span class="meta-key">Dung lượng / ngày</span><span class="meta-val mono">${cur.mahPerDay.toFixed(2)} mAh/ngày</span></div>
      <div class="meta-item"><span class="meta-key">Năng lượng / ngày</span><span class="meta-val mono">${cur.mwhPerDay.toFixed(1)} mWh/ngày</span></div>
      <div class="meta-item"><span class="meta-key">Tuổi thọ dự kiến</span><span class="meta-val" style="color:var(--ok)">${fmtDurationDays(cur.days)}</span></div>
    `;

    const presets = [10, 30, 60, 300];
    const tbody = document.getElementById('nd-bat-compare');
    tbody.innerHTML = presets.map((p) => {
      const est = estimateBattery(role, p, Math.min(smp, p), cap);
      const active = p === rep ? 'style="font-weight:700;color:var(--accent);"' : '';
      return `
        <tr ${active}>
          <td>Chu kỳ ${p}s ${p === rep ? '(hiện tại)' : ''}</td>
          <td class="mono">${est.iAvgUa >= 1000 ? (est.iAvgUa / 1000).toFixed(2) + ' mA' : est.iAvgUa.toFixed(1) + ' µA'}</td>
          <td class="mono">${est.mahPerDay.toFixed(2)} mAh</td>
          <td>${fmtDurationDays(est.days)}</td>
        </tr>
      `;
    }).join('');
  }

  async function loadSeriesChart() {
    const Chart = await loadChartJs();
    const bounds = getRangeBounds();
    const qs = new URLSearchParams({ max_points: '300' });
    if (bounds.from_ms) qs.set('from_ms', String(bounds.from_ms));
    if (bounds.to_ms) qs.set('to_ms', String(bounds.to_ms));

    const res = await apiFetch(`/api/v1/nodes/${nodeId}/series?${qs}`);
    const pts = res.points || [];
    const labels = pts.map((p) => fmtShortTime(p.ts_ms));
    const avgData = pts.map((p) => p.avg_c);
    const minData = pts.map((p) => p.min_c);
    const maxData = pts.map((p) => p.max_c);
    const hi = nodeData?.effective_high_c ?? 35.0;
    const lo = nodeData?.effective_low_c ?? 10.0;

    if (mainChart) mainChart.destroy();
    const canvas = document.getElementById('nd-chart');
    mainChart = new Chart(canvas.getContext('2d'), {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Nhiệt độ TB (°C)',
            data: avgData,
            borderColor: '#38bdf8',
            backgroundColor: 'rgba(56,189,248,0.14)',
            borderWidth: 2.2,
            pointRadius: pts.length < 60 ? 2.5 : 0,
            fill: false,
            tension: 0.25,
          },
          {
            label: 'Max bucket (°C)',
            data: maxData,
            borderColor: '#f59e0b',
            borderDash: [4, 4],
            borderWidth: 1.2,
            pointRadius: 0,
            fill: false,
          },
          {
            label: 'Min bucket (°C)',
            data: minData,
            borderColor: '#22c55e',
            borderDash: [4, 4],
            borderWidth: 1.2,
            pointRadius: 0,
            fill: false,
          },
          {
            label: `Ngưỡng cao (${hi}°C)`,
            data: pts.map(() => hi),
            borderColor: 'rgba(239,68,68,0.7)',
            borderDash: [6, 4],
            borderWidth: 1.2,
            pointRadius: 0,
            fill: false,
          },
          {
            label: `Ngưỡng thấp (${lo}°C)`,
            data: pts.map(() => lo),
            borderColor: 'rgba(167,139,250,0.65)',
            borderDash: [6, 4],
            borderWidth: 1.2,
            pointRadius: 0,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { labels: { color: '#94a3b8', boxWidth: 14, font: { size: 11.5 } } },
        },
        scales: {
          x: { ticks: { color: '#94a3b8', maxTicksLimit: 10 }, grid: { color: 'rgba(148,163,184,0.1)' } },
          y: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(148,163,184,0.12)' } },
        },
      },
    });
  }

  function readingRowHtml(r) {
    const fl = decodeFlags(r.flags || 0);
    const flagHtml = fl.length
      ? fl.map((f) => `<span class="pill ${f.cls}">${f.code}</span>`).join(' ')
      : '<span style="color:var(--text-soft)">0</span>';
    const parentStr = r.parent_short === 0 ? 'GW (0x0000)' : fmtHexShort(r.parent_short);
    return `
      <tr data-rid="${r.id}">
        <td class="mono">${r.id}</td>
        <td>${fmtTime(r.gw_rx_ms)}</td>
        <td class="mono">${r.boot_id}</td>
        <td class="mono">${r.seq}</td>
        <td style="font-weight:700;">${fmtTemp(r.temp_c)} °C</td>
        <td class="mono">${r.retry ?? 0}</td>
        <td>${r.hops ?? '--'}</td>
        <td class="mono">${parentStr}</td>
        <td class="mono">${r.rssi ?? '--'} dBm</td>
        <td class="mono">${r.lqi ?? '--'}</td>
        <td>${flagHtml}</td>
      </tr>
    `;
  }

  function updateRowCount() {
    const el = document.getElementById('nd-row-count');
    if (el) el.textContent = `${seenIds.size} bản ghi đang hiển thị`;
  }

  function setupInfiniteTable() {
    if (scroller) scroller.destroy();
    const tbody = document.getElementById('nd-tbody');
    const sentinel = document.getElementById('nd-sentinel');
    const container = document.getElementById('nd-table-container');
    tbody.innerHTML = '';
    seenIds.clear();
    updateRowCount();

    scroller = createCursorScroller({
      container,
      sentinel,
      fetchPage: async (beforeId) => {
        const qs = new URLSearchParams({ limit: '50' });
        if (beforeId) qs.set('before_id', String(beforeId));
        const bounds = getRangeBounds();
        if (bounds.from_ms) qs.set('from_ms', String(bounds.from_ms));
        if (bounds.to_ms) qs.set('to_ms', String(bounds.to_ms));
        const res = await apiFetch(`/api/v1/nodes/${nodeId}/readings?${qs}`);
        const rowsHtml = [];
        for (const r of (res.items || [])) {
          if (!seenIds.has(r.id)) {
            seenIds.add(r.id);
            rowsHtml.push(readingRowHtml(r));
          }
        }
        if (rowsHtml.length) {
          tbody.insertAdjacentHTML('beforeend', rowsHtml.join(''));
          updateRowCount();
        }
        return res;
      },
    });
    scroller.reload();
  }

  async function reloadNode() {
    document.getElementById('nd-ctrl-id').textContent = String(nodeId);
    try {
      nodeData = await apiFetch(`/api/v1/nodes/${nodeId}`);
    } catch {
      nodeData = null;
    }
    renderSummary();
    if (nodeData) {
      const rep = nodeData.report_period_s || nodeData.period_s || 30;
      const smp = nodeData.sample_period_s || 10;
      document.getElementById('bat-rep').value = String(rep);
      document.getElementById('bat-smp').value = String(smp);
      const qRep = document.getElementById('nd-quick-rep');
      const qSmp = document.getElementById('nd-quick-smp');
      if (qRep) qRep.value = String(rep);
      if (qSmp) qSmp.value = String(smp);
    }
    renderBatteryCalc();
    await loadSeriesChart();
    setupInfiniteTable();
  }

  selNode.addEventListener('change', () => {
    nodeId = Number(selNode.value);
    location.hash = `#/node/${nodeId}`;
  });

  selRange.addEventListener('change', () => {
    rangeMs = Number(selRange.value);
    loadSeriesChart();
    setupInfiniteTable();
  });

  ['bat-cap', 'bat-rep', 'bat-smp'].forEach((id) => {
    document.getElementById(id)?.addEventListener('input', renderBatteryCalc);
  });

  document.getElementById('nd-csv-btn')?.addEventListener('click', async () => {
    const qs = new URLSearchParams({ node_id: String(nodeId) });
    const bounds = getRangeBounds();
    if (bounds.from_ms) qs.set('from_ms', String(bounds.from_ms));
    if (bounds.to_ms) qs.set('to_ms', String(bounds.to_ms));
    try {
      await downloadExport(`/api/v1/export/readings.csv?${qs}`, `readings_node${nodeId}.csv`);
      showToast(`Đã xuất CSV cho Node #${nodeId}`, 'ok');
    } catch (e) {
      showToast(e.message, 'danger');
    }
  });

  document.getElementById('nd-xlsx-btn')?.addEventListener('click', async () => {
    const qs = new URLSearchParams({ node_id: String(nodeId) });
    const bounds = getRangeBounds();
    if (bounds.from_ms) qs.set('from_ms', String(bounds.from_ms));
    if (bounds.to_ms) qs.set('to_ms', String(bounds.to_ms));
    try {
      await downloadExport(`/api/v1/export/readings.xlsx?${qs}`, `readings_node${nodeId}.xlsx`);
      showToast(`Đã xuất Excel (.xlsx) cho Node #${nodeId}`, 'ok');
    } catch (e) {
      showToast(e.message, 'danger');
    }
  });

  if (ctx.isAdmin) {
    const fb = document.getElementById('nd-cmd-feedback');
    document.getElementById('nd-apply-cfg')?.addEventListener('click', async () => {
      const report_period_s = Number(document.getElementById('nd-quick-rep').value);
      const sample_period_s = Number(document.getElementById('nd-quick-smp').value);
      try {
        const cmd = await apiFetch(`/api/v1/nodes/${nodeId}/config`, {
          method: 'POST',
          body: JSON.stringify({ report_period_s, sample_period_s }),
        });
        fb.textContent = `Đã tạo lệnh set_config #${cmd.cmd_id} (trạng thái: ${cmd.status})`;
        showToast(`Đã tạo lệnh set_config #${cmd.cmd_id} cho Node ${nodeId}`, 'ok');
      } catch (e) {
        showToast(e.message, 'danger');
      }
    });

    document.getElementById('nd-ping-btn')?.addEventListener('click', async () => {
      try {
        const cmd = await apiFetch(`/api/v1/nodes/${nodeId}/ping`, {
          method: 'POST',
          body: JSON.stringify({ count: 5 }),
        });
        fb.textContent = `Đã tạo lệnh ping #${cmd.cmd_id} (5 gói) tới Node ${nodeId}`;
        showToast(`Đã xếp lệnh Ping #${cmd.cmd_id}`, 'ok');
      } catch (e) {
        showToast(e.message, 'danger');
      }
    });

    document.getElementById('nd-id-btn')?.addEventListener('click', async () => {
      try {
        const cmd = await apiFetch(`/api/v1/nodes/${nodeId}/identify`, {
          method: 'POST',
          body: JSON.stringify({ seconds: 10 }),
        });
        fb.textContent = `Đã tạo lệnh identify #${cmd.cmd_id} (10s) cho Node ${nodeId}`;
        showToast(`Đã xếp lệnh Identify #${cmd.cmd_id}`, 'ok');
      } catch (e) {
        showToast(e.message, 'danger');
      }
    });
  }

  cleanups.push(
    ctx.liveSocket.on('node', (n) => {
      if (n && n.node_id === nodeId) {
        nodeData = { ...(nodeData || {}), ...n };
        renderSummary();
      }
    }),
    ctx.liveSocket.on('reading', (r) => {
      if (!r || r.node_id !== nodeId) return;
      if (!seenIds.has(r.id)) {
        seenIds.add(r.id);
        const tbody = document.getElementById('nd-tbody');
        tbody?.insertAdjacentHTML('afterbegin', readingRowHtml(r));
        updateRowCount();
      }
      if (mainChart && r.temp_c !== null && r.temp_c !== undefined) {
        mainChart.data.labels.push(fmtShortTime(r.gw_rx_ms));
        mainChart.data.datasets[0].data.push(r.temp_c);
        mainChart.data.datasets[1].data.push(r.temp_c);
        mainChart.data.datasets[2].data.push(r.temp_c);
        const hi = nodeData?.effective_high_c ?? 35.0;
        const lo = nodeData?.effective_low_c ?? 10.0;
        mainChart.data.datasets[3].data.push(hi);
        mainChart.data.datasets[4].data.push(lo);
        mainChart.update('none');
      }
    })
  );

  await reloadNode();

  return () => {
    for (const fn of cleanups) fn();
    if (scroller) scroller.destroy();
    if (mainChart) mainChart.destroy();
  };
}
