// View Quản trị Từ xa (Admin): Cấu hình ngưỡng nhiệt, set_config chu kỳ đo/gửi, Ping, Permit Join và Hàng đợi lệnh Downlink

import { apiFetch, escapeHtml, fmtTime, showToast } from '../api.js';

export async function mount(root, ctx) {
  const cleanups = [];
  const disabledAttr = ctx.isAdmin ? '' : 'disabled';

  root.innerHTML = `
    ${!ctx.isAdmin ? `
      <div class="banner-readonly">
        Bạn đang đăng nhập với quyền <strong>VIEWER</strong> (chỉ đọc). Các biểu mẫu điều khiển từ xa đã được khóa. Hãy đăng nhập tài khoản <strong>admin</strong> để gửi lệnh xuống Gateway &amp; Node.
      </div>
    ` : ''}

    <div class="split-2">
      <!-- Panel 1: Ngưỡng nhiệt độ -->
      <div class="panel">
        <div class="panel-header">
          <h3 class="panel-title">1. Cấu hình Ngưỡng Cảnh báo Nhiệt độ</h3>
          <span class="pill pill-muted">Hysteresis: 0.5 °C</span>
        </div>
        <form id="adm-th-form">
          <div class="form-grid" style="margin-bottom:10px;">
            <div class="form-group">
              <label for="th-node">Phạm vi áp dụng</label>
              <select id="th-node" ${disabledAttr}>
                <option value="">Mặc định toàn mạng (Global)</option>
                <option value="1">Riêng Node #1 (Relay)</option>
                <option value="2">Riêng Node #2 (Relay)</option>
                <option value="3">Riêng Node #3 (Leaf)</option>
                <option value="4">Riêng Node #4 (Leaf)</option>
                <option value="5">Riêng Node #5 (Leaf)</option>
              </select>
            </div>
            <div class="form-group">
              <label for="th-high">Ngưỡng cao high_c (°C)</label>
              <input id="th-high" type="number" step="0.1" value="35.0" required ${disabledAttr} />
            </div>
            <div class="form-group">
              <label for="th-low">Ngưỡng thấp low_c (°C)</label>
              <input id="th-low" type="number" step="0.1" value="10.0" required ${disabledAttr} />
            </div>
          </div>
          <label style="display:flex;align-items:center;gap:8px;font-size:12.5px;margin-bottom:12px;color:var(--text-muted);">
            <input id="th-push" type="checkbox" ${disabledAttr} />
            Đồng thời đẩy lệnh <code>set_config</code> cập nhật comparator xuống Node
          </label>
          ${ctx.isAdmin ? `<button class="btn btn-primary btn-sm" type="submit">Lưu Ngưỡng Nhiệt độ</button>` : ''}
        </form>

        <div class="table-scroll" style="max-height:185px;margin-top:14px;">
          <table class="data-table">
            <thead>
              <tr>
                <th>Phạm vi</th>
                <th>Ngưỡng thấp</th>
                <th>Ngưỡng cao</th>
                <th>Người sửa</th>
                <th>Thao tác</th>
              </tr>
            </thead>
            <tbody id="adm-th-tbody"></tbody>
          </table>
        </div>
      </div>

      <!-- Panel 2: Cấu hình Node từ xa -->
      <div class="panel">
        <div class="panel-header">
          <h3 class="panel-title">2. Điều chỉnh Chu kỳ Đo / Gửi của Node (set_config)</h3>
          <span class="pill pill-accent">Downlink Zigbee</span>
        </div>
        <form id="adm-cfg-form">
          <div class="form-grid" style="margin-bottom:12px;">
            <div class="form-group">
              <label for="cfg-node">Node đích</label>
              <select id="cfg-node" ${disabledAttr}>
                <option value="1">Node #1 (Relay Router)</option>
                <option value="2">Node #2 (Relay Router)</option>
                <option value="3" selected>Node #3 (Leaf SED)</option>
                <option value="4">Node #4 (Leaf SED)</option>
                <option value="5">Node #5 (Leaf SED)</option>
              </select>
            </div>
            <div class="form-group">
              <label for="cfg-rep">report_period_s (5..3600s)</label>
              <input id="cfg-rep" type="number" min="5" max="3600" placeholder="VD: 30" value="30" ${disabledAttr} />
            </div>
            <div class="form-group">
              <label for="cfg-smp">sample_period_s (2..600s)</label>
              <input id="cfg-smp" type="number" min="2" max="600" placeholder="VD: 10" value="10" ${disabledAttr} />
            </div>
            <div class="form-group">
              <label for="cfg-hi">alert_high_c (tuỳ chọn)</label>
              <input id="cfg-hi" type="number" step="0.1" placeholder="Bỏ trống nếu giữ nguyên" ${disabledAttr} />
            </div>
            <div class="form-group">
              <label for="cfg-lo">alert_low_c (tuỳ chọn)</label>
              <input id="cfg-lo" type="number" step="0.1" placeholder="Bỏ trống nếu giữ nguyên" ${disabledAttr} />
            </div>
          </div>
          ${ctx.isAdmin ? `<button class="btn btn-primary btn-sm" type="submit">Xếp Lệnh set_config xuống Gateway</button>` : ''}
        </form>

        <hr style="border:none;border-top:1px solid var(--border);margin:16px 0;" />

        <div class="panel-header" style="margin-bottom:8px;">
          <h3 class="panel-title">3. Mở Mạng Permit Join &amp; Công cụ Đo kiểm</h3>
        </div>
        <div class="form-grid" style="margin-bottom:10px;">
          <div class="form-group">
            <label for="pj-target">Điểm mở Permit Join</label>
            <select id="pj-target" ${disabledAttr}>
              <option value="gateway">Toàn Gateway Coordinator</option>
              <option value="node:1">Qua Relay Node #1</option>
              <option value="node:2">Qua Relay Node #2</option>
            </select>
          </div>
          <div class="form-group">
            <label for="pj-sec">Thời gian mở (giây)</label>
            <select id="pj-sec" ${disabledAttr}>
              <option value="120" selected>120 giây</option>
              <option value="60">60 giây</option>
              <option value="180">180 giây</option>
              <option value="0">0 giây (Đóng ngay)</option>
            </select>
          </div>
          <div class="form-group">
            <label for="ping-target">Đo RTT Ping / Identify</label>
            <select id="ping-target" ${disabledAttr}>
              <option value="1">Node #1</option>
              <option value="2">Node #2</option>
              <option value="3" selected>Node #3</option>
              <option value="4">Node #4</option>
              <option value="5">Node #5</option>
            </select>
          </div>
        </div>
        ${ctx.isAdmin ? `
          <div class="toolbar">
            <button class="btn btn-primary btn-sm" id="adm-pj-btn" type="button">Mở / Đóng Permit Join</button>
            <button class="btn btn-sm" id="adm-ping-btn" type="button">Bắn 5 gói Ping RTT</button>
            <button class="btn btn-sm" id="adm-id-btn" type="button">Nháy LED Identify (10s)</button>
          </div>
        ` : ''}
      </div>
    </div>

    <!-- Panel 4: Hàng đợi lệnh -->
    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">4. Bảng Theo dõi Trạng thái Lệnh Downlink (Server &rarr; Gateway &rarr; Node)</h3>
          <div style="font-size:12px;color:var(--text-muted);">
            Vòng đời lệnh: <code>pending</code> (chờ sync) &rarr; <code>sent</code> (đã giao Gateway) &rarr; <code>ok</code> / <code>fail</code> / <code>timeout</code> (quá 60s không ACK).
          </div>
        </div>
        <button class="btn btn-sm" id="adm-cmd-refresh" type="button">Làm mới</button>
      </div>

      <div class="table-scroll" style="max-height:330px;">
        <table class="data-table">
          <thead>
            <tr>
              <th>#cmd_id</th>
              <th>Loại lệnh</th>
              <th>Node đích</th>
              <th>Tham số (JSON)</th>
              <th>Trạng thái</th>
              <th>Chi tiết ACK</th>
              <th>Người tạo</th>
              <th>Tạo lúc</th>
              <th>Gửi lúc</th>
              <th>ACK lúc</th>
            </tr>
          </thead>
          <tbody id="adm-cmd-tbody"></tbody>
        </table>
      </div>
    </div>
  `;

  function statusBadge(st) {
    if (st === 'ok') return `<span class="pill pill-ok">ok</span>`;
    if (st === 'sent') return `<span class="pill pill-accent">sent</span>`;
    if (st === 'pending') return `<span class="pill pill-warn">pending</span>`;
    return `<span class="pill pill-danger">${escapeHtml(st)}</span>`;
  }

  async function loadThresholds() {
    const res = await apiFetch('/api/v1/thresholds');
    if (res.default) {
      document.getElementById('th-high').value = res.default.high_c;
      document.getElementById('th-low').value = res.default.low_c;
    }
    const items = res.items || [];
    const tbody = document.getElementById('adm-th-tbody');
    tbody.innerHTML = items.map((t) => `
      <tr>
        <td><strong>${t.node_id === null ? 'Mặc định chung' : `Node #${t.node_id}`}</strong></td>
        <td class="mono">${t.low_c} °C</td>
        <td class="mono">${t.high_c} °C</td>
        <td>${escapeHtml(t.updated_by || 'system')}</td>
        <td>
          ${(ctx.isAdmin && t.node_id !== null)
            ? `<button class="btn btn-sm btn-danger" data-del-th="${t.node_id}" type="button">Xoá riêng</button>`
            : '<span style="color:var(--text-soft)">--</span>'}
        </td>
      </tr>
    `).join('');

    if (ctx.isAdmin) {
      tbody.querySelectorAll('[data-del-th]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const nid = btn.getAttribute('data-del-th');
          try {
            await apiFetch(`/api/v1/thresholds/${nid}`, { method: 'DELETE' });
            showToast(`Đã xoá ngưỡng riêng của Node #${nid}`, 'ok');
            loadThresholds();
          } catch (e) {
            showToast(e.message, 'danger');
          }
        });
      });
    }
  }

  function cmdRowHtml(c) {
    return `
      <tr data-cmd-id="${c.cmd_id}">
        <td class="mono">#${c.cmd_id}</td>
        <td class="mono"><strong>${escapeHtml(c.type)}</strong></td>
        <td>${c.node_id ? `Node #${c.node_id}` : 'Gateway'}</td>
        <td class="mono">${escapeHtml(JSON.stringify(c.params || {}))}</td>
        <td>${statusBadge(c.status)}</td>
        <td>${escapeHtml(c.detail || '--')}</td>
        <td>${escapeHtml(c.created_by || '--')}</td>
        <td>${fmtTime(c.created_ms)}</td>
        <td>${c.sent_ms ? fmtTime(c.sent_ms) : '--'}</td>
        <td>${c.acked_ms ? fmtTime(c.acked_ms) : '--'}</td>
      </tr>
    `;
  }

  async function loadCommands() {
    const res = await apiFetch('/api/v1/commands?limit=60');
    const items = res.items || [];
    document.getElementById('adm-cmd-tbody').innerHTML = items.length
      ? items.map(cmdRowHtml).join('')
      : `<tr><td colspan="10" style="text-align:center;color:var(--text-muted)">Chưa có lệnh nào được tạo</td></tr>`;
  }

  if (ctx.isAdmin) {
    document.getElementById('adm-th-form').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const rawNid = document.getElementById('th-node').value;
      const body = {
        node_id: rawNid === '' ? null : Number(rawNid),
        high_c: Number(document.getElementById('th-high').value),
        low_c: Number(document.getElementById('th-low').value),
        push_to_nodes: document.getElementById('th-push').checked,
      };
      try {
        await apiFetch('/api/v1/thresholds', { method: 'PUT', body: JSON.stringify(body) });
        showToast('Đã cập nhật ngưỡng cảnh báo nhiệt độ', 'ok');
        await Promise.all([loadThresholds(), loadCommands()]);
      } catch (e) {
        showToast(e.message, 'danger');
      }
    });

    document.getElementById('adm-cfg-form').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const nid = Number(document.getElementById('cfg-node').value);
      const rep = document.getElementById('cfg-rep').value;
      const smp = document.getElementById('cfg-smp').value;
      const hi = document.getElementById('cfg-hi').value;
      const lo = document.getElementById('cfg-lo').value;
      const payload = {};
      if (rep !== '') payload.report_period_s = Number(rep);
      if (smp !== '') payload.sample_period_s = Number(smp);
      if (hi !== '') payload.alert_high_c = Number(hi);
      if (lo !== '') payload.alert_low_c = Number(lo);
      try {
        const cmd = await apiFetch(`/api/v1/nodes/${nid}/config`, {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        showToast(`Đã tạo lệnh set_config #${cmd.cmd_id} cho Node #${nid}`, 'ok');
        loadCommands();
      } catch (e) {
        showToast(e.message, 'danger');
      }
    });

    document.getElementById('adm-pj-btn').addEventListener('click', async () => {
      const val = document.getElementById('pj-target').value;
      const seconds = Number(document.getElementById('pj-sec').value);
      let body = { seconds, target: 'gateway', node_id: null };
      if (val.startsWith('node:')) {
        body = { seconds, target: 'node', node_id: Number(val.split(':')[1]) };
      }
      try {
        const cmd = await apiFetch('/api/v1/network/permit-join', {
          method: 'POST',
          body: JSON.stringify(body),
        });
        showToast(`Đã gửi lệnh Permit Join #${cmd.cmd_id} (${seconds}s)`, 'ok');
        loadCommands();
      } catch (e) {
        showToast(e.message, 'danger');
      }
    });

    document.getElementById('adm-ping-btn').addEventListener('click', async () => {
      const nid = Number(document.getElementById('ping-target').value);
      try {
        const cmd = await apiFetch(`/api/v1/nodes/${nid}/ping`, {
          method: 'POST',
          body: JSON.stringify({ count: 5 }),
        });
        showToast(`Đã tạo lệnh Ping #${cmd.cmd_id} tới Node #${nid}`, 'ok');
        loadCommands();
      } catch (e) {
        showToast(e.message, 'danger');
      }
    });

    document.getElementById('adm-id-btn').addEventListener('click', async () => {
      const nid = Number(document.getElementById('ping-target').value);
      try {
        const cmd = await apiFetch(`/api/v1/nodes/${nid}/identify`, {
          method: 'POST',
          body: JSON.stringify({ seconds: 10 }),
        });
        showToast(`Đã tạo lệnh Identify #${cmd.cmd_id} tới Node #${nid}`, 'ok');
        loadCommands();
      } catch (e) {
        showToast(e.message, 'danger');
      }
    });
  }

  document.getElementById('adm-cmd-refresh').addEventListener('click', loadCommands);

  cleanups.push(
    ctx.liveSocket.on('command', (c) => {
      if (!c) return;
      const tbody = document.getElementById('adm-cmd-tbody');
      if (!tbody) return;
      const existing = tbody.querySelector(`tr[data-cmd-id="${c.cmd_id}"]`);
      if (existing) {
        existing.outerHTML = cmdRowHtml(c);
      } else {
        if (tbody.querySelector('td[colspan]')) tbody.innerHTML = '';
        tbody.insertAdjacentHTML('afterbegin', cmdRowHtml(c));
      }
    })
  );

  await Promise.all([loadThresholds(), loadCommands()]);

  return () => {
    for (const fn of cleanups) fn();
  };
}
