from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from .config import DEFAULT_THRESHOLDS


def _now() -> float:
    return time.time()


def _safe_float(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except Exception:
        return None


def _safe_int(v: Any) -> Optional[int]:
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except Exception:
        return None


def _safe_str(v: Any) -> str:
    if v is None:
        return ""
    return str(v)


def _format_delay(delay_sec: Optional[float]) -> str:
    if delay_sec is None:
        return "—"
    sign = "+" if delay_sec >= 0 else "-"
    total = int(abs(delay_sec))
    m = total // 60
    s = total % 60
    return f"{sign}{m:02d}:{s:02d}"


class TelemetryEngine:
    def __init__(self, config: Dict[str, Any], on_broadcast: Optional[Any] = None, on_log: Optional[Any] = None):
        self.config = config
        self.on_broadcast = on_broadcast  # async callable (event_type, payload)
        self.on_log = on_log  # callable(event_type, payload)
        self.transport: Optional[asyncio.transports.DatagramTransport] = None
        self._udp_protocol: Optional[asyncio.DatagramProtocol] = None

        self.latest_raw: Dict[str, Any] = {}
        self.latest_ts: Optional[float] = None
        self.packet_count: int = 0
        self.last_packet_at: Optional[float] = None

        # derived tracking
        self._prev_speed_kmh: Optional[float] = None
        self._prev_ts: Optional[float] = None
        self._prev_accel_mps2: Optional[float] = None
        self._prev_delay_sec: Optional[float] = None

        self.trip_id: str = uuid.uuid4().hex[:10]
        self.trip_started_at: float = _now()
        self.trip_active: bool = True
        self.trip_ended: bool = False

        # state machine
        self.awaiting_delay_reason: bool = False
        self.delay_50pct_triggered_for_trip: bool = False
        self.delay_reason: Optional[str] = None
        self.delay_prompt_started_at: Optional[float] = None
        self.last_delay_flash_at: Optional[float] = None
        self.awaiting_custom_stop: bool = False
        self.custom_stop: Optional[str] = None

        # active warning / dispatch
        self.active_warning: Optional[Dict[str, Any]] = None
        self.last_dispatch: Optional[Dict[str, Any]] = None
        self.pending_delay_decision: Optional[Dict[str, Any]] = None

        # reminders (local, shown once per bus-start/condition, dismissible)
        self.active_reminders: List[Dict[str, str]] = []
        self._reminder_last_sent: Dict[str, float] = {}  # kept for compatibility/log throttling metadata
        self.dismissed_reminder_ids: Set[str] = set()
        self.emitted_reminder_ids: Set[str] = set()
        self.bus_started: bool = False
        self._bus_start_cycle: int = 0
        self._last_bus_start_ts: Optional[float] = None

        # metrics
        self.metrics: Dict[str, Any] = self._fresh_metrics()

        # recent events log in memory (UI)
        self.event_log: List[Dict[str, Any]] = []
        self.max_log = 200

        # WS clients managed outside; but we keep a snapshot
        self.ws_clients: Set[Any] = set()

        # last seen identity to detect trip change
        self._last_route: str = ""
        self._last_bus_type: str = ""

        # lock for state updates
        self.lock = asyncio.Lock()

    def _fresh_metrics(self) -> Dict[str, Any]:
        return {
            "samples": 0,
            "hard_brake_count": 0,
            "hard_accel_count": 0,
            "high_lateral_g_count": 0,
            "speeding_count": 0,
            "early_departure_count": 0,
            "max_speed_kmh": 0.0,
            "max_delay_sec": 0.0,
            "min_delay_sec": 0.0,
            "dispatch_compliance_miss_count": 0,
            "incident_count": 0,
            "last_update_ts": None,
        }

    def update_config(self, config: Dict[str, Any]) -> None:
        self.config = config

    def _thresholds(self) -> Dict[str, float]:
        t = dict(DEFAULT_THRESHOLDS)
        cfg = (self.config or {}).get("thresholds") or {}
        for k in t.keys():
            if k in cfg:
                try:
                    t[k] = float(cfg[k])
                except Exception:
                    pass
        return t

    def _log(self, event_type: str, payload: Dict[str, Any]) -> None:
        tel = self.latest_raw or {}
        gh = tel.get("in_game_hour")
        game_time = None
        if isinstance(gh, int) and 0 <= gh <= 23:
            game_time = f"{gh:02d}:00:00"
        entry = {"ts": _now(), "type": event_type, "payload": payload, "game_time": game_time}
        self.event_log.append(entry)
        if len(self.event_log) > self.max_log:
            self.event_log = self.event_log[-self.max_log :]
        if self.on_log:
            try:
                self.on_log(event_type, payload)
            except Exception:
                pass

    def get_snapshot(self) -> Dict[str, Any]:
        tel = self.latest_raw or {}
        delay_sec = _safe_float(tel.get("delay_sec"))
        scheduled = _safe_float(tel.get("scheduled_runtime_sec")) or 0.0
        next_stops = tel.get("next_stops") if isinstance(tel.get("next_stops"), list) else []
        next_stops = [str(s) for s in next_stops[:3] if s is not None and str(s).strip()]
        return {
            "type": "snapshot",
            "ts": _now(),
            "config": {
                "app_lang": self.config.get("app_lang", "hu"),
            },
            "connection": {
                "udp_listening": self.transport is not None,
                "udp_port": self.config.get("udp_port"),
                "last_packet_at": self.last_packet_at,
                "packet_count": self.packet_count,
                "has_telemetry": self.latest_ts is not None,
            },
            "telemetry": tel,
            "telemetry_meta": {
                "last_packet_at": self.last_packet_at,
                "delay_display": _format_delay(delay_sec),
                "next_stops": next_stops,
            },
            "trip": {
                "trip_id": self.trip_id,
                "started_at": self.trip_started_at,
                "active": self.trip_active,
                "delay_50pct_triggered_for_trip": self.delay_50pct_triggered_for_trip,
                "awaiting_delay_reason": self.awaiting_delay_reason,
                "delay_reason": self.delay_reason,
                "awaiting_custom_stop": self.awaiting_custom_stop,
                "custom_stop": self.custom_stop,
                "scheduled_runtime_sec": scheduled,
                "delay_ratio": (delay_sec / scheduled) if (delay_sec is not None and scheduled > 0) else None,
            },
            "active_warning": self.active_warning,
            "last_dispatch": self.last_dispatch,
            "pending_delay_decision": self.pending_delay_decision,
            "reminders": self.active_reminders,
            "metrics": self.metrics,
            "event_log": self.event_log[-80:],
        }

    async def broadcast_snapshot(self) -> None:
        if self.on_broadcast:
            await self.on_broadcast("snapshot", self.get_snapshot())

    async def broadcast(self, event_type: str, payload: Dict[str, Any]) -> None:
        if self.on_broadcast:
            await self.on_broadcast(event_type, payload)

    def _append_dispatch_log(self, kind: str, message: str, extra: Optional[Dict[str, Any]] = None) -> None:
        payload = {"kind": kind, "message": message}
        if extra:
            payload.update(extra)
        self._log("dispatch", payload)

    def _maybe_trip_rollover(self, tel: Dict[str, Any]) -> None:
        route = _safe_str(tel.get("route")).strip()
        bus_type = _safe_str(tel.get("bus_type")).strip()
        # New trip heuristic: route changed to a different non-empty route after we had one
        if route and self._last_route and route != self._last_route:
            # finalize previous trip context silently (no auto grade) and start fresh
            self._log("trip_rollover", {"from_route": self._last_route, "to_route": route})
            self.reset_trip(new_route=route, bus_type=bus_type, reason="route_change")
        # If route appears for first time, just set
        if route:
            self._last_route = route
        if bus_type:
            self._last_bus_type = bus_type

    def reset_trip(self, new_route: str = "", bus_type: str = "", reason: str = "manual") -> None:
        self.trip_id = uuid.uuid4().hex[:10]
        self.trip_started_at = _now()
        self.trip_active = True
        self.trip_ended = False
        self.awaiting_delay_reason = False
        self.delay_50pct_triggered_for_trip = False
        self.delay_reason = None
        self.delay_prompt_started_at = None
        self.last_delay_flash_at = None
        self.awaiting_custom_stop = False
        self.custom_stop = None
        self.active_warning = None
        self.last_dispatch = None
        self.pending_delay_decision = None
        self.active_reminders = []
        self._reminder_last_sent = {}
        self.dismissed_reminder_ids = set()
        self.emitted_reminder_ids = set()
        self.bus_started = False
        self.metrics = self._fresh_metrics()
        self._prev_speed_kmh = None
        self._prev_ts = None
        self._prev_accel_mps2 = None
        self._prev_delay_sec = None
        if new_route:
            self._last_route = new_route
        if bus_type:
            self._last_bus_type = bus_type
        self._log("trip_reset", {"reason": reason, "trip_id": self.trip_id, "route": self._last_route})

    def _normalize_packet(self, raw: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(raw, dict):
            return None
        # Accept both our canonical names and a few common alternates
        def pick(*keys):
            for k in keys:
                if k in raw and raw[k] is not None:
                    return raw[k]
            return None

        route = _safe_str(pick("route", "line", "line_number", "route_id")).strip()
        bus_type = _safe_str(pick("bus_type", "bus", "vehicle", "vehicle_type")).strip()
        next_stops = pick("next_stops", "nextStops", "upcoming_stops")
        if isinstance(next_stops, list):
            next_stops = [str(s).strip() for s in next_stops[:3] if s is not None and str(s).strip()]
        elif isinstance(next_stops, str) and next_stops.strip():
            # allow comma/pipe separated
            parts = [p.strip() for p in next_stops.replace("|", ",").split(",") if p.strip()]
            next_stops = parts[:3]
        else:
            next_stops = []

        doors_open = pick("doors_open", "doors", "door_open")
        if isinstance(doors_open, bool):
            doors = doors_open
        elif isinstance(doors_open, (int, float)):
            doors = bool(doors_open)
        elif isinstance(doors_open, str):
            doors = doors_open.strip().lower() in {"1", "true", "yes", "open"}
        else:
            doors = False

        electrics_ok = pick("electrics_ok", "electrics", "electric_ok")
        if isinstance(electrics_ok, bool):
            elec = electrics_ok
        elif isinstance(electrics_ok, (int, float)):
            elec = bool(electrics_ok)
        elif isinstance(electrics_ok, str):
            elec = electrics_ok.strip().lower() in {"1", "true", "yes", "ok"}
        else:
            elec = True

        collision = pick("collision", "crash", "impact")
        if isinstance(collision, bool):
            col = collision
        elif isinstance(collision, (int, float)):
            col = bool(collision)
        elif isinstance(collision, str):
            col = collision.strip().lower() in {"1", "true", "yes"}
        else:
            col = False

        tel = {
            "timestamp_unix": _safe_float(pick("timestamp_unix", "timestamp", "ts")) or _now(),
            "route": route,
            "bus_type": bus_type,
            "speed_kmh": _safe_float(pick("speed_kmh", "speed", "velocity_kmh")),
            "speed_limit_kmh": _safe_float(pick("speed_limit_kmh", "speed_limit", "limit_kmh")),
            "accel_mps2": _safe_float(pick("accel_mps2", "acceleration", "accel")),
            "lateral_g": _safe_float(pick("lateral_g", "lat_g", "lateral_accel_g")),
            "delay_sec": _safe_float(pick("delay_sec", "delay", "delay_seconds")),
            "scheduled_runtime_sec": _safe_float(pick("scheduled_runtime_sec", "scheduled_runtime", "runtime_sec")) or 0.0,
            "tour_completion_pct": _safe_float(pick("tour_completion_pct", "completion_pct", "progress_pct")),
            "current_stop": (str(pick("current_stop", "stop_name", "currentStop")).strip() or None) if pick("current_stop", "stop_name", "currentStop") is not None else None,
            "next_stops": next_stops,
            "doors_open": doors,
            "electrics_ok": elec,
            "collision": col,
            "in_game_hour": _safe_int(pick("in_game_hour", "hour", "game_hour")),
            "ambient_temp_c": _safe_float(pick("ambient_temp_c", "temp_c", "ambient_temp")),
        }
        # clamp/clean
        if tel["tour_completion_pct"] is not None:
            tel["tour_completion_pct"] = max(0.0, min(100.0, tel["tour_completion_pct"]))
        if tel["in_game_hour"] is not None:
            tel["in_game_hour"] = max(0, min(23, tel["in_game_hour"]))
        if tel["speed_kmh"] is None:
            tel["speed_kmh"] = 0.0
        return tel

    def _update_metrics(self, tel: Dict[str, Any]) -> List[Dict[str, Any]]:
        events: List[Dict[str, Any]] = []
        thresholds = self._thresholds()
        now = _now()
        speed = float(tel.get("speed_kmh") or 0.0)
        delay = tel.get("delay_sec")
        accel = tel.get("accel_mps2")
        lateral_g = tel.get("lateral_g")
        limit = tel.get("speed_limit_kmh")

        self.metrics["samples"] = int(self.metrics.get("samples", 0)) + 1
        self.metrics["last_update_ts"] = now
        self.metrics["max_speed_kmh"] = max(float(self.metrics.get("max_speed_kmh") or 0.0), speed)
        if isinstance(delay, (int, float)):
            self.metrics["max_delay_sec"] = max(float(self.metrics.get("max_delay_sec") or 0.0), float(delay))
            self.metrics["min_delay_sec"] = min(float(self.metrics.get("min_delay_sec") or 0.0), float(delay))
            # early departure: only when delay is below (more negative than) threshold, e.g. -100 < -90
            if float(delay) < float(thresholds["early_threshold_sec"]):
                # count rising edge into early territory to avoid spamming each packet
                prev = self._prev_delay_sec
                if prev is None or float(prev) >= float(thresholds["early_threshold_sec"]):
                    self.metrics["early_departure_count"] = int(self.metrics.get("early_departure_count", 0)) + 1
                    events.append({"kind": "early_departure", "message": f"Early departure detected (delay {delay:.0f}s)", "delay_sec": delay})

        # acceleration thresholds (per crossing event)
        if isinstance(accel, (int, float)):
            prev_a = self._prev_accel_mps2
            if float(accel) <= float(thresholds["hard_brake_mps2"]) and (prev_a is None or float(prev_a) > float(thresholds["hard_brake_mps2"])):
                self.metrics["hard_brake_count"] = int(self.metrics.get("hard_brake_count", 0)) + 1
                events.append({"kind": "hard_brake", "message": f"Hard braking ({accel:.2f} m/s²)", "accel_mps2": accel})
            if float(accel) >= float(thresholds["hard_accel_mps2"]) and (prev_a is None or float(prev_a) < float(thresholds["hard_accel_mps2"])):
                self.metrics["hard_accel_count"] = int(self.metrics.get("hard_accel_count", 0)) + 1
                events.append({"kind": "hard_accel", "message": f"Hard acceleration ({accel:.2f} m/s²)", "accel_mps2": accel})

        if isinstance(lateral_g, (int, float)):
            if abs(float(lateral_g)) >= float(thresholds["high_lateral_g"]):
                # edge-trigger-ish: only count when previous was below
                # store previous lateral in metrics
                prev_lat = self.metrics.get("_prev_lateral_g")
                if prev_lat is None or abs(float(prev_lat)) < float(thresholds["high_lateral_g"]):
                    self.metrics["high_lateral_g_count"] = int(self.metrics.get("high_lateral_g_count", 0)) + 1
                    events.append({"kind": "high_lateral_g", "message": f"High lateral G ({float(lateral_g):.2f}g)", "lateral_g": lateral_g})
            self.metrics["_prev_lateral_g"] = float(lateral_g)

        if isinstance(limit, (int, float)) and limit > 0 and speed > float(limit) + 2.0:
            prev_speeding = bool(self.metrics.get("_prev_speeding"))
            if not prev_speeding:
                self.metrics["speeding_count"] = int(self.metrics.get("speeding_count", 0)) + 1
                events.append({"kind": "speeding", "message": f"Speeding ({speed:.0f} > {float(limit):.0f} km/h)", "speed_kmh": speed, "speed_limit_kmh": limit})
            self.metrics["_prev_speeding"] = True
        else:
            self.metrics["_prev_speeding"] = False

        self._prev_delay_sec = float(delay) if isinstance(delay, (int, float)) else self._prev_delay_sec
        self._prev_accel_mps2 = float(accel) if isinstance(accel, (int, float)) else self._prev_accel_mps2
        self._prev_speed_kmh = speed
        self._prev_ts = now
        return events

    def _compute_reminders(self, tel: Dict[str, Any]) -> List[Dict[str, str]]:
        """Compute FUTÁR-style reminders.

        Rules:
        - Emit once per bus-start/condition cycle (no repeat on every packet).
        - Dismissed reminders stay dismissed until the next detected bus start.
        """
        reminders: List[Dict[str, str]] = []
        hour = tel.get("in_game_hour")
        temp = tel.get("ambient_temp_c")
        lang = self.config.get("app_lang", "hu")
        bus_active = bool(self._is_bus_started(tel))
        if not bus_active:
            return reminders

        if isinstance(hour, int) and (hour >= 19 or hour <= 5):
            reminders.append({
                "id": "lights_reminder",
                "severity": "warning",
                "title": "Világítás" if lang == "hu" else "Lights",
                "message": "Ne felejtsd el a világítást!" if lang == "hu" else "Don't forget your lights!",
            })
        if isinstance(temp, (int, float)) and float(temp) <= 5.0:
            reminders.append({
                "id": "climate_reminder",
                "severity": "warning",
                "title": "Fűtés / klíma" if lang == "hu" else "Heating / AC",
                "message": "Ne felejtsd el a fűtést / klímát!" if lang == "hu" else "Don't forget heating / AC!",
            })
        return reminders

    def _is_bus_started(self, tel: Dict[str, Any]) -> bool:
        """Detect active/started bus state from telemetry (best-effort, read-only)."""
        speed = float(tel.get("speed_kmh") or 0.0)
        electrics_ok = tel.get("electrics_ok")
        route = str(tel.get("route") or "").strip()
        current_stop = str(tel.get("current_stop") or "").strip()
        has_context = bool(route or current_stop or tel.get("next_stops"))
        if speed >= 1.5:
            return True
        if electrics_ok is True and has_context:
            return True
        if has_context and speed > 0.2:
            return True
        return False

    def _update_bus_start_state(self, tel: Dict[str, Any]) -> bool:
        """Returns True when a new bus-start cycle is detected."""
        started_now = self._is_bus_started(tel)
        prev = self.bus_started
        # New cycle when we transition from inactive -> active
        if started_now and not prev:
            self.bus_started = True
            self._bus_start_cycle += 1
            self._last_bus_start_ts = _now()
            # New bus start means reminders can appear again
            self.dismissed_reminder_ids.clear()
            self.emitted_reminder_ids.clear()
            self._log("bus_start_detected", {
                "cycle": self._bus_start_cycle,
                "route": tel.get("route"),
                "speed_kmh": tel.get("speed_kmh"),
            })
            return True

        # Keep started flag true while active; reset to false when clearly idle.
        if not started_now:
            # Only mark idle when essentially stopped and no movement context suggests active driving.
            speed = float(tel.get("speed_kmh") or 0.0)
            if speed < 0.5:
                self.bus_started = False
        else:
            self.bus_started = True
        return False

    def _refresh_active_reminders(self, tel: Dict[str, Any]) -> List[Dict[str, str]]:
        candidates = self._compute_reminders(tel)
        active: List[Dict[str, str]] = []
        for reminder in candidates:
            rid = str(reminder.get("id") or "").strip()
            if not rid:
                continue
            if rid in self.dismissed_reminder_ids:
                continue
            # Emit once per cycle/condition activation. If it was emitted before and not dismissed,
            # keep it active (so it can still be shown) but do not log again.
            if rid not in self.emitted_reminder_ids:
                self.emitted_reminder_ids.add(rid)
                self._reminder_last_sent[rid] = _now()
                self._log("reminder", {
                    "id": rid,
                    "title": reminder.get("title"),
                    "message": reminder.get("message"),
                    "bus_start_cycle": self._bus_start_cycle,
                })
            active.append(reminder)
        self.active_reminders = active
        return active

    def dismiss_reminder(self, reminder_id: str) -> Dict[str, Any]:
        rid = str(reminder_id or "").strip()
        if not rid:
            return {"ok": False, "dismissed": False, "reason": "missing_id"}
        self.dismissed_reminder_ids.add(rid)
        before = len(self.active_reminders)
        self.active_reminders = [r for r in self.active_reminders if str(r.get("id")) != rid]
        removed = before != len(self.active_reminders)
        self._log("reminder_dismissed", {"id": rid, "removed_active": removed, "bus_start_cycle": self._bus_start_cycle})
        return {"ok": True, "dismissed": True, "id": rid, "removed_active": removed}

    async def handle_packet(self, raw: Any, addr: Any = None) -> None:
        tel = self._normalize_packet(raw)
        if tel is None:
            return
        async with self.lock:
            self._maybe_trip_rollover(tel)
            self.latest_raw = tel
            self.latest_ts = _now()
            self.last_packet_at = self.latest_ts
            self.packet_count += 1

            metric_events = self._update_metrics(tel)
            for ev in metric_events:
                # only log meaningful ones, not too spammy
                if ev.get("kind") in {"early_departure", "speeding", "hard_brake", "high_lateral_g"}:
                    self._log("metric", ev)

            # Bus-start detection + FUTÁR-style one-shot reminders (dismissible)
            self._update_bus_start_state(tel)
            self._refresh_active_reminders(tel)

            # 50% delay trigger
            delay_sec = tel.get("delay_sec")
            scheduled = float(tel.get("scheduled_runtime_sec") or 0.0)
            trigger = False
            if (
                isinstance(delay_sec, (int, float))
                and scheduled > 0
                and float(delay_sec) >= 0.5 * scheduled
                and not self.delay_50pct_triggered_for_trip
                and not self.awaiting_delay_reason
            ):
                self.delay_50pct_triggered_for_trip = True
                self.awaiting_delay_reason = True
                self.awaiting_custom_stop = False
                self.custom_stop = None
                self.delay_reason = None
                self.delay_prompt_started_at = _now()
                self.last_delay_flash_at = None
                self.pending_delay_decision = None
                trigger = True
                self._log("delay_trigger", {
                    "delay_sec": delay_sec,
                    "scheduled_runtime_sec": scheduled,
                    "ratio": float(delay_sec) / scheduled if scheduled else None,
                    "route": tel.get("route"),
                })
                self._append_dispatch_log("delay_prompt", "50%+ delay detected. Waiting for driver reason.")

        # broadcast outside lock-sensitive parts where possible
        if trigger:
            await self.broadcast("delay_reason_required", {
                "type": "delay_reason_required",
                "trip_id": self.trip_id,
                "delay_sec": tel.get("delay_sec"),
                "scheduled_runtime_sec": tel.get("scheduled_runtime_sec"),
                "question": "Késés oka?" if self.config.get("app_lang", "hu") == "hu" else "Reason for delay?",
                "options": [
                    {"id": "TRAFFIC", "label": "Forgalom" if self.config.get("app_lang", "hu") == "hu" else "Traffic"},
                    {"id": "SLOW_DRIVING", "label": "Lassú haladás" if self.config.get("app_lang", "hu") == "hu" else "Slow driving"},
                ],
            })
        await self.broadcast_snapshot()

    async def start_udp(self) -> None:
        loop = asyncio.get_running_loop()
        port = int(self.config.get("udp_port", 9876))

        engine = self

        class UDPProto(asyncio.DatagramProtocol):
            def datagram_received(self, data: bytes, addr):
                try:
                    text = data.decode("utf-8", errors="ignore").strip()
                    if not text:
                        return
                    # allow newline-delimited JSON
                    for line in text.splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            raw = json.loads(line)
                        except Exception:
                            continue
                        asyncio.create_task(engine.handle_packet(raw, addr))
                except Exception:
                    return

        transport, protocol = await loop.create_datagram_endpoint(lambda: UDPProto(), local_addr=("0.0.0.0", port))
        self.transport = transport
        self._udp_protocol = protocol
        self._log("udp_started", {"port": port})
        await self.broadcast_snapshot()

    async def stop_udp(self) -> None:
        if self.transport:
            self.transport.close()
            self.transport = None
        self._log("udp_stopped", {})

    async def tick(self) -> None:
        # periodic tasks: unanswered delay reason flash every 30s
        async with self.lock:
            should_flash = False
            if self.awaiting_delay_reason and self.delay_prompt_started_at:
                now = _now()
                last = self.last_delay_flash_at or self.delay_prompt_started_at
                if now - last >= 30:
                    self.last_delay_flash_at = now
                    should_flash = True
                    self._log("delay_reason_flash", {"trip_id": self.trip_id})
        if should_flash:
            await self.broadcast("delay_reason_flash", {
                "type": "delay_reason_flash",
                "trip_id": self.trip_id,
                "question": "Késés oka?" if self.config.get("app_lang", "hu") == "hu" else "Reason for delay?",
            })
            # also snapshot so UI state is consistent
            await self.broadcast_snapshot()

    # --------- actions used by API ---------
    def build_context_payload(self) -> Dict[str, Any]:
        tel = self.latest_raw or {}
        next_stops = tel.get("next_stops") if isinstance(tel.get("next_stops"), list) else []
        next_stops = [str(s).strip() for s in next_stops[:5] if s is not None and str(s).strip()]
        return {
            "route": tel.get("route"),
            "bus_type": tel.get("bus_type"),
            "speed_kmh": tel.get("speed_kmh"),
            "speed_limit_kmh": tel.get("speed_limit_kmh"),
            "delay_sec": tel.get("delay_sec"),
            "scheduled_runtime_sec": tel.get("scheduled_runtime_sec"),
            "tour_completion_pct": tel.get("tour_completion_pct"),
            "current_stop": tel.get("current_stop"),
            "next_stops": next_stops,
            "doors_open": tel.get("doors_open"),
            "electrics_ok": tel.get("electrics_ok"),
            "collision": tel.get("collision"),
            "in_game_time": tel.get("in_game_time"),
            "in_game_hour": tel.get("in_game_hour"),
            "ambient_temp_c": tel.get("ambient_temp_c"),
            "delay_reason": self.delay_reason,
            "metrics": self.metrics,
            "trip_id": self.trip_id,
        }

    def mark_delay_reason(self, reason: str) -> Dict[str, Any]:
        self.delay_reason = reason
        self.awaiting_delay_reason = False
        self.delay_prompt_started_at = None
        self.last_delay_flash_at = None
        self._log("delay_reason_selected", {"reason": reason, "trip_id": self.trip_id})
        return self.build_context_payload()

    def apply_delay_decision(self, decision: Dict[str, Any]) -> Dict[str, Any]:
        self.pending_delay_decision = decision
        self.last_dispatch = {
            "kind": "delay_decision",
            "ts": _now(),
            "trip_id": self.trip_id,
            **decision,
        }
        # Local stop selection only (no AI call on selection)
        status_tag = str(decision.get("status_tag") or "").upper()
        has_target = bool(str(decision.get("target_stop") or "").strip())
        self.awaiting_custom_stop = bool(decision.get("require_user_stop_choice")) or (
            bool(decision.get("cancels_route")) and not has_target and status_tag in {"RÖVIDÍTÉS", "KIÁLLÁS"}
        )
        if not self.awaiting_custom_stop:
            ts = decision.get("target_stop")
            self.custom_stop = ts if isinstance(ts, str) and ts.strip() else None
        # If route is cancelled/short-turned, show active warning so driver can resolve (and auto-grade on resolve)
        if bool(decision.get("cancels_route")) or decision.get("decision") in {"SHORT_TURN", "CANCEL_AND_WAIT"}:
            self.active_warning = {
                "kind": "delay_decision",
                "status_tag": decision.get("status_tag"),
                "directive_title": decision.get("directive_title") or decision.get("directive_text") or decision.get("decision"),
                "decision": decision.get("decision"),
                "directive": decision.get("directive") or decision.get("decision"),
                "cancels_route": bool(decision.get("cancels_route", True)),
                "action_button_label": decision.get("action_button_label") or ("Új járat" if self.config.get("app_lang", "hu") == "hu" else "New trip"),
                "message": decision.get("dispatch_message"),
                "target_stop": decision.get("target_stop"),
                "require_user_stop_choice": self.awaiting_custom_stop,
                "created_at": _now(),
                "trip_id": self.trip_id,
            }
        else:
            self.active_warning = None
        self._append_dispatch_log("delay_decision", str(decision.get("dispatch_message") or ""), {"decision": decision})
        return self.last_dispatch

    def set_custom_stop(self, stop_name: str) -> Dict[str, Any]:
        stop = (stop_name or "").strip()
        self.custom_stop = stop
        self.awaiting_custom_stop = False
        # update pending decision/active warning
        if isinstance(self.pending_delay_decision, dict):
            self.pending_delay_decision["target_stop"] = stop
            self.pending_delay_decision["require_user_stop_choice"] = False
        if isinstance(self.active_warning, dict):
            self.active_warning["target_stop"] = stop
            self.active_warning["require_user_stop_choice"] = False
        self._log("custom_stop_selected", {"target_stop": stop, "trip_id": self.trip_id})
        self._append_dispatch_log("custom_stop", f"Driver selected stop: {stop}", {"target_stop": stop})
        return {"target_stop": stop, "trip_id": self.trip_id}

    def apply_incident_decision(self, incident: Dict[str, Any], decision: Dict[str, Any]) -> Dict[str, Any]:
        self.metrics["incident_count"] = int(self.metrics.get("incident_count", 0)) + 1
        # Cleanly overwrite any previous warning/dispatch so stale prior-incident text never leaks.
        self.active_warning = None
        self.last_dispatch = None
        warning = {
            "kind": "incident",
            "incident": {
                "incident_type": incident.get("incident_type"),
                "custom_incident": incident.get("custom_incident", ""),
                "note": incident.get("note", ""),
            },
            "status_tag": decision.get("status_tag"),
            "directive_title": decision.get("directive_title") or decision.get("directive_text"),
            "directive": decision.get("directive"),
            "directive_text": decision.get("directive_text") or decision.get("directive_title"),
            "cancels_route": bool(decision.get("cancels_route")),
            "action_button_label": decision.get("action_button_label") or ("Végrehajtva" if self.config.get("app_lang", "hu") == "hu" else "Acknowledge"),
            "message": decision.get("dispatch_message"),
            "created_at": _now(),
            "trip_id": self.trip_id,
        }
        self.active_warning = warning
        self.last_dispatch = {
            "kind": "incident_directive",
            "ts": _now(),
            "trip_id": self.trip_id,
            **decision,
        }
        self._log("incident_reported", {"incident": incident, "decision": decision, "trip_id": self.trip_id})
        self._append_dispatch_log("incident", str(decision.get("dispatch_message") or ""), {"directive": decision.get("directive"), "status_tag": decision.get("status_tag")})
        return warning

    def resolve_warning(self) -> Dict[str, Any]:
        warning = self.active_warning
        self._log("warning_resolved", {"warning": warning, "trip_id": self.trip_id})
        resolved = {
            "resolved": True,
            "warning": warning,
            "trip_id": self.trip_id,
            "cancels_route": bool((warning or {}).get("cancels_route")) or ((warning or {}).get("decision") in {"SHORT_TURN", "CANCEL_AND_WAIT"}),
        }
        # clear active warning; trip may be reset by caller when grading happens
        self.active_warning = None
        self.awaiting_custom_stop = False
        return resolved

    def trip_summary(self) -> Dict[str, Any]:
        tel = self.latest_raw or {}
        return {
            "trip_id": self.trip_id,
            "started_at": self.trip_started_at,
            "route": tel.get("route"),
            "bus_type": tel.get("bus_type"),
            "delay_sec": tel.get("delay_sec"),
            "scheduled_runtime_sec": tel.get("scheduled_runtime_sec"),
            "tour_completion_pct": tel.get("tour_completion_pct"),
            "delay_reason": self.delay_reason,
            "custom_stop": self.custom_stop,
            "metrics": dict(self.metrics),
            "active_warning": self.active_warning,
            "last_dispatch": self.last_dispatch,
        }

    def mark_trip_graded(self) -> None:
        # After grading (manual or auto on cancel), start a fresh trip state.
        self.reset_trip(new_route=_safe_str((self.latest_raw or {}).get("route")), bus_type=_safe_str((self.latest_raw or {}).get("bus_type")), reason="graded")
