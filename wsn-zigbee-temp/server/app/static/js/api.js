// Tiện ích gọi API, quản lý JWT, nạp động Chart.js (Tier-2) và IntersectionObserver (Tier-2 & Tier-3)

const TOKEN_KEY = 'wsn_jwt_token';
const USER_KEY = 'wsn_user_info';

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function setAuth(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

let _onUnauthorized = null;
export function setUnauthorizedHandler(fn) {
  _onUnauthorized = fn;
}

export async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await fetch(path, { ...options, headers });
  if (res.status === 401 && !path.includes('/auth/login')) {
    if (_onUnauthorized) _onUnauthorized();
    throw new Error('Phiên đăng nhập đã hết hạn');
  }
  const ct = res.headers.get('content-type') || '';
  const data = ct.includes('application/json') ? await res.json() : await res.text();
  if (!res.ok) {
    const msg = (data && data.detail) ? (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)) : `Lỗi HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

export async function downloadExport(path, fallbackFilename = 'export.csv') {
  const headers = new Headers();
  const token = getToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const res = await fetch(path, { headers });
  if (!res.ok) {
    throw new Error(`Không thể xuất file (HTTP ${res.status})`);
  }
  const blob = await res.blob();
  const disp = res.headers.get('content-disposition') || '';
  const m = disp.match(/filename="?([^"]+)"?/i);
  const filename = m ? m[1] : fallbackFilename;

  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

// ---------------- Nạp động Chart.js theo nhu cầu (On-demand Lazy Load) ----------------
let _chartPromise = null;
export function isChartLoaded() {
  return Boolean(globalThis.Chart);
}

export async function loadChartJs() {
  if (globalThis.Chart) return globalThis.Chart;
  if (!_chartPromise) {
    _chartPromise = import('/lib/vendor/chart.umd.min.js')
      .then((mod) => globalThis.Chart || mod.Chart || mod.default)
      .catch(() => new Promise((resolve, reject) => {
        const s = document.createElement('script');
        s.src = '/lib/vendor/chart.umd.min.js';
        s.onload = () => resolve(globalThis.Chart);
        s.onerror = () => reject(new Error('Không nạp được chart.umd.min.js'));
        document.head.appendChild(s);
      }))
      .then((C) => {
        window.dispatchEvent(new CustomEvent('wsn:lazy-loaded', { detail: { name: 'chart.js' } }));
        return C;
      });
  }
  return _chartPromise;
}

// ---------------- Tier-2: Quan sát thẻ cuộn vào Viewport ----------------
export function observeInViewport(element, onVisible, rootMargin = '80px') {
  if (!('IntersectionObserver' in window)) {
    onVisible();
    return () => {};
  }
  let done = false;
  const io = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting && !done) {
        done = true;
        io.disconnect();
        onVisible();
        break;
      }
    }
  }, { rootMargin });
  io.observe(element);
  return () => io.disconnect();
}

// ---------------- Tier-3: Cuộn vô tận theo Cursor (next_before_id) ----------------
export function createCursorScroller({ container, sentinel, fetchPage }) {
  let nextBeforeId = null;
  let hasMore = true;
  let loading = false;
  let destroyed = false;

  async function loadNext(reset = false) {
    if (destroyed || loading) return;
    if (reset) {
      nextBeforeId = null;
      hasMore = true;
    }
    if (!hasMore) return;
    loading = true;
    if (sentinel) sentinel.textContent = 'Đang tải thêm dữ liệu...';
    try {
      const res = await fetchPage(nextBeforeId);
      if (destroyed) return;
      nextBeforeId = res.next_before_id ?? null;
      hasMore = nextBeforeId !== null;
      if (sentinel) {
        sentinel.textContent = hasMore
          ? 'Cuộn xuống để tải tiếp (Cursor Pagination)...'
          : 'Đã hiển thị toàn bộ dữ liệu';
      }
    } catch (err) {
      if (sentinel) sentinel.textContent = `Lỗi tải dữ liệu: ${err.message}`;
    } finally {
      loading = false;
    }
  }

  let io = null;
  if ('IntersectionObserver' in window && sentinel) {
    io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting) && hasMore && !loading) {
        loadNext(false);
      }
    }, { root: container || null, rootMargin: '120px' });
    io.observe(sentinel);
  }

  return {
    reload: () => loadNext(true),
    loadMore: () => loadNext(false),
    destroy: () => {
      destroyed = true;
      if (io) io.disconnect();
    },
  };
}

// ---------------- Formatters & Helpers ----------------
export const FLAG_DEFS = [
  { bit: 1 << 0, code: 'TEMP_HIGH', label: 'Quá nhiệt', cls: 'pill-danger' },
  { bit: 1 << 1, code: 'TEMP_LOW', label: 'Dưới ngưỡng', cls: 'pill-warn' },
  { bit: 1 << 2, code: 'SENSOR_ERR', label: 'Lỗi cảm biến', cls: 'pill-danger' },
  { bit: 1 << 3, code: 'HW_ALERT', label: 'Cờ HW MCP9808', cls: 'pill-warn' },
  { bit: 1 << 4, code: 'LATE', label: 'Gửi bù (Late)', cls: 'pill-accent' },
  { bit: 1 << 5, code: 'IS_RELAY', label: 'Relay', cls: 'pill-relay' },
];

export function decodeFlags(flags = 0) {
  return FLAG_DEFS.filter((f) => (flags & f.bit) !== 0);
}

export function fmtTemp(v) {
  return (v === null || v === undefined || Number.isNaN(Number(v))) ? '--' : Number(v).toFixed(2);
}

export function fmtTime(ms) {
  if (!ms) return '--';
  const d = new Date(Number(ms));
  return d.toLocaleTimeString('vi-VN', { hour12: false }) + ' ' + d.toLocaleDateString('vi-VN');
}

export function fmtShortTime(ms) {
  if (!ms) return '--';
  return new Date(Number(ms)).toLocaleTimeString('vi-VN', { hour12: false });
}

export function fmtAgo(ms) {
  if (!ms) return 'chưa có';
  const diffS = Math.max(0, Math.round((Date.now() - Number(ms)) / 1000));
  if (diffS < 5) return 'vừa xong';
  if (diffS < 60) return `${diffS} giây trước`;
  if (diffS < 3600) return `${Math.floor(diffS / 60)} phút trước`;
  return `${Math.floor(diffS / 3600)} giờ trước`;
}

export function fmtHexShort(addr) {
  if (addr === null || addr === undefined) return '--';
  return '0x' + Number(addr).toString(16).toUpperCase().padStart(4, '0');
}

export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export function showToast(message, kind = 'info') {
  const box = document.getElementById('toast-container');
  if (!box) return;
  const el = document.createElement('div');
  el.className = `toast toast-${kind}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 4500);
}
