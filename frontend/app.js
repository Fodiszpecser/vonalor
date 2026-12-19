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
    shifts: [],
    ws: null,
    wsConnected: false,
    reconnectTimer: null,
    wsRetryCount: 0,
    wsMaxRetries: 10,
    wsBaseRetryDelay: 1000,
    wsMaxRetryDelay: 30000,
    wsLastPong: 0,
    wsPingInterval: null,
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
      acknowledge: false,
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
      const detail = data?.detail || data?.message || data?.error || `HTTP ${res.status}`;
      const err = new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
      err.status = res.status;
      err.detail = detail;
      err.data = data;
      throw err;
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
    setText('tabBtnLogbook', t('tab_logbook', 'Naplókönyv'));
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
    setText('lblComfortScore', t('label_comfort_score', 'Utaskényelem (jelenlegi)'));
    setText('lblMaxOverspeed', t('label_max_overspeed', 'Max túllépés'));
    setText('lblOverspeedDur', t('label_overspeed_dur', 'Túllépés időtartam'));
    setText('lblConnStatus', t('label_conn_status', 'Kapcsolat'));
    setText('lblDroppedGaps', t('label_dropped_gaps', 'Csomagvesztés'));
    setText('hdrGrades', t('profile_history', 'Korábbi értékelések'));
    setText('gradesEmpty', t('profile_no_grades', 'Még nincs értékelés.'));

    setText('hdrLogbook', t('logbook_title', 'Naplókönyv'));
    setText('btnNewLogEntry', t('logbook_new_entry', 'Új bejegyzés'));
    setText('btnRefreshLogbook', t('logbook_refresh', 'Frissítés'));
    setText('logbookEmpty', t('logbook_empty', 'Még nincs bejegyzés. Kattints az "Új bejegyzés" gombra.'));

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

    // Logbook modal
    setText('logbookModalTitle', t('logbook_new_title', 'Új naplóbejegyzés'));
    setText('logbookRoute', t('logbook_route', 'Jármű/Vonat'));
    setText('logbookBusType', t('logbook_bus_type', 'Busz típusa'));
    setText('logbookStartTime', t('logbook_start_time', 'Indulás'));
    setText('logbookEndTime', t('logbook_end_time', 'Érkezés'));
    setText('logbookDuration', t('logbook_duration', 'Időtartam (perc)'));
    setText('logbookDistance', t('logbook_distance', 'Távolság (km)'));
    setText('logbookDelay', t('logbook_delay', 'Késés (mp)'));
    setText('logbookIncidents', t('logbook_incidents', 'Incidensek száma'));
    setText('logbookGrade', t('logbook_grade', 'Értékelés pontszám'));
    setText('logbookNotes', t('logbook_notes', 'Megjegyzések'));
    setText('btnCancelLogEntry', t('logbook_cancel', 'Mégse'));
    setText('btnSaveLogEntry', t('logbook_save', 'Mentés'));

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
    
    // Determine connection state - prefer server-provided status, fallback to client calculation
    let connLabel = '';
    let connClass = 'obu-status ';
    const serverStatus = snap?.connection?.status;
    
    if (!state.wsConnected) {
      connLabel = t('status_offline', 'OFFLINE');
      connClass += 'offline';
    } else if (serverStatus) {
      // Use server-provided connection status
      if (serverStatus === 'ONLINE') {
        connLabel = t('status_online', 'ONLINE');
        connClass += 'online';
      } else if (serverStatus === 'LAG') {
        connLabel = t('status_lag', 'LAG');
        connClass += 'warn';
      } else {
        connLabel = t('status_offline', 'OFFLINE');
        connClass += 'offline';
      }
    } else if (!udpOk) {
      connLabel = state.lang === 'en' ? 'NO SIGNAL' : 'NINCS JEL';
      connClass += 'offline';
    } else if (!state.snapshot?.trip?.sim_paused && (Date.now() / 1000 - (state.snapshot?.connection?.last_packet_at || 0)) >= 3) {
      connLabel = t('status_lag', 'LAG');
      connClass += 'warn';
    } else {
      connLabel = t('status_online', 'ONLINE');
      connClass += 'online';
    }
    if (connText) connText.textContent = connLabel;
    if (connDotWrap) {
      connDotWrap.className = connClass;
    }

    // Sim paused indicator
    const simPaused = state.snapshot?.trip?.sim_paused;
    if (simPaused) {
      connLabel += ' | ' + t('sim_paused_label', state.lang === 'en' ? 'SIM PAUSED' : 'SZIM PAUSE');
      connClass += ' paused';
    }

    // Terminus ready indicator
    const terminusReady = state.snapshot?.trip?.terminus_ready;
    if (terminusReady) {
      connLabel += ' | ' + t('terminus_ready_label', state.lang === 'en' ? 'TERMINUS READY' : 'VÉGSŐ KÉSZ');
      connClass += ' terminus-ready';
    }

    if (connText) connText.textContent = connLabel;
    if (connDotWrap) {
      connDotWrap.className = connClass;
    }

    // Dropped/stale gaps indicator
    const droppedGaps = snap?.connection?.dropped_or_stale_gaps;
    if (droppedGaps && droppedGaps > 0) {
      connLabel += ' | ⚠ ' + droppedGaps + ' gap' + (droppedGaps > 1 ? 's' : '');
      if (!connClass.includes('gap-warn')) connClass += ' gap-warn';
    }

    if (connText) connText.textContent = connLabel;
    if (connDotWrap) {
      connDotWrap.className = connClass;
    }

    // No PC clock / no UDP wall-clock timestamp. Show in-game time only.
    const gt = gameTimeLabel();
    setText('lastPacketMeta', gt !== '--:--' ? (state.lang === 'en' ? `Game time ${gt}` : `Játékidő ${gt}`) : '—');
    setText('telemetryMeta', gt !== '--:--' ? (state.lang === 'en' ? `Game time ${gt}` : `Játékidő ${gt}`) : '—');
  }

  function renderTelemetryBar() {
    const tel = state.snapshot?.telemetry || {};
    const meta = state.snapshot?.telemetry_meta || {};
    const route = (tel.route || '').trim() || '—';
    const bus = (tel.bus_type || '').trim() || '—';
    const delaySec = parseDelaySec(tel.delay_sec);
    const completion = (typeof tel.tour_completion_pct === 'number') ? tel.tour_completion_pct : null;
    const stop = (tel.current_stop || '').trim() || '—';
    const nextStops = Array.isArray(tel.next_stops) ? tel.next_stops.filter(Boolean) : [];

    setText('valRoute', route);
    setText('valBus', bus);

    const delayEl = $('valDelay');
    delayEl.textContent = delayDisplay(delaySec);
    // Header cells use .obu-value; keep that class so the value is never replaced by a
    // different box/ellipsis rendering path. Missing value is plain text, never a glyph/tofu.
    const delayMissing = (delaySec === null);
    // Add tiered delay severity classes (exact KÉSÉS color coding)
    let delayClass = 'obu-value mono ';
    if (delayMissing) {
      delayClass += 'delay-missing';
    } else {
      const meta = state.snapshot?.telemetry_meta || {};
      const severity = meta.delay_severity || 'normal';
      if (severity === 'early_critical') {
        delayClass += 'delay-early-critical';
      } else if (severity === 'normal') {
        delayClass += 'delay-normal';
      } else if (severity === 'late_info') {
        delayClass += 'delay-late-info';
      } else if (severity === 'late_critical') {
        delayClass += 'delay-late-critical';
      } else {
        delayClass += 'delay-ok';
      }
    }
    delayEl.className = delayClass;
    delayEl.textContent = delayDisplay(delaySec);

    const gameTimeEl = $('valGameTime');
    if (gameTimeEl) gameTimeEl.textContent = gameTimeDisplay(tel.in_game_hour, tel.in_game_time);
    setText('valCompletion', completion === null ? '—' : `${Math.round(completion)}%`);
    setText('valStop', stop);
    setText('valNextStops', nextStops.length ? nextStops.join(' → ') : '—');

    // Turnaround impact indicator
    const turnaroundEl = $('valTurnaround');
    const trip = state.snapshot?.trip || {};
    const layoverSec = trip.layover_sec ?? 600;
    const netReturnDelaySec = trip.net_return_delay_sec;
    if (turnaroundEl) {
      if (netReturnDelaySec !== undefined && netReturnDelaySec !== null) {
        if (netReturnDelaySec <= 0) {
          turnaroundEl.textContent = t('turnaround_within', 'Belefér a tartózkodásba');
          turnaroundEl.className = 'obu-value mono turnaround-ok';
        } else {
          const sign = netReturnDelaySec >= 0 ? '+' : '';
          turnaroundEl.textContent = `${sign}${delayDisplay(netReturnDelaySec)} ${t('turnaround_delay', 'visszaindulási késés')}`;
          turnaroundEl.className = 'obu-value mono turnaround-delay';
        }
      } else {
        turnaroundEl.textContent = '—';
        turnaroundEl.className = 'obu-value mono';
      }
    }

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
    if (awaitingCustom && trip.custom_stop && !$('customStopInput').value) {
      $('customStopInput').value = trip.custom_stop;
    }
    syncCustomStopButton();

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

    // Compliance pill
    const complianceStatus = warning?.compliance_status || null;
    const complianceEl = $('valCompliance');
    if (complianceEl) {
      if (complianceStatus) {
        let text = '';
        let cls = 'compliance-pill ';
        if (complianceStatus === 'COMPLIED' || complianceStatus === 'AT_TARGET') {
          text = state.lang === 'en' ? 'COMPLIED' : 'TELJESÍTVE';
          cls += 'compliance-ok';
        } else if (complianceStatus === 'MISSED') {
          text = state.lang === 'en' ? 'MISSED' : 'NEM TELJESÍTVE';
          cls += 'compliance-miss';
        } else if (complianceStatus === 'AT_TARGET') {
          text = state.lang === 'en' ? 'AT TARGET' : 'CÉLÁLLÓMÁS';
          cls += 'compliance-warn';
        } else if (complianceStatus === 'WAITING') {
          text = state.lang === 'en' ? 'WAITING...' : 'VÁRAKOZÁS...';
          cls += 'compliance-wait';
        }
        if (text) {
          complianceEl.textContent = text;
          complianceEl.className = cls;
          complianceEl.style.display = 'inline-block';
        } else {
          complianceEl.style.display = 'none';
        }
      }
    }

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

  function renderAll() {
    renderConnection();
    renderTelemetryBar();
    renderReminders();
    renderDelayPrompt();
    renderDispatch();
    renderEventLog();
  }

  async function loadShifts() {
    try {
      const res = await api('/api/shifts?limit=20');
      state.shifts = res.shifts || [];
      renderShifts();
    } catch (e) {
      console.error('Failed to load shifts:', e);
    }
  }

  function renderShifts() {
    const list = $('shiftsList');
    if (!list) return;
    if (!state.shifts || !state.shifts.length) {
      list.innerHTML = `<div class="muted" style="padding: 16px; text-align: center;">${t('shifts_empty', 'Még nincs befejezett műszak.')}</div>`;
      return;
    }
    list.innerHTML = state.shifts.map(s => {
      const ts = s.ended_at ? new Date(s.ended_at * 1000).toLocaleString('hu-HU') : '—';
      const route = escapeHtml(s.route || '—');
      const bus = escapeHtml(s.bus_type || '—');
      const score = s.final_score != null ? `${s.final_score}/100` : '—';
      const delay = s.max_delay_sec != null ? formatDelay(s.max_delay_sec) : '—';
      const hardBrakes = s.hard_brake_count ?? 0;
      const complianceMisses = s.dispatch_compliance_miss_count ?? 0;
      const incidents = s.incident_count ?? 0;
      return `
        <div class="logbook-entry" data-id="${s.trip_id}">
          <div class="logbook-entry-header">
            <div>
              <div class="logbook-entry-route">${route}</div>
              <div class="logbook-entry-bus">${bus} • ${ts}</div>
            </div>
            <div class="logbook-entry-grade">${score}</div>
          </div>
          <div class="logbook-entry-meta">
            <span>🕐 ${start} → ${end}</span>
            <span>⏱ ${dur}</span>
            <span>📏 ${dist}</span>
            <span>⏰ ${delay}</span>
            <span>⚠️ ${incidents}</span>
          </div>
          <div class="logbook-entry-footer">
            <span>${score}</span>
          </div>
        </div>
      `;
    }).join('');
  }

  function renderEventLog() {
    const list = $('eventsList');
    const empty = $('eventsEmpty');
    if (!list) return;
    const events = state.snapshot?.event_log || [];
    if (!events.length) {
      list.innerHTML = '';
      if (empty) empty.style.display = 'block';
      return;
    }
    if (empty) empty.style.display = 'none';
    list.innerHTML = events.slice().reverse().map((ev, idx) => {
      const ts = ev.ts ? new Date(ev.ts * 1000).toLocaleString('hu-HU') : '—';
      const type = ev.type || 'event';
      const payload = ev.payload ? JSON.stringify(ev.payload, null, 2) : '{}';
      return `
        <div class="event-entry">
          <div class="event-entry-header">
            <span class="event-entry-type">${escapeHtml(type.toUpperCase())}</span>
            <span class="event-entry-time">${ts}</span>
          </div>
          <div class="event-entry-payload">${escapeHtml(JSON.stringify(ev.payload, null, 2))}</div>
        </div>`;
    }).join('');
  }

  function showTerminusPrompt() {
    if (!state.snapshot?.trip?.terminus_ready) return;
    if (state.snapshot?.trip?.terminus_ready_dismissed) return;

    // Set terminus_ready_dismissed to prevent showing again
    if (state.snapshot?.trip) {
      state.snapshot.trip.terminus_ready_dismissed = true;
    }

    const modal = $('terminusModal');
    if (!modal) {
      // Create modal dynamically
      const modalHtml = `
        <div class="modal hidden" id="terminusModal" tabindex="-1" role="dialog" aria-labelledby="terminusModalTitle" aria-modal="true">
          <div class="modal-backdrop"></div>
          <div class="modal-content terminus-modal-content">
            <div class="modal-header">
              <h3 id="terminusModalTitle">${t('terminus_ready_title', 'Járat befejezve')}</h3>
              <button class="modal-close" id="terminusModalClose" aria-label="${t('close', 'Bezárás')}">×</button>
            </div>
            <div class="modal-body terminus-modal-body">
              <div class="terminus-icon">✓</div>
              <h4 id="terminusModalMessage">${t('terminus_ready_message', 'A járat befejeződött. Szeretnéd most értékelni, vagy később?')}</h4>
              <p class="muted small-note">${t('terminus_ready_note', 'A késés és megfelelési adatok rögzítve lettek.')}</p>
              <div class="button-row">
                <button class="btn btn-primary" id="btnGradeNow">${t('grade_now', 'Értékelés most')}</button>
                <button class="btn btn-secondary" id="btnDismissTerminus">${t('dismiss', 'Mégse')}</button>
              </div>
            </div>
          </div>
        </div>
      `;
      const modalContainer = document.createElement('div');
      modalContainer.innerHTML = modalHtml;
      document.body.appendChild(modalContainer.firstElementChild);
    }

    const title = $('terminusModalTitle');
    if (title) title.textContent = state.lang === 'en' ? 'Trip Completed' : 'Járat befejezve';
    modal.classList.remove('hidden');
    modal.setAttribute('aria-hidden', 'false');

    // Bind events
    const gradeBtn = $('btnGradeNow');
    const dismissBtn = $('btnDismissTerminus');
    const closeBtn = $('terminusModalClose');

    const handleGrade = () => {
      modal.classList.add('hidden');
      modal.setAttribute('aria-hidden', 'true');
      endShiftGrade();
    };
    const handleDismiss = () => {
      modal.classList.add('hidden');
      modal.setAttribute('aria-hidden', 'true');
    };

    gradeBtn.onclick = handleGrade;
    dismissBtn.onclick = handleDismiss;
    closeBtn.onclick = handleDismiss;
    modal.querySelector('.modal-backdrop').onclick = handleDismiss;
  }

  function dismissTerminus() {
    if (state.snapshot?.trip) {
      state.snapshot.trip.terminus_ready_dismissed = true;
    }
    state.snapshot.trip.terminus_ready = false;
    renderAll();
  }

  // -------------------------
  // WebSocket
  // -------------------------
  function connectWs() {
    // Close existing connection if any
    if (state.ws) {
      state.ws.onopen = null;
      state.ws.onclose = null;
      state.ws.onerror = null;
      state.ws.onmessage = null;
      try { state.ws.close(); } catch {}
    }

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
      state.wsRetryCount = 0;
      state.wsLastPong = Date.now();
      startHeartbeat();
      renderConnection();
      hideConnBanner();
    };

    state.ws.onclose = () => {
      state.wsConnected = false;
      renderConnection();
      stopHeartbeat();
      scheduleReconnect();
    };

    state.ws.onerror = () => {
      state.wsConnected = false;
      renderConnection();
    };

    state.ws.onmessage = (evt) => {
      state.wsLastPong = Date.now();
      let msg = null;
      try { msg = JSON.parse(evt.data); } catch { return; }
      handleWsMessage(msg);
    };
  }

  function startHeartbeat() {
    stopHeartbeat();
    state.wsPingInterval = setInterval(() => {
      if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        state.ws.send(JSON.stringify({ type: 'ping' }));
        // Stale detection: no pong for 30s -> force reconnect
        if (Date.now() - state.wsLastPong > 30000) {
          state.ws.close();
        }
      }
    }, 15000);
  }

  function stopHeartbeat() {
    if (state.wsPingInterval) {
      clearInterval(state.wsPingInterval);
      state.wsPingInterval = null;
    }
  }

  function scheduleReconnect() {
    if (state.reconnectTimer) return;
    if (state.wsRetryCount >= state.wsMaxRetries) {
      showConnBanner(t('conn_max_retries', 'Maximális újrapróbálkozás elért. Kattintson a újrapróbálkozás gombra.'));
      return;
    }
    const delay = Math.min(state.wsBaseRetryDelay * Math.pow(1.5, state.wsRetryCount), state.wsMaxRetryDelay) + Math.random() * 500;
    state.wsRetryCount++;
    state.reconnectTimer = setTimeout(() => {
      state.reconnectTimer = null;
      connectWs();
    }, delay);
  }

  function showConnBanner(msg) {
    const banner = $('connBanner');
    const text = $('connBannerText');
    if (banner && text) {
      text.textContent = msg;
      banner.classList.remove('hidden');
    }
  }

  function hideConnBanner() {
    const banner = $('connBanner');
    if (banner) banner.classList.add('hidden');
  }

  function handleWsMessage(msg) {
    if (!msg || typeof msg !== 'object') return;

    // Initial snapshot (sent on connect) has no type field - detect by telemetry + ok presence
    if (msg.telemetry !== undefined && msg.ok !== undefined) {
      state.snapshot = msg;
      renderAll();
      return;
    }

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
      let gradeMsg;
      if (payload.auto) {
        gradeMsg = state.lang === 'en'
          ? 'Automatic grade completed (cancelled/aborted route).'
          : 'Automatikus értékelés elkészült (törölt/megszakított járat).';
      } else {
        gradeMsg = state.lang === 'en' ? 'Grade completed.' : 'Értékelés elkészült.';
      }
      addLocalNotice(gradeMsg);
      return;
    }

    if (msg.type === 'profile_reset') {
      loadProfile().catch(() => {});
      return;
    }

    // Handle pong for heartbeat
    if (msg.type === 'pong') {
      state.wsLastPong = Date.now();
      return;
    }

    // Terminus ready notification
    if (msg.type === 'terminus_ready') {
      // Trigger terminus ready UI
      showTerminusPrompt();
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

  function renderProfile() {
    const p = state.profile || {};
    // Overall rating
    const overall = p.overall_rating || '—';
    setText('profileOverall', overall);
    // Total runs
    const runs = p.total_runs || 0;
    setText('profileRuns', String(runs));
    // Average score
    const avg = p.average_score != null ? String(p.average_score) : '—';
    setText('profileAvg', avg);
    // Last update
    const updated = p.last_updated ? new Date(p.last_updated * 1000).toLocaleString('hu-HU') : '—';
    setText('profileUpdated', updated);
    // Recurring issues
    const recurringList = $('profileRecurring');
    const recurring = (p.recurring_issues || []).slice(0, 5);
    if (recurringList) {
      if (recurring.length) {
        recurringList.innerHTML = recurring.map(r => `<li>${escapeHtml(r)}</li>`).join('');
      } else {
        recurringList.innerHTML = '<li class="empty">—</li>';
      }
    }
    // Strengths
    const strengthsList = $('profileStrengths');
    const strengths = (p.strengths || []).slice(0, 5);
    if (strengthsList) {
      if (strengths.length) {
        strengthsList.innerHTML = strengths.map(s => `<li>${escapeHtml(s)}</li>`).join('');
      } else {
        strengthsList.innerHTML = '<li class="empty">—</li>';
      }
    }
    // Inspector note
    const note = p.notes || '—';
    setText('profileNote', note);
    // Comfort score from current trip (if available)
    const tripComfort = state.snapshot?.trip?.comfort_score;
    const comfortEl = $('profileComfortScore');
    if (comfortEl) {
      comfortEl.textContent = tripComfort != null ? `${tripComfort}/100` : '—';
    }
    // Max overspeed from current trip
    const tripMaxOverspeed = state.snapshot?.trip?.max_overspeed_kmh;
    const overspeedEl = $('profileMaxOverspeed');
    if (overspeedEl) {
      overspeedEl.textContent = tripMaxOverspeed != null ? `${tripMaxOverspeed} km/h` : '—';
    }
    // Overspeed duration from current trip
    const tripOverspeedDur = state.snapshot?.trip?.overspeed_duration_sec;
    const overspeedDurEl = $('profileOverspeedDur');
    if (overspeedDurEl) {
      overspeedDurEl.textContent = tripOverspeedDur != null ? `${tripOverspeedDur.toFixed(1)} s` : '—';
    }
    // Connection status
    const connStatus = state.snapshot?.connection?.status || '—';
    const connStatusEl = $('profileConnStatus');
    if (connStatusEl) {
      connStatusEl.textContent = connStatus;
      connStatusEl.className = 'summary-value mono conn-status-' + connStatus.toLowerCase();
    }
    // Dropped/stale gaps
    const droppedGaps = state.snapshot?.connection?.dropped_or_stale_gaps;
    const gapsEl = $('profileDroppedGaps');
    if (gapsEl) {
      gapsEl.textContent = droppedGaps != null ? String(droppedGaps) : '0';
    }

    // Render grades
    renderGrades();
  }

  function renderGrades() {
    const list = $('gradesList');
    const empty = $('gradesEmpty');
    if (!list) return;
    if (!state.grades || !state.grades.length) {
      list.innerHTML = '';
      if (empty) empty.style.display = 'block';
      return;
    }
    if (empty) empty.style.display = 'none';
    list.innerHTML = state.grades.map(g => {
      const ts = g.ts ? new Date(g.ts * 1000).toLocaleString('hu-HU') : '—';
      const score = g.score != null ? `${g.score}/100` : '—';
      const rating = g.rating || '—';
      const summary = g.summary ? escapeHtml(g.summary) : '';
      return `
        <div class="grade-card">
          <div class="grade-head">
            <span class="grade-score">${score}</span>
            <span class="grade-rating">${escapeHtml(rating)}</span>
          </div>
          <div class="grade-meta">${ts} ${g.trip_id ? `· Trip ${g.trip_id}` : ''}</div>
          ${summary ? `<div class="grade-summary">${summary}</div>` : ''}
        </div>`;
    }).join('');
  }

  // -------------------------
  // Logbook
  // -------------------------
  async function loadLogbook() {
    try {
      const res = await api('/api/logbook?limit=50');
      renderLogbook(res.entries || []);
    } catch (e) {
      console.error('Failed to load logbook:', e);
    }
  }

  function renderLogbook(entries) {
    const list = $('logbookList');
    const empty = $('logbookEmpty');
    if (!list) return;
    if (!entries || !entries.length) {
      list.innerHTML = '';
      if (empty) empty.style.display = 'block';
      return;
    }
    if (empty) empty.style.display = 'none';
    list.innerHTML = entries.map(entry => {
      const ts = entry.ts ? new Date(entry.ts * 1000).toLocaleString('hu-HU') : '—';
      const route = escapeHtml(entry.route || '—');
      const bus = escapeHtml(entry.bus_type || '—');
      const start = escapeHtml(entry.start_time || '—');
      const end = escapeHtml(entry.end_time || '—');
      const dur = entry.duration_minutes ? `${entry.duration_minutes} perc` : '—';
      const dist = entry.distance_km ? `${entry.distance_km} km` : '—';
      const delay = entry.delay_sec != null ? formatDelay(entry.delay_sec) : '—';
      const incidents = entry.incidents_count != null ? entry.incidents_count : '—';
      const grade = entry.grade_score != null ? `${entry.grade_score}/100` : '—';
      const notes = escapeHtml(entry.notes || '');
      return `
        <div class="logbook-entry" data-id="${entry.id}">
          <div class="logbook-entry-header">
            <div>
              <div class="logbook-entry-route">${route}</div>
              <div class="logbook-entry-bus">${bus} • ${ts}</div>
            </div>
            <div class="logbook-entry-grade">${grade}</div>
          </div>
          <div class="logbook-entry-meta">
            <span>🕐 ${start} → ${end}</span>
            <span>⏱ ${dur}</span>
            <span>📏 ${dist}</span>
            <span>⏰ ${delay}</span>
            <span>⚠️ ${incidents}</span>
          </div>
          ${notes ? `<div class="logbook-entry-notes">${notes}</div>` : ''}
          <div class="logbook-entry-footer">
            <span>ID: ${entry.id}</span>
            <span>${entry.trip_id ? `Trip: ${entry.trip_id}` : ''}</span>
          </div>
        </div>
      `;
    }).join('');
  }

  async function openLogbookModal(entry = null) {
    const modal = $('logbookModal');
    const title = $('logbookModalTitle');
    const form = $('logbookForm');
    form.reset();
    $('logbookEntryId').value = '';
    if (entry) {
      title.textContent = state.lang === 'en' ? 'Edit log entry' : 'Bejegyzés szerkesztése';
      $('logbookEntryId').value = entry.id;
      $('logbookRoute').value = entry.route || '';
      $('logbookBusType').value = entry.bus_type || '';
      $('logbookStartTime').value = entry.start_time || '';
      $('logbookEndTime').value = entry.end_time || '';
      $('logbookDuration').value = entry.duration_minutes != null ? entry.duration_minutes : '';
      $('logbookDistance').value = entry.distance_km != null ? entry.distance_km : '';
      $('logbookDelay').value = entry.delay_sec != null ? entry.delay_sec : '';
      $('logbookIncidents').value = entry.incidents_count != null ? entry.incidents_count : '';
      $('logbookGrade').value = entry.grade_score != null ? entry.grade_score : '';
      $('logbookNotes').value = entry.notes || '';
    } else {
      title.textContent = t('logbook_new_title', 'Új naplóbejegyzés');
      // Pre-fill from current telemetry if available
      const tel = state.snapshot?.telemetry || {};
      if (tel.route) $('logbookRoute').value = tel.route;
      if (tel.bus_type) $('logbookBusType').value = tel.bus_type;
    }
    modal.classList.remove('hidden');
    modal.setAttribute('aria-hidden', 'false');
    $('logbookRoute').focus();
  }

  function closeLogbookModal() {
    const modal = $('logbookModal');
    modal.classList.add('hidden');
    modal.setAttribute('aria-hidden', 'true');
  }

  async function saveLogbookEntry(ev) {
    ev.preventDefault();
    const form = $('logbookForm');
    const formData = new FormData(form);
    const entryId = formData.get('entry_id');
    const payload = {
      route: formData.get('route') || '',
      bus_type: formData.get('bus_type') || '',
      start_time: formData.get('start_time') || '',
      end_time: formData.get('end_time') || '',
      duration_minutes: parseInt(formData.get('duration_minutes') || '0', 10) || null,
      distance_km: parseFloat(formData.get('distance_km') || '0') || null,
      delay_sec: parseFloat(formData.get('delay_sec') || '0') || null,
      incidents_count: parseInt(formData.get('incidents_count') || '0', 10) || 0,
      grade_score: parseInt(formData.get('grade_score') || '0', 10) || null,
      notes: formData.get('notes') || '',
      trip_id: state.snapshot?.trip?.trip_id || null,
    };
    // Remove null/empty values
    Object.keys(payload).forEach(key => {
      if (payload[key] === null || payload[key] === '' || payload[key] === 0) {
        delete payload[key];
      }
    });
    // Keep 0 for incidents_count and grade_score if explicitly set
    if (formData.get('incidents_count') !== null) payload.incidents_count = parseInt(formData.get('incidents_count'), 10);
    if (formData.get('grade_score') !== null && formData.get('grade_score') !== '') payload.grade_score = parseInt(formData.get('grade_score'), 10);

    try {
      const url = entryId ? `/api/logbook/${entryId}` : '/api/logbook';
      const method = entryId ? 'PATCH' : 'POST';
      const res = await api(url, { method, body: JSON.stringify(payload) });
      if (res.ok) {
        closeLogbookModal();
        await loadLogbook();
        addLocalNotice(state.lang === 'en' ? 'Log entry saved' : 'Bejegyzés elmentve');
      } else {
        const err = await res.json().catch(() => ({ detail: 'Unknown error' }));
        addLocalNotice(`${t('msg_error', 'Hiba történt.')}: ${err.detail}`);
      }
    } catch (e) {
      addLocalNotice(`${t('msg_error', 'Hiba történt.')}: ${e.message}`);
    }
  }

  function formatDelay(sec) {
    if (sec === null || sec === undefined) return '—';
    const sign = sec >= 0 ? '+' : '-';
    const abs = Math.abs(Math.round(sec));
    const m = Math.floor(abs / 60);
    const s = abs % 60;
    return `${sign}${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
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
    // Backend returns nvidia_api_key_configured, not nvidia_api_key_set
    const keyConfigured = c.nvidia_api_key_configured || c.nvidia_api_key_set;
    if (keyConfigured) {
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

  function syncCustomStopButton() {
    const btn = $('btnSaveCustomStop');
    const input = $('customStopInput');
    if (!btn || !input) return;
    const hasValue = !!input.value.trim();
    btn.disabled = state.pending.customStop || !hasValue;
  }

  async function submitCustomStop() {
    if (state.pending.customStop) return;
    const input = $('customStopInput');
    const val = input.value.trim();
    input.value = val;
    syncCustomStopButton();
    if (!val) {
      input.focus();
      return;
    }
    state.pending.customStop = true;
    syncCustomStopButton();
    try {
      await api('/api/delay/custom-stop', {
        method: 'POST',
        body: JSON.stringify({ target_stop: val }),
      });
      addLocalNotice(`${t('msg_stop_saved', 'Megálló rögzítve.')}: ${val}`);
      input.value = '';
      await loadState().catch(() => {});
    } catch (e) {
      const detail = (e && e.detail) ? (typeof e.detail === 'string' ? e.detail : JSON.stringify(e.detail)) : (e?.message || String(e));
      const status = e?.status ? `HTTP ${e.status}` : '';
      const msg = status ? `${status}: ${detail}` : detail;
      addLocalNotice(`${t('msg_error', 'Hiba történt.')}: ${msg}`);
      alert(`${t('msg_error', 'Hiba történt.')}\n${msg}`);
    } finally {
      state.pending.customStop = false;
      syncCustomStopButton();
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
      // Handle 429 cooldown response
      if (e.status === 429 && e.data && e.data.cooldown) {
        const retryAfter = e.data.retry_after_sec || 15;
        const msg = state.lang === 'en'
          ? `Incident cooldown active. Try again in ${retryAfter.toFixed(1)}s or use force.`
          : `Incidens cooldown aktív. Próbáld újra ${retryAfter.toFixed(1)}s múlva, vagy használd a force opciót.`;
        addLocalNotice(msg);
        // Show countdown toast
        showCooldownToast(retryAfter);
      } else {
        alert(`${t('msg_error', 'Hiba történt.')}\n${e.message}`);
      }
    } finally {
      state.pending.incident = false;
      setIncidentButtonsDisabled(false);
    }
  }

  function setIncidentButtonsDisabled(disabled) {
    qsa('.incident-btn').forEach(btn => { btn.disabled = disabled; });
    $('btnSendCustomIncident').disabled = disabled;
  }

  function showCooldownToast(seconds) {
    const toast = document.createElement('div');
    toast.className = 'cooldown-toast';
    toast.textContent = state.lang === 'en'
      ? `Cooldown: ${seconds.toFixed(1)}s remaining`
      : `Cooldown: ${seconds.toFixed(1)}s hátra`;
    document.body.appendChild(toast);
    let remaining = seconds;
    const interval = setInterval(() => {
      remaining -= 0.1;
      if (remaining <= 0) {
        clearInterval(interval);
        toast.remove();
      } else {
        toast.textContent = state.lang === 'en'
          ? `Cooldown: ${remaining.toFixed(1)}s remaining`
          : `Cooldown: ${remaining.toFixed(1)}s hátra`;
      }
    }, 100);
    // Auto-remove after timeout
    setTimeout(() => {
      clearInterval(interval);
      if (toast.parentNode) toast.remove();
    }, seconds * 1000 + 500);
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

  async function acknowledgeAction() {
    const snap = state.snapshot || {};
    const warning = snap.active_warning || null;
    if (!warning || warning.status_tag !== 'RÖVIDÍTÉS') return;
    
    state.pending.acknowledge = true;
    try {
      // Mark as acknowledged locally immediately
      if (state.snapshot && state.snapshot.active_warning) {
        state.snapshot.active_warning.action_acknowledged = true;
        state.snapshot.active_warning.compliance_status = 'AT_TARGET';
        renderDispatch();
      }
      await api('/api/warning/acknowledge', {
        method: 'POST',
        body: JSON.stringify({ action: 'acknowledge' }),
      });
      addLocalNotice(t('msg_acknowledged', 'Megjegyzés rögzítve.'));
    } catch (e) {
      addLocalNotice(`${t('msg_error', 'Hiba történt.')}: ${e.message}`);
    } finally {
      state.pending.acknowledge = false;
      renderDispatch();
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
    if (tabName === 'profile') {
      loadProfile().catch(() => {});
      loadShifts().catch(() => {});
    } else if (tabName === 'logbook') {
      loadLogbook().catch(() => {});
    } else if (tabName === 'events') {
      renderEventLog();
    } else if (tabName === 'settings') {
      // keep form
    } else if (tabName === 'telemetry') {
      // nothing special
    }
  }

  // -------------------------
  // Bring-to-front (OBU panels/popups)
  // -------------------------
  function bringToFront(el) {
    if (!el) return;
    state.topZIndex++;
    el.style.zIndex = state.topZIndex;
    // remove marker from others (visual only)
    qsa('.focus-panel').forEach(p => p.classList.remove('focus-top'));
    el.classList.add('focus-top');
  }

  function initFocusPanels() {
    qsa('.focus-panel').forEach(el => {
      el.addEventListener('mousedown', () => bringToFront(el));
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
    $('customStopInput').addEventListener('input', syncCustomStopButton);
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
    $('btnAcknowledgeAction').addEventListener('click', acknowledgeAction);

    // Profile
    $('btnRefreshProfile').addEventListener('click', () => loadProfile().catch(() => {}));
    $('btnResetProfile').addEventListener('click', resetProfile);
    const resetFromSettings = $('btnResetProfileSettings');
    if (resetFromSettings) resetFromSettings.addEventListener('click', resetProfile);

    // Settings
    $('settingsForm').addEventListener('submit', saveSettings);

    // Logbook
    $('btnNewLogEntry').addEventListener('click', () => openLogbookModal());
    $('btnRefreshLogbook').addEventListener('click', () => loadLogbook().catch(() => {}));
    $('btnCancelLogEntry').addEventListener('click', closeLogbookModal);
    $('logbookModalClose').addEventListener('click', closeLogbookModal);
    $('logbookForm').addEventListener('submit', saveLogbookEntry);
    // Close modal on backdrop click
    $('logbookModal').addEventListener('click', (e) => {
      if (e.target === $('logbookModal')) closeLogbookModal();
    });

    // Events
    $('btnRefreshEvents').addEventListener('click', () => renderEventLog());
    $('btnClearEvents').addEventListener('click', () => {
      // Clear event log by sending a command to backend or just clear UI
      if (state.snapshot && state.snapshot.event_log) {
        state.snapshot.event_log = [];
        renderEventLog();
      }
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
  window.__VONALOR_IIFE_RAN = true;
})();