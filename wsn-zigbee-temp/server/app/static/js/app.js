// Khởi tạo SPA, xác thực JWT và Tier-1 Route/Tab Code-Splitting bằng dynamic import()

import {
  apiFetch,
  clearAuth,
  getStoredUser,
  getToken,
  isChartLoaded,
  setAuth,
  setUnauthorizedHandler,
  showToast,
} from './api.js';
import { liveSocket } from './ws.js';

const VIEW_LOADERS = {
  overview: () => import('./views/overview.js'),
  node_detail: () => import('./views/node_detail.js'),
  topology: () => import('./views/topology.js'),
  alerts: () => import('./views/alerts.js'),
  network: () => import('./views/network.js'),
  admin: () => import('./views/admin.js'),
};

const loadedModules = new Set(['core']);
let currentUser = null;
let activeCleanup = null;
let routeSeq = 0;

function updateLazyBadge() {
  const el = document.getElementById('lazy-status');
  if (!el) return;
  const mods = Array.from(loadedModules);
  if (isChartLoaded() && !mods.includes('chart.js')) mods.push('chart.js');
  el.textContent = `Lazy: ${mods.length} module`;
  el.title = `Các module đã nạp theo yêu cầu: ${mods.join(', ')}`;
}

window.addEventListener('wsn:lazy-loaded', (e) => {
  if (e.detail && e.detail.name) loadedModules.add(e.detail.name);
  updateLazyBadge();
});

// ---------------- Giao diện Sáng / Tối ----------------
function initTheme() {
  const saved = localStorage.getItem('wsn_theme') || 'dark';
  applyTheme(saved);
  document.getElementById('theme-toggle')?.addEventListener('click', () => {
    const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    applyTheme(next);
  });
}

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem('wsn_theme', theme);
  const btn = document.getElementById('theme-toggle');
  if (btn) btn.textContent = theme === 'dark' ? 'Giao diện Sáng' : 'Giao diện Tối';
  window.dispatchEvent(new CustomEvent('wsn:theme', { detail: { theme } }));
}

// ---------------- Cảnh báo trên thanh Header ----------------
async function refreshAlertCounter() {
  if (!currentUser) return;
  try {
    const res = await apiFetch('/api/v1/alerts?state=open&limit=100');
    const cnt = (res.items || []).length;
    const badge = document.getElementById('header-alert-badge');
    if (badge) {
      badge.textContent = `${cnt} Cảnh báo`;
      badge.className = cnt > 0 ? 'pill pill-danger' : 'pill pill-ok';
    }
  } catch {}
}

// ---------------- Điều hướng Tab (Tier-1 Lazy Loading) ----------------
function parseRoute() {
  const hash = (location.hash || '#/overview').replace(/^#\/?/, '');
  const parts = hash.split('/').filter(Boolean);
  const head = parts[0] || 'overview';
  if (head === 'node') {
    return { view: 'node_detail', params: { nodeId: Number(parts[1] || 1) || 1 } };
  }
  if (VIEW_LOADERS[head]) {
    return { view: head, params: {} };
  }
  return { view: 'overview', params: {} };
}

async function navigate() {
  if (!currentUser) return;
  const seq = ++routeSeq;
  const { view, params } = parseRoute();

  document.querySelectorAll('.tab-link').forEach((a) => {
    a.classList.toggle('active', a.dataset.tab === view);
  });

  if (typeof activeCleanup === 'function') {
    try {
      activeCleanup();
    } catch (e) {
      console.error(e);
    }
    activeCleanup = null;
  }

  const root = document.getElementById('view-root');
  if (!loadedModules.has(view)) {
    root.innerHTML = `<div class="loading-box">Đang nạp động module <code>${view}.js</code>...</div>`;
  }

  try {
    const mod = await VIEW_LOADERS[view]();
    if (seq !== routeSeq) return;
    loadedModules.add(view);
    updateLazyBadge();
    root.innerHTML = '';
    activeCleanup = await mod.mount(root, {
      user: currentUser,
      isAdmin: currentUser.role === 'admin',
      params,
      liveSocket,
      refreshAlertCounter,
    });
  } catch (err) {
    root.innerHTML = `<div class="panel"><div class="form-error">Không thể tải trang ${view}: ${err.message}</div></div>`;
  }
}

// ---------------- Đăng nhập / Khởi chạy ----------------
function showLogin() {
  currentUser = null;
  liveSocket.stop();
  if (typeof activeCleanup === 'function') {
    try { activeCleanup(); } catch {}
    activeCleanup = null;
  }
  document.getElementById('app-shell')?.classList.add('hidden');
  document.getElementById('login-overlay')?.classList.remove('hidden');
}

function showApp(user) {
  currentUser = user;
  document.getElementById('login-overlay')?.classList.add('hidden');
  document.getElementById('app-shell')?.classList.remove('hidden');

  const userLbl = document.getElementById('user-label');
  const roleBadge = document.getElementById('role-badge');
  const adminTab = document.getElementById('nav-admin-tab');
  if (userLbl) userLbl.textContent = user.username;
  if (roleBadge) {
    roleBadge.textContent = user.role.toUpperCase();
    roleBadge.className = `role-badge ${user.role === 'admin' ? 'role-admin' : 'role-viewer'}`;
  }
  if (adminTab) {
    adminTab.textContent = user.role === 'admin' ? 'Quản trị Từ xa' : 'Cấu hình (Chỉ xem)';
  }

  liveSocket.start();
  refreshAlertCounter();
  updateLazyBadge();
  navigate();
}

function bindGlobalEvents() {
  setUnauthorizedHandler(() => {
    clearAuth();
    showLogin();
  });

  window.addEventListener('hashchange', () => navigate());

  document.getElementById('logout-btn')?.addEventListener('click', () => {
    clearAuth();
    showLogin();
  });

  document.getElementById('login-form')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const errBox = document.getElementById('login-error');
    const btn = document.getElementById('login-submit');
    const username = document.getElementById('login-username').value.trim();
    const password = document.getElementById('login-password').value;
    errBox.classList.add('hidden');
    btn.disabled = true;
    try {
      const res = await apiFetch('/api/v1/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      });
      const user = { username: res.username || username, role: res.role };
      setAuth(res.access_token, user);
      showApp(user);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove('hidden');
    } finally {
      btn.disabled = false;
    }
  });

  liveSocket.on('status', ({ connected }) => {
    const badge = document.getElementById('ws-badge');
    const txt = document.getElementById('ws-text');
    if (!badge || !txt) return;
    badge.className = connected ? 'pill pill-ok' : 'pill pill-warn';
    txt.textContent = connected ? 'WS LIVE' : 'WS Đang kết nối lại...';
  });

  liveSocket.on('alert', (a) => {
    refreshAlertCounter();
    if (a && a.state === 'open' && !a.acked) {
      showToast(`Cảnh báo [${a.type}] Node ${a.node_id}: ${a.message}`, 'danger');
    }
  });

  liveSocket.on('event', (e) => {
    if (!e) return;
    if (e.type === 'relay_lost') {
      showToast(`MẤT RELAY Node ${e.node_id}: ${e.detail}`, 'danger');
    } else if (e.type === 'route_changed') {
      showToast(`Định tuyến lại Node ${e.node_id}: ${e.detail}`, 'warn');
    } else if (e.type === 'relay_recovered') {
      showToast(`Relay Node ${e.node_id} đã hoạt động trở lại`, 'ok');
    }
  });

  liveSocket.on('command', (c) => {
    if (!c) return;
    if (c.status === 'ok') {
      showToast(`Lệnh #${c.cmd_id} (${c.type}) hoàn tất thành công`, 'ok');
    } else if (c.status === 'fail' || c.status === 'timeout') {
      showToast(`Lệnh #${c.cmd_id} (${c.type}) ${c.status}: ${c.detail || ''}`, 'warn');
    }
  });
}

async function boot() {
  initTheme();
  bindGlobalEvents();
  const token = getToken();
  if (!token) {
    showLogin();
    return;
  }
  try {
    const me = await apiFetch('/api/v1/auth/me');
    showApp(me);
  } catch {
    const cached = getStoredUser();
    if (cached && getToken()) {
      showApp(cached);
    } else {
      clearAuth();
      showLogin();
    }
  }
}

boot();
