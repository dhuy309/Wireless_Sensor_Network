// View Cảnh báo & Sự kiện Mạng — Áp dụng Tier-3 Cursor Infinite Scroll cho cả 2 bảng

import {
  apiFetch,
  createCursorScroller,
  downloadExport,
  escapeHtml,
  fmtTime,
  showToast,
} from '../api.js';

export async function mount(root, ctx) {
  let alertState = 'open';
  let filterNode = '';
  let filterEventType = '';
  let alertScroller = null;
  let eventScroller = null;
  const seenAlerts = new Set();
  const seenEvents = new Set();
  const cleanups = [];

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h2 class="panel-title">Cảnh báo Quá ngưỡng &amp; Mất Kết nối (Hysteresis 0.5°C)</h2>
          <div style="font-size:12px;color:var(--text-muted);margin-top:2px;">
            Tự động mở cảnh báo khi vượt ngưỡng / mất kết nối và tự động đóng khi trở về vùng an toàn. Cuộn xuống để nạp thêm (Cursor Pagination).
          </div>
        </div>
        <div class="toolbar">
          <select id="al-state">
            <option value="open" selected>Đang mở (open)</option>
            <option value="all">Tất cả (all)</option>
            <option value="closed">Đã đóng (closed)</option>
          </select>
          <select id="al-node">
            <option value="">Tất cả Node</option>
            <option value="1">Node #1</option>
            <option value="2">Node #2</option>
            <option value="3">Node #3</option>
            <option value="4">Node #4</option>
            <option value="5">Node #5</option>
          </select>
          <button class="btn btn-sm" id="al-refresh" type="button">Làm mới</button>
        </div>
      </div>

      <div class="table-scroll" id="al-scroll-box" style="max-height:340px;">
        <table class="data-table">
          <thead>
            <tr>
              <th>#ID</th>
              <th>Node</th>
              <th>Loại</th>
              <th>Mức độ</th>
              <th>Trạng thái</th>
              <th>Nội dung chi tiết</th>
              <th>Mở lúc</th>
              <th>Đóng lúc</th>
              <th>Xác nhận (Ack)</th>
            </tr>
          </thead>
          <tbody id="al-tbody"></tbody>
        </table>
        <div id="al-sentinel" class="scroll-sentinel">Đang tải cảnh báo...</div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Timeline Sự kiện Mạng Zigbee</h3>
          <div style="font-size:12px;color:var(--text-muted);">Theo dõi <code>relay_lost</code>, <code>relay_recovered</code>, <code>route_changed</code>, <code>node_offline</code>, <code>permit_join</code>...</div>
        </div>
        <div class="toolbar">
          <select id="ev-type">
            <option value="">Mọi loại sự kiện</option>
            <option value="relay_lost">relay_lost</option>
            <option value="relay_recovered">relay_recovered</option>
            <option value="route_changed">route_changed</option>
            <option value="node_offline">node_offline</option>
            <option value="node_online">node_online</option>
            <option value="node_joined">node_joined</option>
            <option value="permit_join">permit_join</option>
            <option value="gw_boot">gw_boot</option>
          </select>
          <button class="btn btn-sm" id="ev-export-btn" type="button">Xuất events.csv</button>
        </div>
      </div>

      <div class="table-scroll" id="ev-scroll-box" style="max-height:340px;">
        <table class="data-table">
          <thead>
            <tr>
              <th>#ID</th>
              <th>Thời điểm</th>
              <th>Loại sự kiện</th>
              <th>Node</th>
              <th>Nguồn</th>
              <th>Chi tiết</th>
            </tr>
          </thead>
          <tbody id="ev-tbody"></tbody>
        </table>
        <div id="ev-sentinel" class="scroll-sentinel">Đang tải sự kiện...</div>
      </div>
    </div>
  `;

  function severityPill(sev) {
    if (sev === 'critical' || sev === 'high') return `<span class="pill pill-danger">${escapeHtml(sev)}</span>`;
    if (sev === 'warning') return `<span class="pill pill-warn">${escapeHtml(sev)}</span>`;
    return `<span class="pill pill-accent">${escapeHtml(sev)}</span>`;
  }

  function alertRowHtml(a) {
    const stateHtml = a.state === 'open'
      ? `<span class="pill pill-danger">OPEN</span>`
      : `<span class="pill pill-ok">CLOSED</span>`;

    let ackCell = '';
    if (a.acked) {
      ackCell = `<span class="pill pill-ok">Đã Ack (${escapeHtml(a.acked_by || 'admin')})</span>`;
    } else if (ctx.isAdmin) {
      ackCell = `<button class="btn btn-sm btn-primary" data-ack-id="${a.id}" type="button">Ack</button>`;
    } else {
      ackCell = `<span style="color:var(--text-soft)">Chưa Ack</span>`;
    }

    return `
      <tr data-alert-id="${a.id}">
        <td class="mono">${a.id}</td>
        <td><a href="#/node/${a.node_id}"><strong>Node #${a.node_id}</strong></a></td>
        <td class="mono">${escapeHtml(a.type)}</td>
        <td>${severityPill(a.severity)}</td>
        <td>${stateHtml}</td>
        <td>${escapeHtml(a.message)}</td>
        <td>${fmtTime(a.opened_ms)}</td>
        <td>${a.closed_ms ? fmtTime(a.closed_ms) : '--'}</td>
        <td>${ackCell}</td>
      </tr>
    `;
  }

  function eventRowHtml(e) {
    let cls = 'pill-muted';
    if (e.type === 'relay_lost' || e.type === 'node_offline') cls = 'pill-danger';
    else if (e.type === 'route_changed' || e.type === 'permit_join') cls = 'pill-warn';
    else if (e.type === 'relay_recovered' || e.type === 'node_online' || e.type === 'node_joined') cls = 'pill-ok';

    return `
      <tr data-event-id="${e.id}">
        <td class="mono">${e.id}</td>
        <td>${fmtTime(e.ts_ms)}</td>
        <td><span class="pill ${cls}">${escapeHtml(e.type)}</span></td>
        <td>${e.node_id ? `<a href="#/node/${e.node_id}">Node #${e.node_id}</a>` : 'Gateway'}</td>
        <td class="mono">${escapeHtml(e.source)}</td>
        <td>${escapeHtml(e.detail)}</td>
      </tr>
    `;
  }

  function bindAckButtons(scope) {
    if (!ctx.isAdmin) return;
    scope.querySelectorAll('[data-ack-id]').forEach((btn) => {
      if (btn.dataset.bound) return;
      btn.dataset.bound = '1';
      btn.addEventListener('click', async () => {
        const id = btn.getAttribute('data-ack-id');
        btn.disabled = true;
        try {
          const updated = await apiFetch(`/api/v1/alerts/${id}/ack`, { method: 'POST' });
          const tr = document.querySelector(`tr[data-alert-id="${id}"]`);
          if (tr) tr.outerHTML = alertRowHtml(updated);
          ctx.refreshAlertCounter();
          showToast(`Đã xác nhận cảnh báo #${id}`, 'ok');
        } catch (err) {
          btn.disabled = false;
          showToast(err.message, 'danger');
        }
      });
    });
  }

  function setupAlertsScroller() {
    if (alertScroller) alertScroller.destroy();
    const tbody = document.getElementById('al-tbody');
    const sentinel = document.getElementById('al-sentinel');
    const container = document.getElementById('al-scroll-box');
    tbody.innerHTML = '';
    seenAlerts.clear();

    alertScroller = createCursorScroller({
      container,
      sentinel,
      fetchPage: async (beforeId) => {
        const qs = new URLSearchParams({ state: alertState, limit: '50' });
        if (filterNode) qs.set('node_id', filterNode);
        if (beforeId) qs.set('before_id', String(beforeId));
        const res = await apiFetch(`/api/v1/alerts?${qs}`);
        const html = [];
        for (const a of (res.items || [])) {
          if (!seenAlerts.has(a.id)) {
            seenAlerts.add(a.id);
            html.push(alertRowHtml(a));
          }
        }
        if (html.length) {
          tbody.insertAdjacentHTML('beforeend', html.join(''));
          bindAckButtons(tbody);
        }
        return res;
      },
    });
    alertScroller.reload();
  }

  function setupEventsScroller() {
    if (eventScroller) eventScroller.destroy();
    const tbody = document.getElementById('ev-tbody');
    const sentinel = document.getElementById('ev-sentinel');
    const container = document.getElementById('ev-scroll-box');
    tbody.innerHTML = '';
    seenEvents.clear();

    eventScroller = createCursorScroller({
      container,
      sentinel,
      fetchPage: async (beforeId) => {
        const qs = new URLSearchParams({ limit: '50' });
        if (filterNode) qs.set('node_id', filterNode);
        if (filterEventType) qs.set('type', filterEventType);
        if (beforeId) qs.set('before_id', String(beforeId));
        const res = await apiFetch(`/api/v1/events?${qs}`);
        const html = [];
        for (const e of (res.items || [])) {
          if (!seenEvents.has(e.id)) {
            seenEvents.add(e.id);
            html.push(eventRowHtml(e));
          }
        }
        if (html.length) {
          tbody.insertAdjacentHTML('beforeend', html.join(''));
        }
        return res;
      },
    });
    eventScroller.reload();
  }

  document.getElementById('al-state').addEventListener('change', (e) => {
    alertState = e.target.value;
    setupAlertsScroller();
  });

  document.getElementById('al-node').addEventListener('change', (e) => {
    filterNode = e.target.value;
    setupAlertsScroller();
    setupEventsScroller();
  });

  document.getElementById('ev-type').addEventListener('change', (e) => {
    filterEventType = e.target.value;
    setupEventsScroller();
  });

  document.getElementById('al-refresh').addEventListener('click', () => {
    setupAlertsScroller();
    setupEventsScroller();
  });

  document.getElementById('ev-export-btn').addEventListener('click', async () => {
    const qs = new URLSearchParams();
    if (filterNode) qs.set('node_id', filterNode);
    try {
      await downloadExport(`/api/v1/export/events.csv?${qs}`, 'events.csv');
      showToast('Đã xuất events.csv', 'ok');
    } catch (err) {
      showToast(err.message, 'danger');
    }
  });

  cleanups.push(
    ctx.liveSocket.on('alert', (a) => {
      if (!a) return;
      if (filterNode && String(a.node_id) !== filterNode) return;
      const existing = document.querySelector(`tr[data-alert-id="${a.id}"]`);
      if (existing) {
        if (alertState === 'open' && a.state !== 'open') {
          existing.remove();
        } else {
          existing.outerHTML = alertRowHtml(a);
          bindAckButtons(document.getElementById('al-tbody'));
        }
      } else if (alertState === 'all' || a.state === alertState) {
        seenAlerts.add(a.id);
        const tbody = document.getElementById('al-tbody');
        tbody?.insertAdjacentHTML('afterbegin', alertRowHtml(a));
        bindAckButtons(tbody);
      }
    }),
    ctx.liveSocket.on('event', (e) => {
      if (!e) return;
      if (filterNode && String(e.node_id) !== filterNode) return;
      if (filterEventType && e.type !== filterEventType) return;
      if (!seenEvents.has(e.id)) {
        seenEvents.add(e.id);
        document.getElementById('ev-tbody')?.insertAdjacentHTML('afterbegin', eventRowHtml(e));
      }
    })
  );

  setupAlertsScroller();
  setupEventsScroller();

  return () => {
    for (const fn of cleanups) fn();
    if (alertScroller) alertScroller.destroy();
    if (eventScroller) eventScroller.destroy();
  };
}
