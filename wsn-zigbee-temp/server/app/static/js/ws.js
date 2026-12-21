// Kết nối WebSocket /ws/live tự động reconnect và phân phối sự kiện realtime

import { getToken } from './api.js';

class LiveSocket {
  constructor() {
    this.ws = null;
    this.listeners = new Map();
    this.shouldRun = false;
    this.retryMs = 1000;
    this.reconnectTimer = null;
    this.pingTimer = null;
    this.connected = false;
  }

  on(type, handler) {
    if (!this.listeners.has(type)) {
      this.listeners.set(type, new Set());
    }
    this.listeners.get(type).add(handler);
    return () => {
      const set = this.listeners.get(type);
      if (set) set.delete(handler);
    };
  }

  emit(type, data) {
    const set = this.listeners.get(type);
    if (set) {
      for (const fn of set) {
        try {
          fn(data);
        } catch (err) {
          console.error('WS handler error:', err);
        }
      }
    }
  }

  start() {
    this.shouldRun = true;
    this._connect();
  }

  stop() {
    this.shouldRun = false;
    clearTimeout(this.reconnectTimer);
    clearInterval(this.pingTimer);
    if (this.ws) {
      try {
        this.ws.close();
      } catch {}
      this.ws = null;
    }
    this._setStatus(false);
  }

  _setStatus(ok) {
    this.connected = ok;
    this.emit('status', { connected: ok });
  }

  _connect() {
    if (!this.shouldRun) return;
    const token = getToken();
    if (!token) return;

    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${proto}//${location.host}/ws/live?token=${encodeURIComponent(token)}`;
    try {
      this.ws = new WebSocket(url);
    } catch {
      this._scheduleReconnect();
      return;
    }

    this.ws.onopen = () => {
      this.retryMs = 1000;
      this._setStatus(true);
      clearInterval(this.pingTimer);
      this.pingTimer = setInterval(() => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send('ping');
        }
      }, 25000);
    };

    this.ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg && msg.type) {
          this.emit(msg.type, msg.data);
          this.emit('*', msg);
        }
      } catch {}
    };

    this.ws.onclose = () => {
      clearInterval(this.pingTimer);
      this._setStatus(false);
      if (this.shouldRun) this._scheduleReconnect();
    };

    this.ws.onerror = () => {
      try {
        this.ws.close();
      } catch {}
    };
  }

  _scheduleReconnect() {
    clearTimeout(this.reconnectTimer);
    const wait = this.retryMs;
    this.retryMs = Math.min(15000, Math.round(this.retryMs * 1.6));
    this.reconnectTimer = setTimeout(() => this._connect(), wait);
  }
}

export const liveSocket = new LiveSocket();
