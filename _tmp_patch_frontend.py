from pathlib import Path

p = Path('frontend/app.js')
t = p.read_text(encoding='utf-8')

old = """  function renderTelemetryBar() {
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

    setText('valCompletion', completion === null ? '—' : `${Math.round(completion)}%`);
    setText('valStop', stop);
    setText('valNextStops', nextStops.length ? nextStops.join(' → ') : '—');

    // datalist for custom stop
    const dl = $('nextStopsDatalist');
    dl.innerHTML = nextStops.map(s => `<option value="${escapeHtml(s)}"></option>`).join('');
  }"""

new = r"""  function gameTimeDisplay(hourValue) {
    if (hourValue === null || hourValue === undefined || Number.isNaN(Number(hourValue))) return '--:--';
    const h = Math.max(0, Math.min(23, Math.floor(Number(hourValue))));
    return `${String(h).padStart(2, '0')}:00`;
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
    if (gameTimeEl) gameTimeEl.textContent = gameTimeDisplay(tel.in_game_hour);
    setText('valCompletion', completion === null ? '—' : `${Math.round(completion)}%`);
    setText('valStop', stop);
    setText('valNextStops', nextStops.length ? nextStops.join(' → ') : '—');

    // datalist for custom stop
    const dl = $('nextStopsDatalist');
    if (dl) dl.innerHTML = nextStops.map(s => `<option value="${escapeHtml(s)}"></option>`).join('');
  }"""

if old not in t:
    raise SystemExit('renderTelemetryBar not found')
p.write_text(t.replace(old, new, 1), encoding='utf-8')
print('ok')
