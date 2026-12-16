(() => {
  'use strict';

  // -------------------------
  // State
  // -------------------------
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

  const $ = (id) => document.getElementById(id);
  const qsa = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  // -------------------------
  // Utilities
  // -------------------------
  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }



  function delayDisplay(delaySec) {
    if (delaySec === null || delaySec === undefined || Number.isNaN(Number(delaySec))) return '—';
    const v = Number(delaySec);
    const sign = v >= 0 ? '+' : '-';
    const abs = Math.abs(Math.round(v));
    const m = Math.floor(abs / 60);
    const s = abs % 60;
    return `${sign}${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function t(key, fallback = '') {
    const lang = state.lang || 'hu';
    const dict = state.locales[lang] || state.locales.hu || {};
    if (dict && Object.prototype.hasOwnProperty.call(dict, key)) return dict[key];
    const en = state.locales.en || {};
    if (en && Object.prototype.hasOwnProperty.call(en, key)) return en[key];
    return fallback || key;
  }

  function setText(id, value) {
    const el = $(id);
    if (el) el.textContent = value;
  }

  function show(id, visible) {
    const el = $(id);
    if (!el) return;
    el.classList.toggle('hidden', !visible);
    if (el.id === 'warningActionRow') {
      el.style.display = visible ? 'flex' : 'none';
    }
  }

  function toastStatus(msg, isError = false) {
    const el = $('settingsStatus');
    if (el) {
      el.textContent = msg;
      el.style.color = isError ? '#ff9b9b' : '';
    }
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
      ...opts,
    });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = { raw: text }; }
    if (!res.ok) {
      const detail = data?.detail || data?.message || `HTTP ${res.status}`;
      throw new Error(detail);
    }
    return data;
  }

  // -------------------------
  // Locale / i18n
  // -------------------------
  async function loadLocales() {
    try {
      const [hu, en] = await Promise.all([
        api('/api/locales/hu').catch(() => null),
        api('/api/locales/en').catch(() => null),
      ]);
      if (hu) state.locales.hu = hu;
      if (en) state.locales.en = en;
    } catch {
      // fallback to minimal defaults; app still works
      state.locales.hu = state.locales.hu || {};
      state.locales.en = state.locales.en || {};
    }
  }

  function applyI18n() {
    const lang = state.lang || 'hu';
    document.documentElement.lang = lang;
    document.title = t('app_title', 'VONALŐR — Fődiszpécser');
    setText('brandSub', t('app_name', 'Vonalőr by Fődiszpécser'));
    setText('tabBtnTerminal', t('tab_terminal', 'Terminál'));
    setText('tabBtnProfile', t('tab_profile', 'Sofőr akta'));
    setText('tabBtnSettings', t('tab_settings', 'Beállítások'));
    setText('tabBtnTelemetry', t('tab_telemetry', 'Telemetria'));

    setText('lblRoute', state.lang === 'en' ? 'Line' : 'Viszonylat');
    setText('lblBus', state.lang === 'en' ? 'Bus' : 'Busz');
    setText('lblDelay', state.lang === 'en' ? 'Delay' : 'Késés');
    setText('lblCompletion', t('label_completion', 'Útvonal %'));
    setText('lblStop', (t('label_current_stop', 'Aktuális megálló') + ':'));
    setText('lblNextStops', t('label_next_stops', 'Következő megállók') + ':');
    const lblGameTime = $('lblGameTime'); if (lblGameTime) lblGameTime.textContent = state.lang === 'en' ? 'Game time' : 'Játékidő';
    const lblConn = $('lblConn'); if (lblConn) lblConn.textContent = state.lang === 'en' ? 'Connection' : 'Kapcsolat';
    const hdrRem = $('hdrReminders'); if (hdrRem) hdrRem.textContent = state.lang === 'en' ? 'FUTÁR reminder' : 'FUTÁR emlékeztető';
    const remHint = $('reminderHint'); if (remHint) remHint.textContent = state.lang === 'en' ? 'Click card to dismiss' : 'Kattints a kártyára az eltüntetéshez';

    setText('hdrDispatch', t('dispatch_title', 'Diszpécser / AI döntések'));
    setText('delayPromptTitle', t('delay_reason_title', 'Késés oka?'));
    setText('delayPromptText', t('banner_delay_active', '50%+ késés észlelve. Válaszd ki a késés okát.'));
    setText('btnReasonTraffic', t('delay_reason_traffic', 'Forgalom'));
    setText('btnReasonSlow', t('delay_reason_slow', 'Lassú haladás'));
    setText('delayPromptWaiting', t('delay_reason_waiting', 'Várakozás a sofőr válaszára...'));

    setText('customStopTitle', t('choose_stop_title', 'Válassz egy megállót!'));
    setText('customStopText', state.lang === 'en'
      ? 'The AI could not confidently pick a turnaround stop. Enter one manually (no new AI call).'
      : 'Az AI nem tudott biztos fordulómegállót választani. Add meg kézzel (nem indul új AI hívás).');
    $('customStopInput').placeholder = t('choose_stop_placeholder', 'Írd be vagy válaszd ki a megállót');
    setText('btnSaveCustomStop', t('choose_stop_save', 'Megálló mentése'));

    setText('dispatchEmpty', t('dispatch_empty', 'Nincs aktív üzenet.'));
    setText('lblDecision', t('label_decision', 'Döntés'));
    setText('lblSaveable', t('label_saveable', 'Még menthető'));
    setText('lblTargetStop', t('label_target_stop', 'Cél megálló'));
    setText('lblAction', t('label_action', 'Művelet'));
    setText('lblDispatchMsg', state.lang === 'en' ? 'Message' : 'Üzenet');

    setText('hdrIncident', t('incident_title', 'Esemény / incidens bejelentése'));
    setText('btnIncBreakdown', t('incident_breakdown', 'Műszaki hiba'));
    setText('btnIncDoor', t('incident_door', 'Ajtóhiba'));
    setText('btnIncElec', t('incident_electronics', 'Elektronikai hiba'));
    setText('btnIncCrash', t('incident_crash', 'Baleset'));
    setText('btnIncRouteClosed', t('incident_route_closed', 'Útlezárás'));
    setText('lblCustomIncident', t('incident_custom', 'Egyedi bejelentés'));
    $('customIncidentText').placeholder = t('incident_custom_placeholder', 'Egyedi incidens rövid leírása');
    setText('lblIncidentNote', state.lang === 'en' ? 'Note' : 'Megjegyzés');
    $('incidentNote').placeholder = t('incident_note_placeholder', 'Megjegyzés (opcionális)');
    setText('btnSendCustomIncident', state.lang === 'en' ? 'Send custom report' : 'Egyedi bejelentés küldése');
    setText('btnEndShift', t('shift_end', 'Műszak vége / Értékelés'));
    setText('incidentHint', state.lang === 'en'
      ? 'AI is called only on report/decision/grading gates. No continuous AI calls.'
      : 'Az AI csak bejelentéskor / döntési kapunál / értékeléskor hívódik. Nincs folyamatos AI hívás.');

    setText('hdrLog', t('log_title', 'Eseménynapló'));
    setText('btnClearLogView', state.lang === 'en' ? 'Refresh view' : 'Nézet frissítése');
    setText('logEmpty', t('log_empty', 'Még nincs naplóbejegyzés.'));

    setText('hdrProfile', t('profile_title', 'Sofőr akta'));
    setText('btnRefreshProfile', state.lang === 'en' ? 'Refresh' : 'Frissítés');
    setText('btnResetProfile', t('profile_reset', 'Sofőr akta törlése'));
    const btnResetProfileSettings = $('btnResetProfileSettings');
    if (btnResetProfileSettings) btnResetProfileSettings.textContent = t('profile_reset', 'Sofőr akta törlése');
    const hdrDanger = $('hdrDanger');
    if (hdrDanger) hdrDanger.textContent = t('profile_title', 'Sofőr akta');
    setText('lblOverall', t('profile_overall', 'Összesített értékelés'));
    setText('lblRuns', t('profile_runs', 'Értékelt menetek'));
    setText('lblAvgScore', state.lang === 'en' ? 'Average score' : 'Átlagpontszám');
    setText('lblLastUpdate', state.lang === 'en' ? 'Last update' : 'Utolsó frissítés');
    setText('lblRecurring', t('profile_recurring', 'Visszatérő hibák'));
    setText('lblStrengths', state.lang === 'en' ? 'Strengths' : 'Erősségek');
    setText('lblDriverNote', state.lang === 'en' ? 'Inspector note' : 'Ellenőri megjegyzés');
    setText('hdrGrades', t('profile_history', 'Korábbi értékelések'));
    setText('gradesEmpty', t('profile_no_grades', 'Még nincs értékelés.'));

    setText('hdrSettings', t('settings_title', 'Beállítások'));
    setText('lblApiKey', t('settings_api_key', 'NVIDIA API kulcs'));
    $('cfgApiKey').placeholder = t('settings_api_key_placeholder', 'Hagyd üresen a meglévő kulcs megtartásához');
    setText('lblBaseUrl', t('settings_base_url', 'NVIDIA Base URL'));
    setText('lblModel', t('settings_model', 'Modell'));
    setText('lblReasoning', t('settings_reasoning', 'Reasoning effort (üres = kikapcsolva)'));
    setText('lblLang', t('settings_language', 'Nyelv'));
    setText('lblUdpPort', state.lang === 'en' ? 'UDP port' : 'UDP port');
    setText('hdrThresholds', t('settings_thresholds', 'Küszöbértékek'));
    setText('lblEarly', t('settings_early', 'Korai indulás küszöb (mp, negatív)'));
    setText('lblHardBrake', t('settings_hard_brake', 'Erős fékezés (m/s²)'));
    setText('lblHardAccel', t('settings_hard_accel', 'Erős gyorsítás (m/s²)'));
    setText('lblHighLatG', t('settings_high_lat_g', 'Nagy oldalg-erő (g)'));
    setText('btnSaveSettings', t('settings_save', 'Mentés'));

    setText('hdrTelemetry', t('telemetry_title', 'Élő telemetria (utolsó UDP csomag)'));
    setText('footerHint', state.lang === 'en'
      ? 'For tablet / LAN use. No audio. No continuous AI calls.'
      : 'Tablet / LAN használatra. Nincs hang. Nincs folyamatos AI hívás.');
  }

  // -------------------------
  // Rendering
  // -------------------------
  function gameTimeDisplay(hourValue, timeValue) {
    if (typeof timeValue === 'string' && timeValue.trim()) {
      const s = timeValue.trim();
      // Accept HH:MM or HH:MM:SS
      const m = s.match(/^(\\d{1,2}):(\\d{2})(?::(\\d{2}))?$/);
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

  function gameTimeLabel() {
    const tel = state.snapshot?.telemetry || {};
    return gameTimeDisplay(tel.in_game_hour, tel.in_game_time);
  }

  function renderConnection() {
    const snap = state.snapshot;
    const last = snap?.connection?.last_packet_at;
    // Freshness check is local-only; do NOT display PC clock timestamps.
    const udpOk = !!(last && ((Date.now() / 1000) - last) < 10);
    const udpText = udpOk ? t('status_live', 'ÉLŐ') : t('status_offline', 'NINCS JEL');

    const udpEl = $('udpStatus');
    if (udpEl) { udpEl.textContent = udpText; udpEl.className = 'pill-value ' + (udpOk ? 'ok' : 'bad'); }
    const wsEl = $('wsStatus');
    if (wsEl) {
      wsEl.textContent = state.wsConnected ? t('status_connected', 'Kapcsolódva') : t('status_disconnected', 'Nincs kapcsolat');
      wsEl.className = 'pill-value ' + (state.wsConnected ? 'ok' : 'bad');
    }

    const connText = $('connText');
    const connDotWrap = $('valConn');
    const connLabel = (!state.wsConnected)
      ? (state.lang === 'en' ? 'OFFLINE' : 'OFFLINE')
      : (udpOk ? (state.lang === 'en' ? 'ONLINE' : 'ONLINE') : (state.lang === 'en' ? 'NO SIGNAL' : 'NINCS JEL'));
    if (connText) connText.textContent = connLabel;
    if (connDotWrap) {
      connDotWrap.className = 'obu-status ' + (!state.wsConnected ? 'offline' : (udpOk ? 'online' : 'warn'));
    }

    // No PC clock / no UDP wall-clock timestamp. Show in-game time only.
    const gt = gameTimeLabel();
    setText('lastPacketMeta', gt !== '--:--' ? (state.lang === 'en' ? `Game time ${gt}` : `Játékidő ${gt}`) : '—');
    setText('telemetryMeta', gt !== '--:--' ? (state.lang === 'en' ? `Game time ${gt}` : `Játékidő ${gt}`) : '—');
  }
  function renderTelemetryBar() {
    const tel = state.snapshot?.telemetry || {};
    const route = (tel.route || '').trim() || '—';
    const bus = (tel.bus_type || '').trim() || '—';
    const delaySec = (typeof tel.delay_sec === 'number') ? tel.delay_sec : null;
    const completion = (typeof tel.tour_completion_pct === 'number') ? tel.tour_completion_pct : null;
    const stop = (tel.current_stop || '').trim() || '—';
    const nextStops = Array.isArray(tel.next_stops) ? tel.next_stops.filter(Boolean) : [];

    setText('valRoute', route);
    setText('valBus', bus);

    const delayEl = $('valDelay');
    delayEl.textContent = delayDisplay(delaySec);
    delayEl.className = 'metric-value mono ' + (
      delaySec === null ? '' :
      delaySec > 60 ? 'delay-late' :
      delaySec < -60 ? 'delay-early' : 'delay-ok'
    );

    const gameTimeEl = $('valGameTime');
    if (gameTimeEl) gameTimeEl.textContent = gameTimeDisplay(tel.in_game_hour, tel.in_game_time);
    setText('valCompletion', completion === null ? '—' : `${Math.round(completion)}%`);
    setText('valStop', stop);
    setText('valNextStops', nextStops.length ? nextStops.join(' → ') : '—');

    // datalist for custom stop
    const dl = $('nextStopsDatalist');
    if (dl) dl.innerHTML = nextStops.map(s => `<option value="${escapeHtml(s)}"></option>`).join('');
  }

  async function dismissReminder(reminderId) {
    if (!reminderId) return;
    state.dismissedReminderIds.add(reminderId);
    if (state.snapshot && Array.isArray(state.snapshot.reminders)) {
      state.snapshot.reminders = state.snapshot.reminders.filter(r => r.id !== reminderId);
      renderReminders();
    }
    try {
      await api('/api/reminder/dismiss', {
        method: 'POST',
        body: JSON.stringify({ id: reminderId }),
      });
    } catch (e) {
      console.warn('Reminder dismiss failed:', e.message);
    }
  }

  function renderReminders() {
    const reminders = (state.snapshot?.reminders || []).filter(r => r && r.id && !state.dismissedReminderIds.has(r.id));
    const panel = $('reminderPanel');
    const cards = $('reminderCards');
    if (!panel || !cards) return;
    if (!reminders.length) {
      panel.style.display = 'none';
      cards.innerHTML = '';
      return;
    }
    panel.style.display = '';
    cards.innerHTML = reminders.map((r) => {
      const title = r.title || (r.id === 'lights_reminder' ? (state.lang === 'en' ? 'Lights' : 'Világítás') : (state.lang === 'en' ? 'Heating / AC' : 'Fűtés / klíma'));
      const msg = r.message || '';
      return `
        <button class="reminder-card" data-reminder-id="${escapeHtml(r.id)}" type="button">
          <div class="reminder-card-top">
            <span class="reminder-card-badge">FUTÁR</span>
            <span class="reminder-card-title">${escapeHtml(title)}</span>
            <span class="reminder-card-close">X</span>
          </div>
          <div class="reminder-card-msg">${escapeHtml(msg)}</div>
          <div class="reminder-card-hint">${escapeHtml(state.lang === 'en' ? 'Click to dismiss' : 'Kattints az eltüntetéshez')}</div>
        </button>`;
    }).join('');

    qsa('.reminder-card', cards).forEach((btn) => {
      btn.addEventListener('click', () => dismissReminder(btn.dataset.reminderId));
    });
  }

  function renderDelayPrompt() {
    const trip = state.snapshot?.trip || {};
    const awaiting = !!trip.awaiting_delay_reason;
    show('delayPromptBox', awaiting);
    // buttons enabled/disabled
    $('btnReasonTraffic').disabled = state.pending.delayReason || !awaiting;
    $('btnReasonSlow').disabled = state.pending.delayReason || !awaiting;
  }

  function renderDispatch() {
    const snap = state.snapshot || {};
    const trip = snap.trip || {};
    const decision = snap.pending_delay_decision || snap.last_dispatch || null;
    const warning = snap.active_warning || null;
    const awaitingCustom = !!trip.awaiting_custom_stop || !!(decision && decision.require_user_stop_choice && !trip.custom_stop);

    // custom stop box
    show('customStopBox', awaitingCustom && !!decision);
    $('btnSaveCustomStop').disabled = state.pending.customStop;
    if (awaitingCustom && trip.custom_stop && !$('customStopInput').value) {
      $('customStopInput').value = trip.custom_stop;
    }

    const hasContent = !!(decision || warning);
    $('dispatchEmpty').classList.toggle('hidden', hasContent);
    $('dispatchContent').classList.toggle('hidden', !hasContent);

    if (!hasContent) {
      setText('dispatchMeta', '—');
      show('warningActionRow', false);
      return;
    }

    // Determine what to show
    const showDecision = decision || warning || {};
    const statusTag = warning?.status_tag || showDecision?.status_tag || null;
    const directiveTitle = warning?.directive_title || showDecision?.directive_title || warning?.directive_text || showDecision?.directive_text || null;
    const directive = warning?.directive || showDecision?.directive || null;
    const decisionCode = warning?.decision || showDecision?.decision || null;

    // Primary label: AI-written directive title; secondary context: status tag
    let decisionLabel = '—';
    if (directiveTitle && statusTag) {
      decisionLabel = `${statusTag} — ${directiveTitle}`;
    } else if (directiveTitle) {
      decisionLabel = directiveTitle;
    } else if (statusTag) {
      decisionLabel = statusTag;
    } else if (directive) {
      decisionLabel = t(`directive_${directive}`, directive);
    } else if (decisionCode) {
      decisionLabel = t(`decision_${decisionCode}`, decisionCode);
    }
    setText('valDecision', decisionLabel);

    // saveable
    let saveableText = '—';
    if (typeof showDecision.saveable === 'boolean') {
      saveableText = showDecision.saveable ? t('yes', 'Igen') : t('no', 'Nem');
    } else if (warning && typeof warning.cancels_route === 'boolean') {
      saveableText = warning.cancels_route ? t('no', 'Nem') : t('yes', 'Igen');
    } else if (typeof showDecision.cancels_route === 'boolean') {
      saveableText = showDecision.cancels_route ? t('no', 'Nem') : t('yes', 'Igen');
    }
    setText('valSaveable', saveableText);

    // target stop
    const targetStop = trip.custom_stop || warning?.target_stop || showDecision?.target_stop || null;
    setText('valTargetStop', targetStop || '—');

    // action label / message
    const actionLabel = warning?.action_button_label || showDecision?.action_button_label || (state.lang === 'en' ? 'Acknowledge' : 'Végrehajtva');
    setText('valActionLabel', actionLabel);

    const msg = warning?.message || showDecision?.dispatch_message || showDecision?.message || '—';
    setText('valDispatchMessage', msg);

    // Warning action row (resolve button) shown when there is an active warning requiring resolution.
    // If a custom stop is required, wait until the driver saves it before allowing resolve/grading.
    const showResolve = !!warning && !awaitingCustom;
    const resolveRow = $('warningActionRow');
    resolveRow.style.display = showResolve ? 'flex' : 'none';
    const resolveBtn = $('btnResolveWarning');
    resolveBtn.textContent = actionLabel;
    resolveBtn.disabled = state.pending.resolve;
    // Style danger/warn based on cancels_route / status
    const isDanger = !!warning?.cancels_route || String(statusTag || '').includes('VÉSZ');
    resolveBtn.className = 'btn ' + (isDanger ? 'btn-danger' : 'btn-primary');

    // meta
    const metaParts = [];
    if (trip.trip_id) metaParts.push(`Trip ${trip.trip_id}`);
    if (statusTag) metaParts.push(statusTag);
    if (decision?.fallback_used || warning?.fallback_used) {
      const reason = decision?.fallback_reason || warning?.fallback_reason;
      metaParts.push(reason ? `FALLBACK: ${reason}` : 'FALLBACK');
    }
    setText('dispatchMeta', metaParts.join(' | ') || '—');
  }

  function renderLog() {
    const log = (state.snapshot?.event_log || []).slice().reverse();
    const container = $('eventLog');
    if (!log.length) {
      container.innerHTML = `<div class="muted" id="logEmpty">${escapeHtml(t('log_empty', 'Még nincs naplóbejegyzés.'))}</div>`;
      return;
    }
    const fallbackGameTime = gameTimeLabel();
    container.innerHTML = log.map(entry => {
      // Show ONLY in-game time in event log entries.
      const ts = entry.game_time || fallbackGameTime || '--:--';
      const type = String(entry.type || 'event');
      const payload = entry.payload || {};
      const msg = formatLogMessage(type, payload);
      const sev = logSeverity(type, payload);
      return `
        <div class="log-entry ${sev}">
          <span class="log-time">${escapeHtml(ts)}</span>
          <span class="log-type">${escapeHtml(type)}</span>
          <span class="log-msg">${escapeHtml(msg)}</span>
        </div>
      `;
    }).join('');
  }

  function logSeverity(type, payload) {
    if (type === 'delay_trigger' || type === 'incident_reported' || type === 'incident_decision') return 'sev-error';
    if (type === 'warning_resolved' || type === 'grade_completed') return 'sev-warn';
    if (type === 'metric') {
      const k = payload.kind || '';
      if (k === 'speeding' || k === 'hard_brake' || k === 'high_lateral_g' || k === 'early_departure') return 'sev-warn';
    }
    if (type === 'reminder') return 'sev-warn';
    if (type === 'dispatch') return 'sev-warn';
    return '';
  }

  function formatLogMessage(type, payload) {
    const p = payload || {};
    switch (type) {
      case 'delay_trigger':
        return `${state.lang === 'en' ? '50%+ delay trigger' : '50%+ késés trigger'}: delay=${Math.round(Number(p.delay_sec || 0))}s / sched=${Math.round(Number(p.scheduled_runtime_sec || 0))}s`;
      case 'delay_reason_selected':
        return `${state.lang === 'en' ? 'Delay reason' : 'Késés oka'}: ${p.reason || ''}`;
      case 'delay_reason_flash':
        return state.lang === 'en' ? 'Delay reason prompt re-flashed (30s unanswered)' : 'Késés oka prompt újra villant (30s nincs válasz)';
      case 'delay_decision': {
        const d = p.decision || {};
        return `${t(`decision_${d.decision || ''}`, d.decision || '')} | ${d.dispatch_message || ''}`;
      }
      case 'dispatch':
        return p.message || '';
      case 'incident_reported': {
        const inc = p.incident || {};
        return `${inc.incident_type || 'INCIDENT'} ${inc.custom_incident || ''} ${inc.note || ''}`.trim();
      }
      case 'incident_decision': {
        const d = p.decision || {};
        return `${t(`directive_${d.directive || ''}`, d.directive || '')} | ${d.dispatch_message || ''}`;
      }
      case 'warning_resolved':
        return state.lang === 'en' ? 'Warning resolved by driver action' : 'Utasítás lezárva sofőr művelettel';
      case 'custom_stop_selected':
        return `${state.lang === 'en' ? 'Custom stop selected' : 'Kézi megálló választva'}: ${p.target_stop || ''}`;
      case 'grade_completed':
        return `${state.lang === 'en' ? 'Grade completed' : 'Értékelés elkészült'} (${p.reason || ''}) score=${p.score ?? '—'}`;
      case 'metric':
        return p.message || p.kind || 'metric';
      case 'reminder':
        return p.message || p.id || 'reminder';
      case 'trip_reset':
        return `${state.lang === 'en' ? 'Trip reset' : 'Menet reset'} (${p.reason || ''}) ${p.route ? 'route=' + p.route : ''}`.trim();
      case 'trip_rollover':
        return `${state.lang === 'en' ? 'Route changed' : 'Viszonylat váltás'}: ${p.from_route || ''} → ${p.to_route || ''}`;
      case 'config_updated':
        return `${state.lang === 'en' ? 'Config updated' : 'Beállítás mentve'}`;
      case 'profile_reset':
        return state.lang === 'en' ? 'Driver profile reset' : 'Sofőr akta törölve';
      case 'udp_started':
        return `${state.lang === 'en' ? 'UDP listener started' : 'UDP figyelő elindult'} :${p.port || ''}`;
      case 'server_started':
        return `${state.lang === 'en' ? 'Server started' : 'Szerver elindult'}`;
      default:
        return p.message || JSON.stringify(p).slice(0, 180);
    }
  }

  function renderTelemetryJson() {
    const tel = state.snapshot?.telemetry;
    const el = $('telemetryJson');
    if (!tel || Object.keys(tel).length === 0) {
      el.textContent = t('telemetry_empty', 'Még nem érkezett telemetria.');
      return;
    }
    el.textContent = JSON.stringify(tel, null, 2);
  }

  function renderProfile() {
    const p = state.profile || {};
    setText('profileOverall', p.overall_rating || '—');
    setText('profileRuns', String(p.total_runs ?? 0));
    setText('profileAvg', p.average_score === null || p.average_score === undefined ? '—' : String(p.average_score));
    setText('profileUpdated', p.updated_at ? (state.lang === 'en' ? 'Saved' : 'Mentve') : '—');
    setText('profileNote', p.notes || '—');

    renderList('profileRecurring', p.recurring_issues || [], state.lang === 'en' ? 'No recurring issues.' : 'Nincs visszatérő hiba.');
    renderList('profileStrengths', p.strengths || [], state.lang === 'en' ? 'No strengths recorded.' : 'Nincs rögzített erősség.');

    renderGrades();
  }

  function renderList(containerId, items, emptyText) {
    const el = $(containerId);
    const arr = Array.isArray(items) ? items.filter(x => String(x).trim()) : [];
    if (!arr.length) {
      el.innerHTML = `<li class="empty">${escapeHtml(emptyText)}</li>`;
      return;
    }
    el.innerHTML = arr.map(item => `<li>${escapeHtml(String(item))}</li>`).join('');
  }

  function renderGrades() {
    const container = $('gradesList');
    const grades = state.grades || [];
    if (!grades.length) {
      container.innerHTML = `<div class="muted" id="gradesEmpty">${escapeHtml(t('profile_no_grades', 'Még nincs értékelés.'))}</div>`;
      return;
    }
    container.innerHTML = grades.map(g => {
      const details = g.details || {};
      const score = details.score ?? g.score ?? '—';
      const rating = details.rating || g.rating || '';
      const summary = details.summary || g.summary || '';
      const critique = Array.isArray(details.critique) ? details.critique : [];
      const actions = Array.isArray(details.action_items) ? details.action_items : [];
      return `
        <div class="grade-card">
          <div class="grade-head">
            <div class="grade-score">${escapeHtml(String(score))}/100</div>
            <div class="grade-rating">${escapeHtml(String(rating))}</div>
          </div>
          <div class="grade-meta">${g.trip_id ? `trip ${escapeHtml(String(g.trip_id))}` : (state.lang === 'en' ? 'Run' : 'Menet')}</div>
          <div class="grade-summary">${escapeHtml(String(summary))}</div>
          ${critique.length ? `
            <div class="grade-detail-title">${escapeHtml(state.lang === 'en' ? 'Critique' : 'Kritika')}</div>
            <ul class="grade-detail-list">${critique.map(x => `<li>${escapeHtml(String(x))}</li>`).join('')}</ul>
          ` : ''}
          ${actions.length ? `
            <div class="grade-detail-title">${escapeHtml(state.lang === 'en' ? 'Action items' : 'Teendők')}</div>
            <ul class="grade-detail-list">${actions.map(x => `<li>${escapeHtml(String(x))}</li>`).join('')}</ul>
          ` : ''}
        </div>
      `;
    }).join('');
  }

  function renderAll() {
    renderConnection();
    renderTelemetryBar();
    renderReminders();
    renderDelayPrompt();
    renderDispatch();
    renderLog();
    renderTelemetryJson();
  }

  // -------------------------
  // WebSocket
  // -------------------------
  function connectWs() {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${proto}//${window.location.host}/ws`;
    try {
      state.ws = new WebSocket(url);
    } catch (e) {
      scheduleReconnect();
      return;
    }

    state.ws.onopen = () => {
      state.wsConnected = true;
      renderConnection();
    };

    state.ws.onclose = () => {
      state.wsConnected = false;
      renderConnection();
      scheduleReconnect();
    };

    state.ws.onerror = () => {
      state.wsConnected = false;
      renderConnection();
    };

    state.ws.onmessage = (evt) => {
      let msg = null;
      try { msg = JSON.parse(evt.data); } catch { return; }
      handleWsMessage(msg);
    };
  }

  function scheduleReconnect() {
    if (state.reconnectTimer) return;
    state.reconnectTimer = setTimeout(() => {
      state.reconnectTimer = null;
      connectWs();
    }, 2000);
  }

  function handleWsMessage(msg) {
    if (!msg || typeof msg !== 'object') return;

    // Snapshot messages come as the full snapshot object (type=snapshot)
    if (msg.type === 'snapshot' && msg.telemetry !== undefined) {
      state.snapshot = msg;
      renderAll();
      return;
    }

    // Wrapped messages from broadcast_event
    if (msg.type === 'snapshot' && msg.payload && msg.payload.telemetry !== undefined) {
      state.snapshot = msg.payload;
      renderAll();
      return;
    }

    if (msg.type === 'delay_reason_flash') {
      triggerDelayFlash();
      // also refresh UI state (snapshot will follow, but keep prompt visible)
      renderDelayPrompt();
      return;
    }

    if (msg.type === 'grade_result') {
      const payload = msg.payload || msg;
      // Refresh profile/grades after grade
      loadProfile().catch(() => {});
      addLocalNotice(payload.auto
        ? (state.lang === 'en' ? 'Automatic grade completed (cancelled/aborted route).' : 'Automatikus értékelés elkészült (törölt/megszakított járat).')
        : (state.lang === 'en' ? 'Grade completed.' : 'Értékelés elkészült.')
      );
      return;
    }

    if (msg.type === 'profile_reset') {
      loadProfile().catch(() => {});
      return;
    }

    // Generic event wrapper: may contain snapshot updates later; ignore unknowns safely
    if (msg.type === 'pong') return;
  }

  function triggerDelayFlash() {
    const box = $('delayPromptBox');
    // Make sure visible if we are awaiting reason
    if (state.snapshot?.trip?.awaiting_delay_reason) {
      box.classList.remove('hidden');
    }
    box.classList.remove('flash-alert');
    // force reflow so animation can restart
    void box.offsetWidth;
    box.classList.add('flash-alert');
    state.lastFlashAt = Date.now();
  }

  function addLocalNotice(message) {
    if (!state.snapshot) return;
    state.snapshot.event_log = state.snapshot.event_log || [];
    state.snapshot.event_log.push({ ts: (state.snapshot.ts || 0), game_time: gameTimeLabel(), type: 'notice', payload: { message } });
    if (state.snapshot.event_log.length > 200) state.snapshot.event_log = state.snapshot.event_log.slice(-200);
    renderLog();
  }

  // -------------------------
  // Actions
  // -------------------------
  async function loadConfig() {
    const res = await api('/api/config');
    state.config = res.config;
    state.lang = res.config?.app_lang || 'hu';
    applyI18n();
    populateSettingsForm();
  }

  async function loadState() {
    const res = await api('/api/state');
    state.snapshot = res.state;
    if (res.state?.config?.app_lang) {
      state.lang = res.state.config.app_lang;
      applyI18n();
    }
    renderAll();
  }

  async function loadProfile() {
    const res = await api('/api/profile');
    state.profile = res.profile || null;
    state.grades = res.grades || [];
    state.incidents = res.incidents || [];
    renderProfile();
  }

  function populateSettingsForm() {
    const c = state.config || {};
    $('cfgBaseUrl').value = c.nvidia_base_url || '';
    $('cfgModel').value = c.nvidia_model || '';
    $('cfgReasoning').value = c.reasoning_effort || '';
    $('cfgLang').value = c.app_lang || 'hu';
    $('cfgUdpPort').value = c.udp_port || 9876;

    const th = c.thresholds || {};
    $('cfgEarly').value = th.early_threshold_sec ?? -90;
    $('cfgHardBrake').value = th.hard_brake_mps2 ?? -2.8;
    $('cfgHardAccel').value = th.hard_accel_mps2 ?? 2.5;
    $('cfgHighLatG').value = th.high_lateral_g ?? 0.35;

    const keyStatus = $('apiKeyStatus');
    if (c.nvidia_api_key_set) {
      keyStatus.textContent = `${t('settings_api_key_set', 'Kulcs beállítva')}${c.nvidia_api_key_masked ? ` (${c.nvidia_api_key_masked})` : ''}`;
      keyStatus.style.color = '#9ad07f';
    } else {
      keyStatus.textContent = t('settings_api_key_not_set', 'Nincs kulcs beállítva');
      keyStatus.style.color = '#ffcf6a';
    }
    // Never prefill the actual key
    $('cfgApiKey').value = '';
  }

  async function saveSettings(ev) {
    ev.preventDefault();
    if (state.pending.settings) return;
    state.pending.settings = true;
    $('btnSaveSettings').disabled = true;
    toastStatus(state.lang === 'en' ? 'Saving...' : 'Mentés...');
    try {
      const payload = {
        nvidia_base_url: $('cfgBaseUrl').value.trim(),
        nvidia_model: $('cfgModel').value.trim(),
        reasoning_effort: $('cfgReasoning').value.trim(),
        app_lang: $('cfgLang').value,
        udp_port: parseInt($('cfgUdpPort').value, 10) || 9876,
        thresholds: {
          early_threshold_sec: Number($('cfgEarly').value),
          hard_brake_mps2: Number($('cfgHardBrake').value),
          hard_accel_mps2: Number($('cfgHardAccel').value),
          high_lateral_g: Number($('cfgHighLatG').value),
        },
      };
      const keyVal = $('cfgApiKey').value.trim();
      if (keyVal) payload.nvidia_api_key = keyVal; // only send if user entered one

      const res = await api('/api/config', { method: 'POST', body: JSON.stringify(payload) });
      state.config = res.config;
      state.lang = res.config?.app_lang || state.lang;
      applyI18n();
      populateSettingsForm();
      toastStatus(t('settings_saved', 'Beállítások mentve.'));
      // Refresh state to reflect lang etc.
      await loadState().catch(() => {});
    } catch (e) {
      toastStatus(`${t('msg_error', 'Hiba történt.')}: ${e.message}`, true);
    } finally {
      state.pending.settings = false;
      $('btnSaveSettings').disabled = false;
    }
  }

  async function submitDelayReason(reason) {
    if (state.pending.delayReason) return;
    state.pending.delayReason = true;
    renderDelayPrompt();
    try {
      await api('/api/delay/reason', {
        method: 'POST',
        body: JSON.stringify({ reason }),
      });
      addLocalNotice(t('msg_reason_sent', 'Késési ok rögzítve.'));
      // snapshot will arrive via WS; also fetch as fallback
      await loadState().catch(() => {});
    } catch (e) {
      addLocalNotice(`${t('msg_error', 'Hiba történt.')}: ${e.message}`);
      alert(`${t('msg_error', 'Hiba történt.')}\n${e.message}`);
    } finally {
      state.pending.delayReason = false;
      renderDelayPrompt();
    }
  }

  async function submitCustomStop() {
    if (state.pending.customStop) return;
    const val = $('customStopInput').value.trim();
    if (!val) {
      $('customStopInput').focus();
      return;
    }
    state.pending.customStop = true;
    $('btnSaveCustomStop').disabled = true;
    try {
      await api('/api/delay/custom-stop', {
        method: 'POST',
        body: JSON.stringify({ target_stop: val }),
      });
      addLocalNotice(`${t('msg_stop_saved', 'Megálló rögzítve.')}: ${val}`);
      $('customStopInput').value = '';
      await loadState().catch(() => {});
    } catch (e) {
      alert(`${t('msg_error', 'Hiba történt.')}\n${e.message}`);
    } finally {
      state.pending.customStop = false;
      $('btnSaveCustomStop').disabled = false;
    }
  }

  async function submitIncident(incidentType, customIncident = '') {
    if (state.pending.incident) return;
    state.pending.incident = true;
    setIncidentButtonsDisabled(true);
    try {
      const note = $('incidentNote').value.trim();
      const payload = {
        incident_type: incidentType,
        custom_incident: customIncident || '',
        note: note || '',
      };
      await api('/api/incident', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      addLocalNotice(t('msg_incident_sent', 'Incidens elküldve.'));
      // clear custom text when sent
      if (incidentType === 'CUSTOM') $('customIncidentText').value = '';
      $('incidentNote').value = '';
      await loadState().catch(() => {});
      await loadProfile().catch(() => {});
    } catch (e) {
      alert(`${t('msg_error', 'Hiba történt.')}\n${e.message}`);
    } finally {
      state.pending.incident = false;
      setIncidentButtonsDisabled(false);
    }
  }

  function setIncidentButtonsDisabled(disabled) {
    qsa('.incident-btn').forEach(btn => { btn.disabled = disabled; });
    $('btnSendCustomIncident').disabled = disabled;
  }

  async function resolveWarning() {
    if (state.pending.resolve) return;
    state.pending.resolve = true;
    $('btnResolveWarning').disabled = true;
    try {
      const res = await api('/api/warning/resolve', {
        method: 'POST',
        body: JSON.stringify({ action: 'resolve' }),
      });
      addLocalNotice(t('msg_resolved', 'Utasítás lezárva.'));
      if (res.grade && res.grade.grade) {
        addLocalNotice(`${t('msg_grade_done', 'Értékelés elkészült.')} (${res.grade.grade.score}/100)`);
      }
      await loadState().catch(() => {});
      await loadProfile().catch(() => {});
    } catch (e) {
      alert(`${t('msg_error', 'Hiba történt.')}\n${e.message}`);
    } finally {
      state.pending.resolve = false;
      renderDispatch();
    }
  }

  async function endShiftGrade() {
    if (state.pending.grade) return;
    const confirmMsg = state.lang === 'en'
      ? 'End shift and run strict grading now?'
      : 'Lezárod a műszakot és lefuttatod a szigorú értékelést?';
    if (!window.confirm(confirmMsg)) return;
    state.pending.grade = true;
    $('btnEndShift').disabled = true;
    try {
      const res = await api('/api/shift/grade', {
        method: 'POST',
        body: JSON.stringify({ reason: 'manual_shift_end' }),
      });
      const score = res.grade?.score ?? '—';
      addLocalNotice(`${t('msg_grade_done', 'Értékelés elkészült.')} (${score}/100)`);
      await loadState().catch(() => {});
      await loadProfile().catch(() => {});
      // switch to profile tab to show result
      switchTab('profile');
    } catch (e) {
      alert(`${t('msg_error', 'Hiba történt.')}\n${e.message}`);
    } finally {
      state.pending.grade = false;
      $('btnEndShift').disabled = false;
    }
  }

  async function resetProfile() {
    if (state.pending.profileReset) return;
    const msg = t('profile_reset_confirm', 'Biztosan törlöd a sofőr aktát? Ez nem vonható vissza.');
    if (!window.confirm(msg)) return;
    state.pending.profileReset = true;
    $('btnResetProfile').disabled = true;
    try {
      await api('/api/profile/reset', {
        method: 'POST',
        body: JSON.stringify({ confirm: true }),
      });
      addLocalNotice(t('msg_profile_reset', 'Sofőr akta törölve.'));
      await loadProfile().catch(() => {});
    } catch (e) {
      alert(`${t('msg_error', 'Hiba történt.')}\n${e.message}`);
    } finally {
      state.pending.profileReset = false;
      $('btnResetProfile').disabled = false;
    }
  }

  // -------------------------
  // Tabs / bindings
  // -------------------------
  function switchTab(tabName) {
    qsa('.tab-btn').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.tab === tabName);
    });
    qsa('.tab-panel').forEach(panel => {
      panel.classList.toggle('active', panel.id === `tab-${tabName}`);
    });
    // refresh data on some tabs
    if (tabName === 'profile') loadProfile().catch(() => {});
    if (tabName === 'settings') { /* keep form */ }
  }


  // -------------------------
  // Bring-to-front (OBU panels/popups)
  // -------------------------
  function bringToFront(el) {
    if (!el) return;
    state.topZIndex += 1;
    el.style.zIndex = String(state.topZIndex);
    el.classList.add('is-front');
    // remove marker from others (visual only)
    qsa('.focus-panel.is-front').forEach((node) => { if (node !== el) node.classList.remove('is-front'); });
  }

  function initFocusPanels() {
    qsa('.focus-panel').forEach((el) => {
      el.addEventListener('mousedown', () => bringToFront(el));
      el.addEventListener('touchstart', () => bringToFront(el), { passive: true });
      el.addEventListener('focusin', () => bringToFront(el));
      el.addEventListener('click', () => bringToFront(el));
    });
  }
  function bindEvents() {
    // Tabs
    qsa('.tab-btn').forEach(btn => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    // Delay reason
    $('btnReasonTraffic').addEventListener('click', () => submitDelayReason('TRAFFIC'));
    $('btnReasonSlow').addEventListener('click', () => submitDelayReason('SLOW_DRIVING'));

    // Custom stop
    $('btnSaveCustomStop').addEventListener('click', submitCustomStop);
    $('customStopInput').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        submitCustomStop();
      }
    });

    // Incident presets
    qsa('.incident-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const type = btn.dataset.incident;
        if (type) submitIncident(type, '');
      });
    });
    $('btnSendCustomIncident').addEventListener('click', () => {
      const custom = $('customIncidentText').value.trim();
      const note = $('incidentNote').value.trim();
      if (!custom && !note) {
        $('customIncidentText').focus();
        return;
      }
      submitIncident('CUSTOM', custom);
    });

    // Resolve warning / end shift
    $('btnResolveWarning').addEventListener('click', resolveWarning);
    $('btnEndShift').addEventListener('click', endShiftGrade);

    // Profile
    $('btnRefreshProfile').addEventListener('click', () => loadProfile().catch(() => {}));
    $('btnResetProfile').addEventListener('click', resetProfile);
    const resetFromSettings = $('btnResetProfileSettings');
    if (resetFromSettings) resetFromSettings.addEventListener('click', resetProfile);

    // Settings
    $('settingsForm').addEventListener('submit', saveSettings);

    // Log refresh (just re-render from current snapshot)
    $('btnClearLogView').addEventListener('click', () => {
      loadState().catch(() => {});
    });

    // Remove flash class after animation ends so it can retrigger
    $('delayPromptBox').addEventListener('animationend', () => {
      $('delayPromptBox').classList.remove('flash-alert');
    });
  }

  // -------------------------
  // Init
  // -------------------------
  async function init() {
    bindEvents();
    initFocusPanels();
    await loadLocales();
    await loadConfig().catch(() => {
      // fallback defaults
      state.lang = 'hu';
      applyI18n();
    });
    await Promise.all([
      loadState().catch(() => {}),
      loadProfile().catch(() => {}),
    ]);
    connectWs();

    // Periodic fallback refresh (in case WS drops silently)
    setInterval(() => {
      if (!state.wsConnected) {
        loadState().catch(() => {});
      }
    }, 10000);

    // Also refresh state occasionally to keep clock-age/metrics fresh
    setInterval(() => {
      renderConnection();
    }, 2000);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
