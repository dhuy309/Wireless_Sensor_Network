// View Sơ đồ Topology Đa chặng (SVG): Gateway (ESP32-C6) -> Relay 1/2 (ESP32-H2) -> Leaf 3/4/5 (ESP32-H2)

import { apiFetch, escapeHtml, fmtAgo, fmtHexShort, fmtTemp, fmtTime } from '../api.js';

export async function mount(root, ctx) {
  let topo = { gateway: {}, nodes: [], links: [] };
  let recentEvents = [];
  const cleanups = [];

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h2 class="panel-title">Sơ đồ Cây / Mesh Đa chặng Zigbee 802.15.4</h2>
          <div style="font-size:12px;color:var(--text-muted);margin-top:2px;">
            Hiển thị trực quan tuyến 1-hop và &ge;2-hop, chỉ số RSSI/LQI trên từng chặng và cảnh báo đỏ khi đứt Relay (Bài kiểm thử T3, T6).
          </div>
        </div>
        <div class="toolbar">
          <span class="pill pill-ok"><span class="dot"></span>Tuyến khoẻ</span>
          <span class="pill pill-accent">Tuyến &ge; 2-hop</span>
          <span class="pill pill-danger"><span class="dot"></span>Mất Relay / Offline</span>
          <button class="btn btn-sm" id="tp-refresh" type="button">Làm mới</button>
        </div>
      </div>

      <div class="topo-wrap">
        <svg id="tp-svg" class="topo-svg" viewBox="0 0 920 430" xmlns="http://www.w3.org/2000/svg"></svg>
      </div>
    </div>

    <div class="split-2">
      <div class="panel">
        <div class="panel-header">
          <h3 class="panel-title">Bảng Định tuyến Hiện thời</h3>
        </div>
        <div class="table-scroll" style="max-height:280px;">
          <table class="data-table">
            <thead>
              <tr>
                <th>Node</th>
                <th>Vai trò</th>
                <th>Parent</th>
                <th>Số hop</th>
                <th>RSSI / LQI</th>
                <th>Trạng thái</th>
              </tr>
            </thead>
            <tbody id="tp-route-tbody"></tbody>
          </table>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <h3 class="panel-title">Nhật ký Tự chữa lành &amp; Chuyển tuyến (T6)</h3>
        </div>
        <div class="table-scroll" style="max-height:280px;">
          <table class="data-table">
            <thead>
              <tr>
                <th>Thời điểm</th>
                <th>Sự kiện</th>
                <th>Node</th>
                <th>Chi tiết</th>
              </tr>
            </thead>
            <tbody id="tp-events-tbody"></tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  function buildPositions(nodes) {
    const pos = new Map();
    // Gateway ở đỉnh giữa
    pos.set(0, { x: 460, y: 62 });

    const relays = nodes.filter((n) => n.role === 'relay');
    const leaves = nodes.filter((n) => n.role !== 'relay');

    const rCount = Math.max(1, relays.length);
    relays.forEach((n, idx) => {
      const span = 420;
      const x = rCount === 1 ? 460 : 460 - span / 2 + (span * idx) / (rCount - 1);
      pos.set(n.node_id, { x, y: 205 });
    });

    const lCount = Math.max(1, leaves.length);
    leaves.forEach((n, idx) => {
      const span = 620;
      const x = lCount === 1 ? 460 : 460 - span / 2 + (span * idx) / (lCount - 1);
      pos.set(n.node_id, { x, y: 355 });
    });

    return pos;
  }

  function renderSvg() {
    const svg = document.getElementById('tp-svg');
    if (!svg) return;

    const gw = topo.gateway || {};
    let nodes = topo.nodes && topo.nodes.length ? topo.nodes : [
      { node_id: 1, role: 'relay', online: false, hops: 1, parent_node_id: 0 },
      { node_id: 2, role: 'relay', online: false, hops: 1, parent_node_id: 0 },
      { node_id: 3, role: 'leaf', online: false, hops: 2, parent_node_id: 1 },
      { node_id: 4, role: 'leaf', online: false, hops: 2, parent_node_id: 2 },
      { node_id: 5, role: 'leaf', online: false, hops: 2, parent_node_id: 2 },
    ];
    const nodeById = new Map(nodes.map((n) => [n.node_id, n]));
    const pos = buildPositions(nodes);

    const links = (topo.links && topo.links.length)
      ? topo.links
      : nodes.filter((n) => n.parent_node_id !== null && n.parent_node_id !== undefined)
          .map((n) => ({ child: n.node_id, parent: n.parent_node_id, rssi: n.rssi, lqi: n.lqi, online: n.online, hops: n.hops }));

    const linkEls = [];
    for (const lk of links) {
      const pChild = pos.get(lk.child);
      const pParent = pos.get(lk.parent) || pos.get(0);
      if (!pChild || !pParent) continue;
      const childNode = nodeById.get(lk.child);
      const parentNode = lk.parent === 0 ? { online: gw.online !== false } : nodeById.get(lk.parent);
      const broken = !childNode?.online || (parentNode && !parentNode.online);
      const isMulti = (childNode?.hops || 0) >= 2;

      const stroke = broken ? '#ef4444' : (isMulti ? '#38bdf8' : '#22c55e');
      const dash = broken ? 'stroke-dasharray="7,5"' : '';
      const width = isMulti ? 2.8 : 2.4;

      const mx = (pChild.x + pParent.x) / 2;
      const my = (pChild.y + pParent.y) / 2;
      const metric = (lk.rssi !== null && lk.rssi !== undefined)
        ? `${lk.rssi} dBm · LQI ${lk.lqi ?? '--'}`
        : (broken ? 'MẤT ĐƯỜNG' : 'Chờ gói');

      linkEls.push(`
        <line x1="${pChild.x}" y1="${pChild.y - 26}" x2="${pParent.x}" y2="${pParent.y + 26}"
              stroke="${stroke}" stroke-width="${width}" ${dash} opacity="0.9" />
        <g transform="translate(${mx}, ${my})">
          <rect x="-58" y="-11" width="116" height="22" rx="6" fill="#0f172a" stroke="${stroke}" stroke-width="1" opacity="0.94" />
          <text x="0" y="4" text-anchor="middle" fill="#e2e8f0" font-size="10.5" font-family="Consolas, monospace">${escapeHtml(metric)}</text>
        </g>
      `);
    }

    // Vẽ Gateway Coordinator (ESP32-C6)
    const gwOnline = Boolean(gw.online);
    const gwColor = gwOnline ? '#22c55e' : '#f59e0b';
    const gwSub = gw.pan_id
      ? `PAN 0x${Number(gw.pan_id).toString(16).toUpperCase()} · CH ${gw.channel ?? '--'} · WiFi ${gw.wifi_rssi ?? '--'} dBm`
      : 'Chưa nhận gói đồng bộ từ ESP32-C6';

    const nodeEls = [`
      <g transform="translate(460, 62)">
        <rect x="-115" y="-28" width="230" height="56" rx="12" fill="#1e293b" stroke="${gwColor}" stroke-width="2.5" />
        <text x="0" y="-5" text-anchor="middle" fill="#f8fafc" font-weight="800" font-size="13.5">
          GATEWAY ${escapeHtml(gw.gw_id || 'GW-C6-01')} (ESP32-C6)
        </text>
        <text x="0" y="14" text-anchor="middle" fill="#94a3b8" font-size="11" font-family="Consolas, monospace">
          ${escapeHtml(gwSub)}
        </text>
      </g>
    `];

    for (const n of nodes) {
      const p = pos.get(n.node_id);
      if (!p) continue;
      const isRelay = n.role === 'relay';
      const hasAlert = (n.open_alerts || []).length > 0;
      const relayLost = isRelay && !n.online && n.last_seen_ms;

      let stroke = isRelay ? '#a78bfa' : '#38bdf8';
      let fill = '#151e30';
      if (!n.online) {
        stroke = isRelay ? '#ef4444' : '#f59e0b';
        if (relayLost) fill = '#3b1219';
      } else if (hasAlert) {
        stroke = '#ef4444';
      }

      const roleTxt = isRelay ? 'RELAY ROUTER' : 'LEAF (SED)';
      const hopTxt = n.hops ? `${n.hops}-hop` : '--';
      const tempTxt = n.last_temp_c !== null && n.last_temp_c !== undefined ? `${fmtTemp(n.last_temp_c)}°C` : '--°C';

      nodeEls.push(`
        <g transform="translate(${p.x}, ${p.y})" style="cursor:pointer" data-jump-node="${n.node_id}">
          ${relayLost ? `<rect x="-88" y="-36" width="176" height="72" rx="15" fill="none" stroke="#ef4444" stroke-width="1.5" stroke-dasharray="4,4" />` : ''}
          <rect x="-82" y="-30" width="164" height="60" rx="11" fill="${fill}" stroke="${stroke}" stroke-width="2.3" />
          <text x="0" y="-8" text-anchor="middle" fill="#f8fafc" font-weight="800" font-size="13">
            Node #${n.node_id} · ${tempTxt}
          </text>
          <text x="0" y="10" text-anchor="middle" fill="#cbd5e1" font-size="10.5" font-weight="600">
            ${roleTxt} (${hopTxt})
          </text>
          <text x="0" y="23" text-anchor="middle" fill="${n.online ? '#4ade80' : '#f87171'}" font-size="10">
            ${n.online ? '● Trực tuyến' : '● Mất kết nối'}
          </text>
        </g>
      `);
    }

    svg.innerHTML = linkEls.join('') + nodeEls.join('');
    svg.querySelectorAll('[data-jump-node]').forEach((g) => {
      g.addEventListener('click', () => {
        location.hash = `#/node/${g.getAttribute('data-jump-node')}`;
      });
    });
  }

  function renderTables() {
    const rtbody = document.getElementById('tp-route-tbody');
    const nodes = topo.nodes || [];
    rtbody.innerHTML = nodes.length ? nodes.map((n) => {
      const pName = n.parent_node_id === 0 ? 'Gateway #0' : (n.parent_node_id ? `Relay #${n.parent_node_id}` : fmtHexShort(n.parent_short));
      return `
        <tr>
          <td><a href="#/node/${n.node_id}"><strong>Node #${n.node_id}</strong></a></td>
          <td><span class="pill ${n.role === 'relay' ? 'pill-relay' : 'pill-accent'}">${n.role}</span></td>
          <td>${escapeHtml(pName)}</td>
          <td><span class="pill ${(n.hops || 0) >= 2 ? 'pill-accent' : 'pill-muted'}">${n.hops ?? '--'}-hop</span></td>
          <td class="mono">${n.rssi ?? '--'} dBm / ${n.lqi ?? '--'}</td>
          <td>
            <span class="pill ${n.online ? 'pill-ok' : 'pill-danger'}">${n.online ? 'Online' : 'Offline'}</span>
            <span style="font-size:11px;color:var(--text-soft);margin-left:4px;">${fmtAgo(n.last_seen_ms)}</span>
          </td>
        </tr>
      `;
    }).join('') : `<tr><td colspan="6" style="text-align:center;color:var(--text-muted)">Chưa có node nào gia nhập mạng</td></tr>`;

    const etbody = document.getElementById('tp-events-tbody');
    const routingTypes = new Set(['relay_lost', 'relay_recovered', 'route_changed', 'node_offline', 'node_online', 'node_joined']);
    const filtered = recentEvents.filter((e) => routingTypes.has(e.type)).slice(0, 25);
    etbody.innerHTML = filtered.length ? filtered.map((e) => {
      const cls = (e.type === 'relay_lost' || e.type === 'node_offline')
        ? 'pill-danger'
        : (e.type === 'route_changed' ? 'pill-warn' : 'pill-ok');
      return `
        <tr>
          <td>${fmtTime(e.ts_ms)}</td>
          <td><span class="pill ${cls}">${escapeHtml(e.type)}</span></td>
          <td>${e.node_id ? `Node #${e.node_id}` : 'GW'}</td>
          <td>${escapeHtml(e.detail)}</td>
        </tr>
      `;
    }).join('') : `<tr><td colspan="4" style="text-align:center;color:var(--text-muted)">Chưa có biến động định tuyến</td></tr>`;
  }

  async function loadTopology() {
    const [tRes, eRes] = await Promise.all([
      apiFetch('/api/v1/topology'),
      apiFetch('/api/v1/events?limit=40'),
    ]);
    topo = tRes;
    recentEvents = eRes.items || [];
    renderSvg();
    renderTables();
  }

  document.getElementById('tp-refresh')?.addEventListener('click', loadTopology);

  let reloadTimer = null;
  function scheduleReload() {
    clearTimeout(reloadTimer);
    reloadTimer = setTimeout(() => loadTopology().catch(() => {}), 350);
  }

  cleanups.push(
    ctx.liveSocket.on('node', scheduleReload),
    ctx.liveSocket.on('event', (ev) => {
      if (ev) {
        recentEvents.unshift(ev);
        renderTables();
        scheduleReload();
      }
    }),
    ctx.liveSocket.on('alert', scheduleReload)
  );

  await loadTopology();

  return () => {
    clearTimeout(reloadTimer);
    for (const fn of cleanups) fn();
  };
}
