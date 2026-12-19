(() => {
  'use strict';

  REGEX_PLACEHOLDER -------------------------
  REGEX_PLACEHOLDER State
  REGEX_PLACEHOLDER -------------------------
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

  REGEX_PLACEHOLDER -------------------------
  REGEX_PLACEHOLDER Utilities
  REGEX_PLACEHOLDER -------------------------
  function escapeHtml(str) {
    return String(str ?? '')
      .replace(REGEX_PLACEHOLDER, '&amp;')
      .replace(REGEX_PLACEHOLDER, '&lt;')
      .replace(REGEX_PLACEHOLDER, '&gt;')
      .replace(REGEX_PLACEHOLDER, '&quot;')
      .replace(REGEX_PLACEHOLDER, '&#39;');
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
    const m = Math.floor(abs REGEX_PLACEHOLDERjson', ...(opts.headers || {}) },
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

  REGEX_PLACEHOLDER -------------------------
  REGEX_PLACEHOLDER Locale REGEX_PLACEHOLDERREGEX_PLACEHOLDERapiREGEX_PLACEHOLDERhu').catch(() => null),
        api('REGEX_PLACEHOLDERlocalesREGEX_PLACEHOLDERREGEX_PLACEHOLDER AI döntések'));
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

    setText('hdrIncident', t('incident_title', 'Esemény REGEX_PLACEHOLDER Értékelés'));
    setText('incidentHint', state.lang === 'en'
      ? 'AI is called only on reportREGEX_PLACEHOLDERrading gates. No continuous AI calls.'
      : 'Az AI csak bejelentéskor REGEX_PLACEHOLDER értékeléskor hívódik. Nincs folyamatos AI hívás.');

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
    setText('lblHardBrake', t('settings_hard_brake', 'Erős fékezés (mREGEX_PLACEHOLDER²)'));
    setText('lblHighLatG', t('settings_high_lat_g', 'Nagy oldalg-erő (g)'));
    setText('btnSaveSettings', t('settings_save', 'Mentés'));

    REGEX_PLACEHOLDER Logbook modal
    setText('logbookModalTitle', t('logbook_new_title', 'Új naplóbejegyzés'));
    setText('logbookRoute', t('logbook_route', 'JárműREGEX_PLACEHOLDER LAN use. No audio. No continuous AI calls.'
      : 'Tablet REGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDER^(\\d{1,2}):(\\d{2})(?::(\\d{2}))?$REGEX_PLACEHOLDERREGEX_PLACEHOLDER 1000) - last) < 10);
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
    const connLabel = !state.wsConnected
      ? (state.lang === 'en' ? 'OFFLINE' : 'OFFLINE')
      : (udpOk ? (state.lang === 'en' ? 'ONLINE' : 'ONLINE') : (state.lang === 'en' ? 'NO SIGNAL' : 'NINCS JEL'));
    if (connText) connText.textContent = connLabel;
    if (connDotWrap) {
      connDotWrap.className = 'obu-status ' + (!state.wsConnected ? 'offline' : (udpOk ? 'online' : 'warn'));
    }

    REGEX_PLACEHOLDER No PC clock REGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERellipsis rendering path. Missing value is plain text, never a glyphREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERoption>`).join('');
  }

  async function dismissReminder(reminderId) {
    if (!reminderId) return;
    state.dismissedReminderIds.add(reminderId);
    if (state.snapshot && Array.isArray(state.snapshot.reminders)) {
      state.snapshot.reminders = state.snapshot.reminders.filter(r => r.id !== reminderId);
      renderReminders();
    }
    try {
      await api('REGEX_PLACEHOLDERreminderREGEX_PLACEHOLDER AC' : 'Fűtés REGEX_PLACEHOLDERpan>
            <span class="reminder-card-title">${escapeHtml(title)}<REGEX_PLACEHOLDERpan>
          <REGEX_PLACEHOLDERdiv>
          <div class="reminder-card-hint">${escapeHtml(state.lang === 'en' ? 'Click to dismiss' : 'Kattints az eltüntetéshez')}<REGEX_PLACEHOLDERbutton>`;
    }).join('');

    qsa('.reminder-card', cards).forEach((btn) => {
      btn.addEventListener('click', () => dismissReminder(btn.dataset.reminderId));
    });
  }

  function renderDelayPrompt() {
    const trip = state.snapshot?.trip || {};
    const awaiting = !!trip.awaiting_delay_reason;
    show('delayPromptBox', awaiting);
    REGEX_PLACEHOLDER buttons enabledREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDER message
    const actionLabel = warning?.action_button_label || showDecision?.action_button_label || (state.lang === 'en' ? 'Acknowledge' : 'Végrehajtva');
    setText('valActionLabel', actionLabel);

    const msg = warning?.message || showDecision?.dispatch_message || showDecision?.message || '—';
    setText('valDispatchMessage', msg);

    REGEX_PLACEHOLDER Compliance pill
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

    REGEX_PLACEHOLDER action label REGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERrading.
    const showResolve = !!warning && !awaitingCustom;
    const resolveRow = $('warningActionRow');
    resolveRow.style.display = showResolve ? 'flex' : 'none';
    const resolveBtn = $('btnResolveWarning');
    resolveBtn.textContent = actionLabel;
    resolveBtn.disabled = state.pending.resolve;
    REGEX_PLACEHOLDER Style dangerREGEX_PLACEHOLDER status
    const isDanger = !!warning?.cancels_route || String(statusTag || '').includes('VÉSZ');
    resolveBtn.className = 'btn ' + (isDanger ? 'btn-danger' : 'btn-primary');

    REGEX_PLACEHOLDER meta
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
  }

  REGEX_PLACEHOLDER -------------------------
  REGEX_PLACEHOLDER WebSocket
  REGEX_PLACEHOLDER -------------------------
  function connectWs() {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${proto}REGEX_PLACEHOLDER${window.location.host}REGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERrades after grade
      loadProfile().catch(() => {});
      let gradeMsg;
      if (payload.auto) {
        gradeMsg = state.lang === 'en'
          ? 'Automatic grade completed (cancelledREGEX_PLACEHOLDERegszakított járat).';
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

    REGEX_PLACEHOLDER Generic event wrapper: may contain snapshot updates later; ignore unknowns safely
    if (msg.type === 'pong') return;
  }

  function triggerDelayFlash() {
    const box = $('delayPromptBox');
    REGEX_PLACEHOLDER Make sure visible if we are awaiting reason
    if (state.snapshot?.trip?.awaiting_delay_reason) {
      box.classList.remove('hidden');
    }
    box.classList.remove('flash-alert');
    REGEX_PLACEHOLDER force reflow so animation can restart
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

  REGEX_PLACEHOLDER -------------------------
  REGEX_PLACEHOLDER Actions
  REGEX_PLACEHOLDER -------------------------
  async function loadConfig() {
    const res = await api('REGEX_PLACEHOLDERconfig');
    state.config = res.config;
    state.lang = res.config?.app_lang || 'hu';
    applyI18n();
    populateSettingsForm();
  }

  async function loadState() {
    const res = await api('REGEX_PLACEHOLDERtate');
    state.snapshot = res.state;
    if (res.state?.config?.app_lang) {
      state.lang = res.state.config.app_lang;
      applyI18n();
    }
    renderAll();
  }

  async function loadProfile() {
    const res = await api('REGEX_PLACEHOLDERprofile');
    state.profile = res.profile || null;
    state.grades = res.grades || [];
    state.incidents = res.incidents || [];
    renderProfile();
  }

  REGEX_PLACEHOLDER -------------------------
  REGEX_PLACEHOLDER Logbook
  REGEX_PLACEHOLDER -------------------------
  async function loadLogbook() {
    try {
      const res = await api('REGEX_PLACEHOLDERlogbook?limit=50');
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
      const grade = entry.grade_score != null ? `${entry.grade_score}REGEX_PLACEHOLDERdiv>
              <div class="logbook-entry-bus">${bus} • ${ts}<REGEX_PLACEHOLDERdiv>
            <div class="logbook-entry-grade">${grade}<REGEX_PLACEHOLDERdiv>
          <div class="logbook-entry-meta">
            <span>🕐 ${start} → ${end}<REGEX_PLACEHOLDERpan>
            <span>📏 ${dist}<REGEX_PLACEHOLDERpan>
            <span>⚠️ ${incidents}<REGEX_PLACEHOLDERdiv>
          ${notes ? `<div class="logbook-entry-notes">${notes}<REGEX_PLACEHOLDERpan>
            <span>${entry.trip_id ? `Trip: ${entry.trip_id}` : ''}<REGEX_PLACEHOLDERdiv>
        <REGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERempty values
    Object.keys(payload).forEach(key => {
      if (payload[key] === null || payload[key] === '' || payload[key] === 0) {
        delete payload[key];
      }
    });
    REGEX_PLACEHOLDER Keep 0 for incidents_count and grade_score if explicitly set
    if (formData.get('incidents_count') !== null) payload.incidents_count = parseInt(formData.get('incidents_count'), 10);
    if (formData.get('grade_score') !== null && formData.get('grade_score') !== '') payload.grade_score = parseInt(formData.get('grade_score'), 10);

    try {
      const url = entryId ? `REGEX_PLACEHOLDERlogbookREGEX_PLACEHOLDERapiREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERapiREGEX_PLACEHOLDERREGEX_PLACEHOLDERapiREGEX_PLACEHOLDERreason', {
        method: 'POST',
        body: JSON.stringify({ reason }),
      });
      addLocalNotice(t('msg_reason_sent', 'Késési ok rögzítve.'));
      REGEX_PLACEHOLDER snapshot will arrive via WS; also fetch as fallback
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
      await api('REGEX_PLACEHOLDERdelay/custom-stop', {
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
      await api('REGEX_PLACEHOLDERncident', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      addLocalNotice(t('msg_incident_sent', 'Incidens elküldve.'));
      REGEX_PLACEHOLDER clear custom text when sent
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
      const res = await api('REGEX_PLACEHOLDERwarningREGEX_PLACEHOLDER100)`);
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
      const res = await api('REGEX_PLACEHOLDERhiftREGEX_PLACEHOLDER100)`);
      await loadState().catch(() => {});
      await loadProfile().catch(() => {});
      REGEX_PLACEHOLDER switch to profile tab to show result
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
      REGEX_PLACEHOLDER Mark as acknowledged locally immediately
      if (state.snapshot && state.snapshot.active_warning) {
        state.snapshot.active_warning.action_acknowledged = true;
        state.snapshot.active_warning.compliance_status = 'AT_TARGET';
        renderDispatch();
      }
      await api('REGEX_PLACEHOLDERwarningREGEX_PLACEHOLDERapiREGEX_PLACEHOLDERreset', {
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

  REGEX_PLACEHOLDER -------------------------
  REGEX_PLACEHOLDER Tabs REGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDER* keep form *REGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERpopups)
  REGEX_PLACEHOLDER -------------------------
  function bringToFront(el) {
    if (!el) return;
    state.topZIndex += 1;
    el.style.zIndex = String(state.topZIndex);
    el.classList.add('is-front');
    REGEX_PLACEHOLDER remove marker from others (visual only)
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
    REGEX_PLACEHOLDER Tabs
    qsa('.tab-btn').forEach(btn => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    REGEX_PLACEHOLDER Delay reason
    $('btnReasonTraffic').addEventListener('click', () => submitDelayReason('TRAFFIC'));
    $('btnReasonSlow').addEventListener('click', () => submitDelayReason('SLOW_DRIVING'));

    REGEX_PLACEHOLDER Custom stop
    $('btnSaveCustomStop').addEventListener('click', submitCustomStop);
    $('customStopInput').addEventListener('input', syncCustomStopButton);
    $('customStopInput').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        submitCustomStop();
      }
    });

    REGEX_PLACEHOLDER Incident presets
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

    REGEX_PLACEHOLDER Resolve warning REGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERREGEX_PLACEHOLDERetrics fresh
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
