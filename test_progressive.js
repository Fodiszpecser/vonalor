(() => {
  'use strict';

  // Test 1: Basic state object
  const state = {
    config: null,
    locales: { hu: null, en: null },
    lang: 'hu',
    snapshot: null,
    profile: null,
    grades: [],
    incidents: [],
    ws: null,
    wsConnected: false,
    reconnectTimer: null,
    lastFlashAt: 0,
    topZIndex: 20,
    dismissedReminderIds: new Set(),
    pending: {
      delayReason: false,
      customStop: false,
      incident: false,
      grade: false,
      resolve: false,
      settings: false,
      profileReset: false,
      reminderDismiss: false,
    },
  };

  // Test 2: Helper functions
  const $ = (id) => document.getElementById(id);
  const qsa = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function parseDelaySec(value) {
    if (value === null || value === undefined || value === '') return null;
    const n = Number(value);
    if (!Number.isFinite(n)) return null;
    return n;
  }

  function delayDisplay(delaySec) {
    const v = parseDelaySec(delaySec);
    if (v === null) return '--:--';
    const sign = v >= 0 ? '+' : '-';
    const abs = Math.abs(Math.round(v));
    const m = Math.floor(abs / 60);
    const s = abs % 60;
    return `${sign}${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function t(key, fallback = '') {
    const lang = 'hu';
    return fallback || key;
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  }

  function show(id, visible) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.toggle('hidden', !visible);
  }

  function delayDisplay(delaySec) {
    const v = parseDelaySec(delaySec);
    if (v === null) return '--:--';
    const sign = v >= 0 ? '+' : '-';
    const abs = Math.abs(Math.round(v));
    const m = Math.floor(abs / 60);
    const s = abs % 60;
    return `${sign}${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function parseClock(value) {
    const match = value.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
    if (!match) return null;
    const hour = parseInt(match[1]) % 24;
    const minute = parseInt(match[2]) % 60;
    const second = parseInt(match[3] || 0) % 60;
    return `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:${String(second).padStart(2, '0')}`;
  }

  function gameTimeDisplay(hourValue, timeValue) {
    if (typeof timeValue === 'string' && timeValue.trim()) {
      const s = timeValue.trim();
      const m = s.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
      if (m) {
        const hh = String(Math.max(0, Math.min(23, Number(m[1])))).padStart(2, '0');
        const mm = String(Math.max(0, Math.min(59, Number(m[2])))).padStart(2, '0');
        if (m[3] !== undefined) {
          const ss = String(Math.max(0, Math.min(59, Number(m[3])))).padStart(2, '0');
          return `${hh}:${mm}:${ss}`;
        }
        return `${hh}:${mm}`;
      }
      return s;
    }
    if (hourValue === null || hourValue === undefined || Number.isNaN(Number(hourValue))) return '--:--';
    const h = Math.max(0, Math.min(23, Math.floor(Number(hourValue))));
    return String(h).padStart(2, '0') + ':00';
  }

  function init() {
    console.log('init');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();