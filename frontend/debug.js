(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const eventsEl = $('events');
  const statusEl = $('dbgStatus');
  const countEl = $('dbgCount');
  const limitSel = $('limitSel');
  const btnRefresh = $('btnRefresh');
  const btnAuto = $('btnAuto');
  const btnClear = $('btnClear');
  const telStatus = $('telStatus');
  const telKeys = $('telKeys');
  const telDelayRaw = $('telDelayRaw');
  const telProbe = $('telProbe');
  const telNormalized = $('telNormalized');

  let auto = false;
  let timer = null;

  function esc(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtTs(ts) {
    if (!ts) return '—';
    const d = new Date(ts * 1000);
    if (Number.isNaN(d.getTime())) return '—';
    return d.toLocaleString('hu-HU', { hour12: false });
  }

  function pretty(v) {
    if (v === null || v === undefined) return 'null';
    if (typeof v === 'string') return v;
    try { return JSON.stringify(v, null, 2); } catch { return String(v); }
  }

  function badgeHtml(ev) {
    if (ev.fallback_used) return '<span class="badge badge-fallback">FALLBACK</span>';
    if (ev.error) return '<span class="badge badge-error">ERROR</span>';
    return '<span class="badge badge-ok">AI OK</span>';
  }

  function modeLabel(mode) {
    const m = String(mode || '').toLowerCase();
    if (m === 'delay') return 'Delay decision (50% trigger)';
    if (m === 'incident') return 'Incident directive';
    if (m === 'grading') return 'Driver grading';
    return mode || 'unknown';
  }

  function render(events, config) {
    countEl.textContent = String(events.length);
    if (!events.length) {
      eventsEl.innerHTML = `
        <div class="panel">
          <div class="muted">Még nincs AI hívás naplózva. / No AI calls logged yet.</div>
          <div class="debug-note">Indíts egy 50% késés döntést, jelents be incidenst, vagy futtass értékelést a főoldalon.</div>
        </div>`;
      return;
    }

    eventsEl.innerHTML = events.map((ev, idx) => {
      const req = ev.request || {};
      const reqBody = req.body || null;
      const inputPayload = ev.input_payload ?? null;
      const raw = ev.response_raw_text ?? null;
      const cleaned = ev.response_cleaned_text ?? null;
      const parsed = ev.parsed ?? null;
      const finalResult = ev.final_result ?? null;
      const err = ev.error || ev.fallback_reason || '';

      const meta = [
        `#${idx + 1}`,
        fmtTs(ev.ts),
        modeLabel(ev.mode),
        `duration=${ev.duration_ms ?? '—'}ms`,
        config?.nvidia_model ? `model=${config.nvidia_model}` : null,
      ].filter(Boolean).join(' | ');

      return `
        <div class="debug-card">
          <div class="debug-card-head">
            <div>
              <div class="debug-title">${esc(modeLabel(ev.mode))} ${badgeHtml(ev)}</div>
              <div class="debug-meta">${esc(meta)}</div>
              ${err ? `<div class="debug-note" style="color:#ffcf6a;">Fallback / error: ${esc(String(err))}</div>` : ''}
            </div>
            <div class="debug-meta">${esc(ev.request?.url || '')}</div>
          </div>
          <div class="debug-grid">
            <div class="debug-block">
              <h3>Sent to AI (request body)</h3>
              <pre class="debug-pre">${esc(pretty(reqBody || { note: 'No request body (likely fallback before API call)', input_payload: inputPayload }))}</pre>
            </div>
            <div class="debug-block">
              <h3>AI reply (raw content)</h3>
              <pre class="debug-pre">${esc(raw ?? '— (no raw AI response captured)')}</pre>
            </div>
            <div class="debug-block">
              <h3>AI reply (cleaned JSON text)</h3>
              <pre class="debug-pre">${esc(cleaned ?? '—')}</pre>
            </div>
            <div class="debug-block">
              <h3>Final parsed/used result (after validation/fallback)</h3>
              <pre class="debug-pre">${esc(pretty(finalResult || parsed || { error: err || 'no result' }))}</pre>
            </div>
          </div>
          <div style="padding:0 10px 10px 10px;">
            <div class="debug-block">
              <h3>Input payload (app context sent into prompt)</h3>
              <pre class="debug-pre">${esc(pretty(inputPayload))}</pre>
            </div>
          </div>
        </div>
      `;
    }).join('');
  }

  function renderTelemetry(snap) {
    const dbg = snap?.telemetry_debug || {};
    const tel = snap?.telemetry || {};
    const meta = snap?.telemetry_meta || {};
    const normalized = dbg.normalized || {};
    telKeys.textContent = pretty(dbg.latest_raw_keys ?? []);
    telDelayRaw.textContent = pretty(dbg.latest_delay_keys ?? {});
    telProbe.textContent = pretty(dbg.debug_probe ?? null);
    telNormalized.textContent = pretty({
      delay_sec: normalized.delay_sec ?? tel.delay_sec ?? null,
      delay_display: meta.delay_display ?? '—',
      scheduled_runtime_sec: normalized.scheduled_runtime_sec ?? tel.scheduled_runtime_sec ?? null,
      tour_completion_pct: normalized.tour_completion_pct ?? tel.tour_completion_pct ?? null,
      next_stops: meta.next_stops ?? tel.next_stops ?? [],
      in_game_time: normalized.in_game_time ?? tel.in_game_time ?? null,
    });
  }

  async function loadTelemetry() {
    if (!telStatus) return;
    telStatus.textContent = 'Betöltés / Loading...';
    try {
      const res = await fetch('/api/state', { cache: 'no-store' });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      renderTelemetry(data.state || {});
      telStatus.textContent = `Frissítve / Updated: ${new Date().toLocaleTimeString('hu-HU', { hour12: false })}`;
    } catch (e) {
      telStatus.textContent = `Hiba / Error: ${e.message}`;
    }
  }

  async function load() {
    const limit = Number(limitSel.value || 20);
    statusEl.textContent = 'Betöltés / Loading...';
    try {
      const res = await fetch(`/api/debug/ai?limit=${encodeURIComponent(limit)}`, { cache: 'no-store' });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      render(data.events || [], data.config || {});
      statusEl.textContent = `Frissítve / Updated: ${new Date().toLocaleTimeString('hu-HU', { hour12: false })}`;
    } catch (e) {
      statusEl.textContent = `Hiba / Error: ${e.message}`;
    }
    await loadTelemetry();
  }

  async function clearLog() {
    if (!window.confirm('Törlöd az AI debug naplót? / Clear AI debug log?')) return;
    try {
      const res = await fetch('/api/debug/ai/clear', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.ok === false) throw new Error(data.detail || `HTTP ${res.status}`);
      await load();
    } catch (e) {
      statusEl.textContent = `Hiba / Error: ${e.message}`;
    }
  }

  function setAuto(next) {
    auto = next;
    btnAuto.textContent = `Auto frissítés: ${auto ? 'BE' : 'KI'}`;
    btnAuto.className = `btn ${auto ? 'btn-primary' : 'btn-secondary'}`;
    if (timer) { clearInterval(timer); timer = null; }
    if (auto) timer = setInterval(load, 3000);
  }

  btnRefresh.addEventListener('click', load);
  btnClear.addEventListener('click', clearLog);
  btnAuto.addEventListener('click', () => setAuto(!auto));
  limitSel.addEventListener('change', load);

  load();
})();
