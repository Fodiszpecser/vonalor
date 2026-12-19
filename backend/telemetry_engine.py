from __future__ import annotations

import asyncio
import json
import math
import re
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set

EngineLog = Callable[[str, Dict[str, Any]], None]
EngineBroadcast = Callable[[Dict[str, Any]], Awaitable[None]]

CONTEXT_FIELDS: tuple[str, ...] = (
    "route",
    "bus_type",
    "in_game_time",
    "delay_sec",
    "scheduled_runtime_sec",
    "tour_completion_pct",
    "current_stop",
)

# Events written to the local DB but not shown as driver-facing messages.
INTERNAL_LOG_TYPES: Set[str] = {
    "bus_start_detected", "reminder_dismissed", "udp_started", "udp_stopped",
    "server_started", "config_updated", "profile_reset", "trip_reset",
    "trip_rollover", "delay_reason_flash", "custom_stop_selected",
    "shift_completed",
}

# Shift history persistence
SHIFT_HISTORY_PATH = Path(__file__).parent.parent / "data" / "shift_history.json"
MAX_SHIFT_HISTORY = 20


def now() -> float:
    return time.time()


def to_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def to_int(value: Any) -> Optional[int]:
    number = to_float(value)
    return None if number is None else int(number)


def safe_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "" if isinstance(value, float) and not math.isfinite(value) else str(value)
    return ""


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def format_delay(seconds: Optional[float]) -> str:
    if seconds is None:
        return "--:--"
    sign = "+" if seconds >= 0 else "-"
    total = int(abs(round(seconds)))
    return f"{sign}{total // 60:02d}:{total % 60:02d}"


def first_live(source: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = source.get(key)
        if value is not None and (not isinstance(value, str) or value.strip()):
            return value
    return None


def clone(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): clone(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clone(v) for v in value]
    return value


class DatagramProtocol(asyncio.DatagramProtocol):
    def __init__(self, handler: Callable[[bytes, Any], Awaitable[None]]) -> None:
        self.handler = handler

    def datagram_received(self, data: bytes, addr: Any) -> None:
        asyncio.create_task(self.handler(data, addr))

    def error_received(self, exc: Exception) -> None:
        print(f"[telemetry] UDP error: {exc}")


class TelemetryEngine:
    """Owns UDP telemetry, trip context, warnings, dispatch gates, and reminders."""

    def __init__(
        self,
        config: Dict[str, Any],
        on_broadcast: Optional[EngineBroadcast] = None,
        on_log: Optional[EngineLog] = None,
    ) -> None:
        self.config = dict(config or {})
        self.on_broadcast = on_broadcast
        self.on_log = on_log
        self.transport: Optional[asyncio.DatagramTransport] = None
        self._protocol: Optional[DatagramProtocol] = None
        self._futar_transport: Optional[asyncio.DatagramTransport] = None
        self.lock = asyncio.Lock()

        self.latest_raw: Dict[str, Any] = {}
        self.latest_ts: Optional[float] = None
        self.packet_count = 0
        self.last_packet_at: Optional[float] = None
        self.latest_raw_packet: Dict[str, Any] = {}
        self.latest_debug_probe: Dict[str, Any] = {}
        self._telemetry_context: Dict[str, Any] = {}
        self._debug_seen = False

        self._metric_samples = 0
        self._metric_max_delay: Optional[float] = None
        self._metric_min_delay: Optional[float] = None
        self._metric_max_speed = 0.0
        self._metric_hard_brake = 0
        self._metric_hard_accel = 0
        self._metric_high_g = 0
        self._metric_early = 0
        self._metric_dispatch_miss = 0
        self._metric_incidents = 0

        # Dispatch compliance tracking
        self._dispatch_compliance: Dict[str, Any] = {}  # Tracks active directive compliance
        # Track action_acknowledged for RÖVIDÍTÉS
        self._dispatch_action_acknowledged = False
        # Tiered delay gates state
        self._delay_gate_tier1_active = False  # Tier 1: subtle warning (|delay| >= 180s)
        self._delay_gate_tier2_armed = True   # Tier 2: AI gate armed (re-arms on recovery)
        self._delay_gate_tier2_fired = False  # Tier 2 fired for current trip (reset only in reset_trip)
        self._delay_gate_last_fired_trip = None  # Track which trip Tier 2 fired on

        self.trip_id = uuid.uuid4().hex[:10]
        self.trip_started_at = now()
        self.trip_active = True
        self.trip_ended = False
        self._fresh_trip_pending = True
        self._last_route = ""
        self._last_bus_type = ""
        self._warned_half = False
        self._graded = False
        self.bus_started = False
        self._bus_start_cycle = 0
        self._last_bus_start_ts: Optional[float] = None

        self.awaiting_delay_reason = False
        self.delay_reason: Optional[str] = None
        self.pending_delay_decision: Optional[Dict[str, Any]] = None
        self.last_dispatch: Optional[Dict[str, Any]] = None
        self.active_warning: Optional[Dict[str, Any]] = None
        self.active_reminders: List[Dict[str, Any]] = []
        self.dismissed_reminder_ids: Set[str] = set()
        self.emitted_reminder_ids: Set[str] = set()
        self._last_reminder_flash = 0.0

        # ============================================================
        # NEW: Pause Freeze & Terminus Auto-Prompt state
        # ============================================================
        self.sim_paused: bool = False
        self._last_in_game_time: Optional[str] = None
        self._last_progress_ts: Optional[float] = None
        self._terminus_ready: bool = False
        self._terminus_ready_dismissed: bool = False  # Track if dismissed for this trip
        self._door_open_moving_count: int = 0
        self._door_open_moving_last: Optional[str] = None  # Track debouncing
        self._short_stop_count: int = 0
        self._current_stop_dwell_start: Optional[float] = None
        self._last_current_stop: Optional[str] = None
        self._stop_dwell_doors_open: bool = False

        # ============================================================
        # NEW: Passenger Comfort / G-Force Envelope
        # ============================================================
        self._comfort_score: float = 100.0
        self._standing_comfort_penalties: int = 0
        self._last_comfort_event_ts: Optional[float] = None  # Debouncing cooldown

        # ============================================================
        # NEW: Speed-Limit Delta & Zone Awareness
        # ============================================================
        self._max_overspeed_kmh: float = 0.0
        self._overspeed_duration_sec: float = 0.0
        self._speeding_count: int = 0
        self._in_overspeed: bool = False
        self._overspeed_start_ts: Optional[float] = None
        self._last_packet_ts: Optional[float] = None  # For packet gap tracking

        # ============================================================
        # NEW: Signal / Bridge Watchdog & Packet-Loss Counter
        # ============================================================
        self._dropped_or_stale_gaps: int = 0
        self._last_packet_gap_start: Optional[float] = None

        # ============================================================
        # NEW: Incident Cooldown / Duplicate-Spam Guard
        # ============================================================
        self._last_incident_signature: Optional[str] = None  # (type|custom|note)
        self._last_incident_ts: Optional[float] = None

    # ------------------------------------------------------------------ logging
    def _log(self, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        data = dict(payload or {})
        tel = self.latest_raw or {}
        game_time = tel.get("in_game_time")
        if isinstance(game_time, str) and game_time.strip():
            data.setdefault("game_time", game_time.strip())
        data.setdefault("trip_id", self.trip_id)
        if self.on_log:
            try:
                self.on_log(event_type, data)
            except Exception as exc:
                print(f"[telemetry] log callback failed: {exc}")

    async def broadcast(self, event_type: str, payload: Dict[str, Any] = None) -> None:
        """Support both calling conventions:
        - broadcast({"type": "snapshot", ...}) - single message dict
        - broadcast("grade_result", {...}) - event_type + payload
        """
        if self.on_broadcast:
            if isinstance(event_type, dict) and payload is None:
                # Single message dict
                msg = clone(event_type)
            else:
                # event_type + payload
                msg = {"type": event_type, "payload": payload or {}, "ts": time.time()}
                if payload:
                    msg.update(payload)
            await self.on_broadcast(msg)

    async def broadcast_snapshot(self) -> None:
        await self.broadcast({"type": "snapshot", **self.get_snapshot()})

    # -------------------------------------------------------------- UDP socket
    async def start_udp(self) -> None:
        port = to_int(self.config.get("udp_port")) or 9876
        loop = asyncio.get_running_loop()
        self._protocol = DatagramProtocol(self._handle_datagram)
        self.transport, _ = await loop.create_datagram_endpoint(
            lambda: self._protocol, local_addr=("0.0.0.0", port)
        )
        self._log("udp_started", {"port": port, "ui_visible": False})

    async def stop_udp(self) -> None:
        if self.transport is not None:
            self.transport.close()
            self.transport = None
            self._protocol = None
            if self._futar_transport is not None:
                self._futar_transport.close()
                self._futar_transport = None
            self._log("udp_stopped", {"ui_visible": False})

    # ----------------------------------------------------------- FUTÁR commands
    async def _ensure_futar_transport(self) -> None:
        """Ensure we have a UDP transport for FUTÁR commands."""
        if self._futar_transport is None:
            try:
                loop = asyncio.get_running_loop()
                self._futar_transport, _ = await loop.create_datagram_endpoint(
                    lambda: asyncio.DatagramProtocol(), local_addr=("0.0.0.0", 0)
                )
            except Exception as exc:
                print(f"[telemetry] failed to create FUTÁR transport: {exc}")
                self._futar_transport = None

    async def _send_futar_command(self, cmd_type: str, payload: Dict[str, Any]) -> None:
        """Send command to OMSI plugin on port 9877 for FUTÁR display."""
        await self._ensure_futar_transport()
        if self._futar_transport is None:
            print(f"[telemetry] FUTÁR transport not available, cannot send {cmd_type}")
            return
        try:
            msg = json.dumps({"type": cmd_type, "payload": payload}, ensure_ascii=False).encode("utf-8")
            self._futar_transport.sendto(msg, ("127.0.0.1", 9877))
            print(f"[telemetry] FUTÁR command sent: {cmd_type} -> {payload}")
        except Exception as exc:
            print(f"[telemetry] failed to send FUTÁR command: {exc}")
            self._futar_transport = None  # Force recreate next time

    async def send_incident_alert(self, incident_type: str, note: str = "", duration: float = 10.0) -> None:
        await self._send_futar_command("incident_alert", {
            "incident_type": incident_type,
            "note": note,
            "duration": duration,
        })

    async def send_delay_alert(self, delay_sec: float, reason: str = "", duration: float = 8.0) -> None:
        await self._send_futar_command("delay_alert", {
            "delay_sec": delay_sec,
            "reason": reason,
            "duration": duration,
        })

    async def send_grade_alert(self, score: int, rating: str = "", duration: float = 10.0) -> None:
        await self._send_futar_command("grade_alert", {
            "score": score,
            "rating": rating,
            "duration": duration,
        })

    async def send_custom_message(self, text: str, text2: str = "", duration: float = 8.0) -> None:
        await self._send_futar_command("futar_message", {
            "text": text,
            "text2": text2,
            "duration": duration,
        })

    async def send_futar_clear(self) -> None:
        await self._send_futar_command("clear", {})

    async def send_futar_restore(self) -> None:
        await self._send_futar_command("restore", {})

    def update_config(self, config: Dict[str, Any]) -> None:
        self.config = dict(config or {})

    async def _handle_datagram(self, data: bytes, addr: Any) -> None:
        # Handle empty or oversized packets
        if not data:
            return
        if len(data) > 65536:
            print(f"[telemetry] oversized UDP packet from {addr}: {len(data)} bytes")
            return
        try:
            text = data.decode("utf-8", errors="replace")
            if not text.strip():
                return
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            print(f"[telemetry] invalid JSON from {addr}: {exc}")
            return
        except Exception as exc:
            print(f"[telemetry] decode error from {addr}: {exc}")
            return
        if not isinstance(payload, dict):
            print(f"[telemetry] non-dict payload from {addr}: {type(payload).__name__}")
            return
        await self.handle_packet(payload, addr)

    # ------------------------------------------------------------ normalization
    def _normalize(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        data = clone(raw)
        tel: Dict[str, Any] = {}

        tel["route"] = safe_text(first_live(data, "route", "line", "viszonylat"))
        tel["bus_type"] = safe_text(first_live(data, "bus_type", "busType", "bus", "vehicle"))
        tel["current_stop"] = safe_text(first_live(data, "current_stop", "stop", "next_stop", "next_stop_name")) or None

        raw_time = first_live(data, "in_game_time", "game_time", "clock_time", "time")
        if isinstance(raw_time, (int, float)) and not isinstance(raw_time, bool):
            tel["in_game_time"] = format_clock_value(raw_time)
        elif isinstance(raw_time, str) and raw_time.strip():
            parsed = parse_clock(raw_time)
            tel["in_game_time"] = parsed if parsed else None
        else:
            hour = to_int(data.get("in_game_hour"))
            minute = to_int(data.get("in_game_minute"))
            second = to_int(data.get("in_game_second"))
            if hour is not None and minute is not None and second is not None:
                tel["in_game_time"] = f"{hour % 24:02d}:{minute % 60:02d}:{second % 60:02d}"
            else:
                tel["in_game_time"] = None
        if tel["in_game_time"] is not None:
            parts = tel["in_game_time"].split(":")
            tel["in_game_hour"] = int(parts[0])
            tel["in_game_minute"] = int(parts[1])
            tel["in_game_second"] = int(parts[2]) if len(parts) > 2 else 0
        else:
            tel["in_game_hour"] = None
            tel["in_game_minute"] = None
            tel["in_game_second"] = None

        tel["delay_sec"] = to_float(first_live(
            data, "delay_sec", "delay", "delaySeconds", "delay_seconds", "kedes"
        ))

        runtime = to_float(first_live(
            data, "scheduled_runtime_sec", "runtime_sec", "scheduled_runtime", "menetido_sec"
        ))
        if runtime is None:
            arrival = to_float(first_live(data, "arrival", "arrival_time", "scheduled_arrival"))
            elapsed = to_float(first_live(data, "elapsed_runtime_sec", "elapsed_sec"))
            if arrival is not None and elapsed is not None:
                runtime = arrival - elapsed
            elif (arrival is not None and elapsed is None
                  and tel["in_game_hour"] is not None and tel["in_game_minute"] is not None):
                clock = tel["in_game_hour"] * 3600 + tel["in_game_minute"] * 60 + tel.get("in_game_second", 0)
                runtime = arrival - clock
        tel["scheduled_runtime_sec"] = runtime if runtime is not None and runtime > 0 else None

        progress = to_float(first_live(
            data, "tour_completion_pct", "progress_pct", "progress", "completion_pct", "haladas"
        ))
        if progress is None:
            stop_no = to_float(first_live(data, "next_stop_number", "stop_number"))
            stop_count = to_float(first_live(data, "stop_count", "stops_count", "number_of_stops"))
            if stop_no is not None and stop_count is not None and stop_count > 1:
                progress = clamp((stop_no - 1) / (stop_count - 1) * 100.0, 0.0, 100.0)
        if progress is not None:
            progress = clamp(progress, 0.0, 100.0)
        tel["tour_completion_pct"] = progress

        tel["speed_kmh"] = to_float(first_live(data, "speed_kmh", "speed", "sebesseg")) or 0.0
        tel["accel_ms2"] = to_float(first_live(data, "accel_ms2", "acceleration", "accel"))
        tel["lateral_g"] = to_float(first_live(data, "lateral_g", "lateral_accel_g"))
        tel["speed_limit_kmh"] = to_float(first_live(data, "speed_limit_kmh", "speed_limit", "limit_kmh"))
        tel["ambient_temp_c"] = to_float(first_live(data, "ambient_temp_c", "ambient_temp", "temperature", "temp_c", "outside_temp"))

        stops = first_live(data, "next_stops", "stops", "following_stops")
        tel["next_stops"] = [
            {"name": safe_text(stop) or "Ismeretlen"}
            for stop in stops
        ] if isinstance(stops, (list, tuple)) else []

        tel["timestamp_unix"] = to_float(data.get("timestamp_unix")) or now()
        tel["source"] = safe_text(data.get("source")) or "plugin"

        probe = data.get("debug_probe")
        if isinstance(probe, dict):
            tel["debug_probe"] = clone(probe)
        return tel

    # ------------------------------------------------------------- trip context
    def _clear_context(self) -> None:
        self._telemetry_context = {}

    def _capture_context(self, tel: Dict[str, Any]) -> None:
        for key in CONTEXT_FIELDS:
            value = tel.get(key)
            if value is not None and (not isinstance(value, str) or value.strip()):
                self._telemetry_context[key] = clone(value)

    def _apply_context(self, tel: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(tel)
        for key in CONTEXT_FIELDS:
            value = merged.get(key)
            if value is None or (isinstance(value, str) and not value.strip()):
                if key in self._telemetry_context:
                    merged[key] = clone(self._telemetry_context[key])
        return merged

    def reset_trip(
        self,
        new_route: str = "",
        bus_type: str = "",
        reason: str = "manual",
    ) -> None:
        route = safe_text(new_route)
        bus = safe_text(bus_type)
        self.trip_id = uuid.uuid4().hex[:10]
        self.trip_started_at = now()
        self.trip_active = True
        self.trip_ended = False
        self._fresh_trip_pending = True
        self._graded = False
        self._warned_half = False
        self.awaiting_delay_reason = False
        self.delay_reason = None
        self.pending_delay_decision = None
        self.last_dispatch = None
        self.active_warning = None
        self.active_reminders = []
        self.dismissed_reminder_ids.clear()
        self.emitted_reminder_ids.clear()
        self._last_route = route
        self._last_bus_type = bus
        self._clear_context()
        self._metric_samples = 0
        self._metric_max_delay = None
        self._metric_min_delay = None
        self._metric_max_speed = 0.0
        self._metric_hard_brake = 0
        self._metric_hard_accel = 0
        self._metric_high_g = 0
        self._metric_early = 0
        self._metric_dispatch_miss = 0
        self._metric_incidents = 0
        # Reset dispatch compliance tracking
        self._dispatch_compliance = {}
        # Reset action_acknowledged for RÖVIDÍTÉS
        self._dispatch_action_acknowledged = False
        # Reset tiered delay gates (Tier 2 re-arms on new trip)
        self._delay_gate_tier1_active = False
        self._delay_gate_tier2_armed = True
        self._delay_gate_tier2_fired = False
        self._delay_gate_last_fired_trip = None

        # ============================================================
        # NEW: Passenger Comfort / G-Force Envelope
        # ============================================================
        self._comfort_score = 100.0
        self._standing_comfort_penalties = 0
        self._last_comfort_event_ts = None

        # ============================================================
        # NEW: Speed-Limit Delta & Zone Awareness
        # ============================================================
        self._max_overspeed_kmh = 0.0
        self._overspeed_duration_sec = 0.0
        self._speeding_count = 0
        self._in_overspeed = False
        self._overspeed_start_ts = None
        self._last_packet_ts = None

        # ============================================================
        # NEW: Signal / Bridge Watchdog & Packet-Loss Counter
        # ============================================================
        self._dropped_or_stale_gaps = 0
        self._last_packet_gap_start = None

        # ============================================================
        # NEW: Incident Cooldown / Duplicate-Spam Guard
        # ============================================================
        self._last_incident_signature = None
        self._last_incident_ts = None

        self._log("trip_reset", {"reason": reason, "route": route, "bus_type": bus, "ui_visible": False})

    def end_trip(self, reason: str = "manual") -> None:
        self.trip_ended = True
        self.trip_active = False
        self._fresh_trip_pending = True
        self._clear_context()
        self._log("trip_reset", {"reason": reason, "ui_visible": False})
        # Persist shift history
        self._save_shift_history()

    def _save_shift_history(self) -> None:
        """Persist the completed shift to data/shift_history.json (max 20 entries)."""
        try:
            tel = self.latest_raw or {}
            # Only save if trip was active
            if not self.trip_started_at:
                return

            shift_entry = {
                "trip_id": self.trip_id,
                "ended_at": now(),
                "route": safe_text(tel.get("route")),
                "bus_type": safe_text(tel.get("bus_type")),
                "final_score": None,  # Filled in when grading happens
                "max_delay_sec": self._metric_max_delay,
                "min_delay_sec": self._metric_min_delay,
                "hard_brake_count": self._metric_hard_brake,
                "dispatch_compliance_miss_count": self._metric_dispatch_miss,
                "incident_count": self._metric_incidents,
            }

            # Load existing history
            history: List[Dict[str, Any]] = []
            if SHIFT_HISTORY_PATH.exists():
                try:
                    with SHIFT_HISTORY_PATH.open("r", encoding="utf-8") as f:
                        history = json.load(f)
                        if isinstance(history, list):
                            history = history
                except Exception:
                    history = []

            # Add new entry at the beginning (newest first)
            history.insert(0, shift_entry)

            # Cap at MAX_SHIFT_HISTORY
            if len(history) > MAX_SHIFT_HISTORY:
                history = history[:MAX_SHIFT_HISTORY]

            # Atomic write
            SHIFT_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = SHIFT_HISTORY_PATH.with_suffix(".tmp")
            with tmp_path.open("w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
            tmp_path.replace(SHIFT_HISTORY_PATH)

            self._log("shift_saved", {"trip_id": self.trip_id, "count": len(history)})
        except Exception as exc:
            print(f"[telemetry] failed to save shift history: {exc}")

    def _detect_rollover(self, tel: Dict[str, Any]) -> None:
        route = safe_text(tel.get("route"))
        if not route or not self._last_route:
            return
        if route != self._last_route:
            self._log(
                "trip_rollover",
                {"from_route": self._last_route, "to_route": route, "ui_visible": False},
            )
            self.reset_trip(route, safe_text(tel.get("bus_type")), reason="route_change")
        if safe_text(tel.get("bus_type")):
            self._last_bus_type = safe_text(tel["bus_type"])

    # -------------------------------------------------------------- bus cycle
    def _bus_is_active(self, tel: Dict[str, Any]) -> bool:
        speed = to_float(tel.get("speed_kmh")) or 0.0
        return speed > 1.0

    def _update_bus_start(self, tel: Dict[str, Any]) -> bool:
        active = self._bus_is_active(tel)
        if active and not self.bus_started:
            self.bus_started = True
            self._bus_start_cycle += 1
            self._last_bus_start_ts = now()
            self.dismissed_reminder_ids.clear()
            self.emitted_reminder_ids.clear()
            self._log(
                "bus_start_detected",
                {"cycle": self._bus_start_cycle, "route": tel.get("route"), "ui_visible": False},
            )
            return True
        if not active:
            self.bus_started = False
        return False

    # --------------------------------------------------------------- reminders
    def _reminder_defs(self) -> List[Dict[str, Any]]:
        return [
            {"id": "door_check", "text_hu": "Ellenőrizd az ajtókat.", "text_en": "Check the doors."},
            {"id": "ticket_check", "text_hu": "Ellenőrizd a jegykiadót.", "text_en": "Check the ticket machine."},
            {"id": "schedule_check", "text_hu": "Ellenőrizd a menetrendet.", "text_en": "Check the timetable."},
        ]

    def _refresh_reminders(self, tel: Dict[str, Any]) -> None:
        active: List[Dict[str, Any]] = []
        progress = to_float(tel.get("tour_completion_pct"))
        for reminder in self._reminder_defs():
            if reminder["id"] in self.dismissed_reminder_ids:
                continue
            if reminder["id"] in self.emitted_reminder_ids and reminder["id"] not in self.active_reminders:
                continue
            self.emitted_reminder_ids.add(reminder["id"])
            lang = "en" if str(self.config.get("app_lang") or "hu").lower() == "en" else "hu"
            active.append({
                "id": reminder["id"],
                "text": reminder["text_en"] if lang == "en" else reminder["text_hu"],
                "route": tel.get("route"),
            })
        self.active_reminders = active

    def dismiss_reminder(self, reminder_id: str) -> Dict[str, Any]:
        rid = safe_text(reminder_id)
        if not rid:
            return {"ok": False, "dismissed": False, "reason": "missing_id"}
        self.dismissed_reminder_ids.add(rid)
        before = len(self.active_reminders)
        self.active_reminders = [r for r in self.active_reminders if r.get("id") != rid]
        removed = before != len(self.active_reminders)
        self._log("reminder_dismissed", {"id": rid, "removed": removed, "ui_visible": False})
        return {"ok": True, "dismissed": True, "id": rid, "removed_active": removed}

    # ----------------------------------------------------------------- gates
    def select_delay_reason(self, reason: str) -> Dict[str, Any]:
        if not self.awaiting_delay_reason or self.trip_ended:
            return {"ok": False, "reason": "no_pending_gate", "waiting": False}
        clean = safe_text(reason).upper()
        if clean not in {"TRAFFIC", "SLOW_DRIVING"}:
            return {"ok": False, "reason": "invalid_reason", "waiting": self.awaiting_delay_reason}
        self.delay_reason = clean
        self.awaiting_delay_reason = False
        self._log("delay_reason_flash", {"reason": clean, "ui_visible": False})
        return {"ok": True, "reason": clean, "waiting": False}

    def mark_delay_reason(self, reason: str) -> Dict[str, Any]:
        """Alias for select_delay_reason for API compatibility."""
        return self.select_delay_reason(reason)

    def apply_delay_decision(self, decision: Dict[str, Any]) -> None:
        """Apply the delay decision from AI."""
        self.pending_delay_decision = dict(decision or {})
        self.last_dispatch = dict(decision or {})
        self.awaiting_delay_reason = False
        self.delay_reason = None

    def set_dispatch_decision(self, decision: Dict[str, Any]) -> None:
        self.pending_delay_decision = dict(decision or {})
        self.last_dispatch = dict(decision or {})
        self.active_warning = None

    def set_warning(self, warning: Dict[str, Any]) -> None:
        self.active_warning = dict(warning or {})

    def apply_incident_decision(self, incident: Dict[str, Any], decision: Dict[str, Any]) -> Dict[str, Any]:
        """Apply AI incident decision as an active warning."""
        warning = {
            "status_tag": decision.get("status_tag"),
            "severity": decision.get("severity"),
            "directive_title": decision.get("directive_title"),
            "cancels_route": decision.get("cancels_route"),
            "target_stop": decision.get("target_stop"),
            "require_user_stop_choice": decision.get("require_user_stop_choice"),
            "action_button_label": decision.get("action_button_label"),
            "requires_follow_up": decision.get("requires_follow_up"),
            "follow_up_hint": decision.get("follow_up_hint"),
            "dispatch_message": decision.get("dispatch_message"),
            "message": decision.get("dispatch_message"),
            "decision": decision.get("decision"),
            "directive": decision.get("directive"),
            "directive_text": decision.get("directive_title"),
            "saveable": decision.get("saveable"),
            "fallback_used": decision.get("fallback_used"),
            "fallback_reason": decision.get("fallback_reason"),
            "incident_type": incident.get("incident_type"),
            "incident_note": incident.get("note") or incident.get("custom_incident"),
        }
        self.active_warning = warning
        self.set_incident(incident)
        self._log("incident_decision_applied", {"incident": incident, "decision": decision})
        return warning

    def resolve_warning(self, action: str = "") -> Dict[str, Any]:
        warning = self.active_warning
        if not warning:
            return {"ok": False, "reason": "no_warning"}
        self.active_warning = None
        self._log("warning_resolved", {"action": safe_text(action), "warning": warning})
        return {"ok": True, "warning": warning}

    def set_custom_stop(self, stop: str) -> Dict[str, Any]:
        clean = safe_text(stop)
        if not clean:
            raise ValueError("empty_stop")
        if not (self.pending_delay_decision or {}).get("require_user_stop_choice"):
            return {"ok": False, "reason": "no_custom_stop_gate"}
        decision = dict(self.pending_delay_decision or {})
        decision["require_user_stop_choice"] = False
        decision["selected_custom_stop"] = clean
        self.pending_delay_decision = decision
        self.last_dispatch = decision
        self._log("custom_stop_selected", {"stop": clean, "ui_visible": False})
        return {"ok": True, "stop": clean}

    def mark_trip_graded(self) -> None:
        self._graded = True
        self._log("trip_graded", {"trip_id": self.trip_id})

    def set_incident(self, incident: Dict[str, Any]) -> None:
        self._metric_incidents += 1
        self._log("incident_reported", {"incident": clone(incident)})

    def check_incident_cooldown(self, incident_type: str, custom_incident: str = "", note: str = "") -> Dict[str, Any]:
        """
        Check if the incident signature is on cooldown (15s).
        Returns dict with 'allowed' (bool), 'retry_after_sec' (float), 'cooldown' (bool).
        """
        # Build incident signature (all lowercase for case-insensitive matching)
        custom = (custom_incident or "").strip().lower()
        note_clean = (note or "").strip().lower()
        incident_type_lower = (incident_type or "").strip().lower()
        signature = f"{incident_type_lower}|{custom}|{note_clean}"
        current_ts = now()

        # If force bypass is requested (signature will be different), we don't check cooldown
        # This is handled by the caller passing force=true or different custom/note

        if self._last_incident_signature == signature and self._last_incident_ts is not None:
            elapsed = current_ts - self._last_incident_ts
            if elapsed < 15.0:
                retry_after = 15.0 - elapsed
                self._log("incident_cooldown_triggered", {
                    "signature": signature,
                    "elapsed_sec": round(elapsed, 1),
                    "retry_after_sec": round(retry_after, 1),
                    "ui_visible": True
                })
                return {
                    "allowed": False,
                    "cooldown": True,
                    "retry_after_sec": round(retry_after, 1),
                    "signature": signature,
                }

        # Update last incident signature and timestamp
        self._last_incident_signature = signature
        self._last_incident_ts = current_ts
        return {"allowed": True, "cooldown": False}

    def trip_summary(self) -> Dict[str, Any]:
        tel = self.latest_raw or {}
        return {
            "trip_id": self.trip_id,
            "active": self.trip_active,
            "route": tel.get("route"),
            "bus_type": tel.get("bus_type"),
            "in_game_time": tel.get("in_game_time"),
            "delay_sec": tel.get("delay_sec"),
            "scheduled_runtime_sec": tel.get("scheduled_runtime_sec"),
            "tour_completion_pct": tel.get("tour_completion_pct"),
            "current_stop": tel.get("current_stop"),
            "next_stops": clone(tel.get("next_stops") or []),
            "delay_reason": self.delay_reason,
        }

    @property
    def metrics(self) -> Dict[str, Any]:
        return {
            "samples": self._metric_samples,
            "hard_brake_count": self._metric_hard_brake,
            "hard_accel_count": self._metric_hard_accel,
            "high_lateral_g_count": self._metric_high_g,
            "speeding_count": self._speeding_count,
            "early_departure_count": self._metric_early,
            "max_speed_kmh": round(self._metric_max_speed, 2),
            "max_delay_sec": self._metric_max_delay,
            "min_delay_sec": self._metric_min_delay,
            "dispatch_compliance_miss_count": self._metric_dispatch_miss,
            "incident_count": self._metric_incidents,
            "door_open_moving_count": self._door_open_moving_count,
            "short_stop_count": self._short_stop_count,
            # NEW: Passenger Comfort / G-Force Envelope
            "comfort_score": round(self._comfort_score, 1),
            "standing_comfort_penalties": self._standing_comfort_penalties,
            # NEW: Speed-Limit Delta & Zone Awareness
            "max_overspeed_kmh": round(self._max_overspeed_kmh, 1),
            "overspeed_duration_sec": round(self._overspeed_duration_sec, 1),
            # NEW: Signal / Bridge Watchdog
            "dropped_or_stale_gaps": self._dropped_or_stale_gaps,
        }

    def _update_metrics(self, tel: Dict[str, Any]) -> None:
        # Skip metrics update when sim is paused (prevents false metrics during pause)
        if self.sim_paused:
            return

        self._metric_samples += 1
        delay = to_float(tel.get("delay_sec"))
        if delay is not None:
            self._metric_max_delay = delay if self._metric_max_delay is None else max(self._metric_max_delay, delay)
            self._metric_min_delay = delay if self._metric_min_delay is None else min(self._metric_min_delay, delay)
            threshold = to_float(self.config.get("thresholds", {}).get("early_threshold_sec"))
            if threshold is not None and delay < threshold:
                self._metric_early += 1
        speed = to_float(tel.get("speed_kmh")) or 0.0
        self._metric_max_speed = max(self._metric_max_speed, speed)
        accel = to_float(tel.get("accel_ms2"))
        hard_brake = to_float(self.config.get("thresholds", {}).get("hard_brake_mps2"))
        hard_accel = to_float(self.config.get("thresholds", {}).get("hard_accel_mps2"))
        if accel is not None and hard_brake is not None and accel < hard_brake:
            self._metric_hard_brake += 1
        if accel is not None and hard_accel is not None and accel > hard_accel:
            self._metric_hard_accel += 1
        lateral = to_float(tel.get("lateral_g"))
        high_g = to_float(self.config.get("thresholds", {}).get("high_lateral_g"))
        if lateral is not None and high_g is not None and abs(lateral) > high_g:
            self._metric_high_g += 1

        # ============================================================
        # NEW: Door-Interlock & Short-Stop Tracking
        # ============================================================
        speed = to_float(tel.get("speed_kmh")) or 0.0
        doors_open = tel.get("doors_open")
        current_stop = safe_text(tel.get("current_stop"))

        # Door-open-moving: increment (debounced per open-door cycle)
        # when doors_open == true and speed_kmh > 3.0
        if doors_open is True and speed > 3.0:
            if self._door_open_moving_last != "open":
                self._door_open_moving_count += 1
                self._door_open_moving_last = "open"
                self._log("door_open_moving", {"speed_kmh": speed, "count": self._door_open_moving_count, "ui_visible": False})
        elif doors_open is not True:
            self._door_open_moving_last = None

        # Short-stop tracking: track dwell at current_stop
        # Count skipped/rushed stop if current_stop changes after < 3.0s dwell
        # WITHOUT doors_open ever becoming true during that stop window
        if current_stop is not None and current_stop != self._last_current_stop:
            # Stop changed - check if previous stop was short/rushed
            if self._current_stop_dwell_start is not None:
                dwell = now() - self._current_stop_dwell_start
                if dwell < 3.0 and not self._stop_dwell_doors_open:
                    self._short_stop_count += 1
                    self._log("short_stop_detected", {
                        "stop": self._last_current_stop,
                        "dwell_sec": round(dwell, 1),
                        "count": self._short_stop_count,
                        "ui_visible": False
                    })
            # Start tracking new stop
            self._current_stop_dwell_start = now()
            self._last_current_stop = current_stop
            self._stop_dwell_doors_open = False
        elif current_stop is not None and current_stop == self._last_current_stop:
            # Same stop - track if doors opened during dwell
            if doors_open is True:
                self._stop_dwell_doors_open = True

        # Reset dwell tracking if current_stop becomes None (between stops)
        elif current_stop is None and self._last_current_stop is not None:
            self._current_stop_dwell_start = None
            self._last_current_stop = None
            self._stop_dwell_doors_open = False

        # ============================================================
        # NEW: Passenger Comfort / G-Force Envelope
        # ============================================================
        # Ignore when sim_paused, speed < 5 km/h, or collision
        collision = tel.get("collision")
        # Compute conditions locally (same logic as get_snapshot)
        ambient_temp_c = to_float(tel.get("ambient_temp_c"))
        in_game_hour = tel.get("in_game_hour")
        is_night = in_game_hour is not None and (in_game_hour >= 21 or in_game_hour < 5)
        is_freezing = ambient_temp_c is not None and ambient_temp_c <= 2.0
        if not self.sim_paused and speed >= 5.0 and not collision:
            current_ts = now()
            # Debounce: min 1.5s between comfort events
            if self._last_comfort_event_ts is None or (current_ts - self._last_comfort_event_ts) >= 1.5:
                penalty = 0.0
                # Adjust braking thresholds for freezing conditions
                hard_brake_threshold_severe = -3.2 if not is_freezing else -3.5
                hard_brake_threshold_moderate = -2.5 if not is_freezing else -2.8
                if accel is not None:
                    if accel < hard_brake_threshold_severe:
                        penalty = 3.5
                    elif accel < hard_brake_threshold_moderate:
                        penalty = 2.0
                    elif accel > 2.2:
                        penalty = 1.5
                if lateral is not None and abs(lateral) > 0.35:
                    penalty = max(penalty, 2.0)
                if penalty > 0.0:
                    self._comfort_score = max(0.0, self._comfort_score - penalty)
                    self._standing_comfort_penalties += 1
                    self._last_comfort_event_ts = current_ts
                    self._log("comfort_penalty", {"penalty": penalty, "score": self._comfort_score, "count": self._standing_comfort_penalties, "is_freezing": is_freezing, "ui_visible": False})

        # ============================================================
        # NEW: Speed-Limit Delta & Zone Awareness
        # ============================================================
        speed_limit = to_float(tel.get("speed_limit_kmh"))
        current_ts = now()
        if speed_limit is not None and speed_limit > 0 and not self.sim_paused:
            overspeed_delta = speed - speed_limit
            # Track max overspeed
            if overspeed_delta > self._max_overspeed_kmh:
                self._max_overspeed_kmh = overspeed_delta
            # Track overspeed duration (when > speed_limit + 3 km/h)
            if overspeed_delta > 3.0:
                if not self._in_overspeed:
                    self._in_overspeed = True
                    self._overspeed_start_ts = current_ts
                else:
                    # Accumulate duration with dt clamped to 2.0s to prevent lag spikes
                    dt = current_ts - (self._last_packet_ts or current_ts)
                    if dt > 2.0:
                        dt = 2.0
                    self._overspeed_duration_sec += dt
            else:
                if self._in_overspeed:
                    self._in_overspeed = False
                    self._overspeed_start_ts = None
            # Speeding count: discrete episodes with 2.0s debounce
            # Increment when we've been in overspeed continuously for 2s
            if self._in_overspeed and self._overspeed_start_ts is not None:
                if current_ts - self._overspeed_start_ts >= 2.0:
                    # Check if we haven't already counted this episode
                    if not hasattr(self, '_overspeed_counted') or not self._overspeed_counted:
                        self._speeding_count += 1
                        self._overspeed_counted = True
                        self._log("speeding_episode", {"overspeed_kmh": round(overspeed_delta, 1), "count": self._speeding_count, "ui_visible": False})
            else:
                # Reset the counted flag when not in overspeed
                self._overspeed_counted = False

        # ============================================================
        # NEW: Signal / Bridge Watchdog & Packet-Loss Counter
        # ============================================================
        # Track gaps between UDP packets while trip active and not sim_paused
        # Use the previous packet timestamp for gap detection
        if self.trip_active and not self.sim_paused:
            if self._last_packet_ts is not None:
                gap = current_ts - self._last_packet_ts
                if gap > 5.0:
                    # Only count once per silence episode
                    if self._last_packet_gap_start is None:
                        self._last_packet_gap_start = current_ts
                        self._dropped_or_stale_gaps += 1
                        self._log("packet_gap_detected", {"gap_sec": round(gap, 1), "count": self._dropped_or_stale_gaps, "ui_visible": False})
                else:
                    # Gap closed
                    self._last_packet_gap_start = None

        # Update last packet timestamp for next iteration
        self._last_packet_ts = current_ts

    # ----------------------------------------------------------- packet intake
    async def handle_packet(self, raw: Any, addr: Any = None) -> None:
        if not isinstance(raw, dict):
            return
        if not self._debug_seen:
            self._debug_seen = True
            keys = sorted(str(key) for key in raw)
            related = {key: clone(value) for key, value in raw.items()
                       if any(token in str(key).lower() for token in ("delay", "runtime", "progress", "time", "stop"))}
            print(f"[telemetry-debug] UDP keys: {','.join(keys)}")
            print(f"[telemetry-debug] telemetry-related: {json.dumps(related, ensure_ascii=False, sort_keys=True)}")

        self.latest_raw_packet = clone(raw)
        probe = raw.get("debug_probe")
        if isinstance(probe, dict):
            self.latest_debug_probe = clone(probe)

        tel = self._normalize(raw)
        async with self.lock:
            self._detect_rollover(tel)
            fresh = self._fresh_trip_pending or not self.trip_active or self.trip_ended
            candidate = dict(tel) if fresh else self._apply_context(tel)
            new_bus = self._update_bus_start(candidate)
            if new_bus:
                self._clear_context()
                candidate = dict(tel)
            self.latest_raw = candidate
            self.latest_ts = now()
            self.packet_count += 1
            self.last_packet_at = self.latest_ts
            self._update_metrics(candidate)
            self._capture_context(candidate)
            self._fresh_trip_pending = False

            # Update pause detection state from packet
            in_game_time = candidate.get("in_game_time")
            if in_game_time:
                # Initialize _last_progress_ts on first receipt of in_game_time
                if self._last_progress_ts is None:
                    self._last_progress_ts = now()
                if self._last_in_game_time is not None and self._last_in_game_time == in_game_time:
                    # Game time hasn't advanced - check for freeze
                    if self._last_progress_ts is not None and now() - self._last_progress_ts > 5.0:
                        if not self.sim_paused:
                            self.sim_paused = True
                            self._log("sim_paused", {"in_game_time": in_game_time, "ui_visible": False})
                else:
                    # Game time advanced
                    if self.sim_paused:
                        self.sim_paused = False
                        self._log("sim_resumed", {"in_game_time": in_game_time, "ui_visible": False})
                    self._last_in_game_time = in_game_time
                    self._last_progress_ts = now()

            self._refresh_reminders(candidate)
            await self._evaluate_gates(candidate)

        await self.broadcast_snapshot()

    async def _evaluate_gates(self, tel: Dict[str, Any]) -> None:
        if self.trip_ended or not self.trip_active or self._graded:
            return
        runtime = to_float(tel.get("scheduled_runtime_sec"))
        progress = to_float(tel.get("tour_completion_pct"))
        if runtime is None or runtime <= 0 or progress is None:
            return
        if progress < 50 or self._warned_half:
            return
        self._warned_half = True
        self.awaiting_delay_reason = True
        self._last_reminder_flash = now()
        self._log("half_runtime_reached", {"runtime": runtime, "progress": progress})

    async def tick(self) -> None:
        """Periodic tick (called every second from main.py) for time-based checks."""
        if self.trip_ended or not self.trip_active or self._graded:
            return

        tel = self.latest_raw or {}
        speed_kmh = to_float(tel.get("speed_kmh")) or 0.0
        active_warning = self.active_warning or {}

        # --------------------------------------------------- Dispatch Compliance Tracking
        await self._check_dispatch_compliance(tel, speed_kmh, active_warning)

        # --------------------------------------------------- Tiered Delay Gates
        await self._evaluate_tiered_delay_gates(tel)

        # --------------------------------------------------- 30-second delay reason flash re-prompt
        if self.awaiting_delay_reason:
            if now() - self._last_reminder_flash >= 30.0:
                self._last_reminder_flash = now()
                self._log("delay_reason_flash", {"ui_visible": True})
                await self.broadcast({"type": "delay_reason_flash", "ts": now()})

        # ============================================================
        # NEW: Pause Freeze Detection
        # ============================================================
        in_game_time = tel.get("in_game_time")
        if in_game_time:
            # Initialize _last_progress_ts on first receipt of in_game_time
            if self._last_progress_ts is None:
                self._last_progress_ts = now()
            if self._last_in_game_time is not None and self._last_in_game_time == in_game_time:
                # Game time hasn't advanced
                if self._last_progress_ts is not None and now() - self._last_progress_ts > 5.0:
                    if not self.sim_paused:
                        self.sim_paused = True
                        self._log("sim_paused", {"in_game_time": in_game_time, "ui_visible": False})
                        await self.broadcast_snapshot()
            else:
                # Game time advanced
                if self.sim_paused:
                    self.sim_paused = False
                    self._log("sim_resumed", {"in_game_time": in_game_time, "ui_visible": False})
                    await self.broadcast_snapshot()
                self._last_in_game_time = in_game_time
                self._last_progress_ts = now()

        # ============================================================
        # NEW: Terminus Auto-Prompt (End of Route)
        # ============================================================
        if not self._terminus_ready and not self._terminus_ready_dismissed:
            progress = to_float(tel.get("tour_completion_pct")) or 0.0
            speed = to_float(tel.get("speed_kmh")) or 0.0
            doors_open = tel.get("doors_open")
            if progress >= 98.0 and speed < 2.0 and doors_open is True:
                if self._current_stop_dwell_start is None:
                    self._current_stop_dwell_start = now()
                elif now() - self._current_stop_dwell_start > 10.0:
                    self._terminus_ready = True
                    self._log("terminus_ready", {"progress": progress, "speed": speed, "ui_visible": True})
                    await self.broadcast({"type": "terminus_ready", "ts": now()})
            else:
                self._current_stop_dwell_start = None

    # --------------------------------------------------- Dispatch Compliance Check
    async def _check_dispatch_compliance(
        self, tel: Dict[str, Any], speed_kmh: float, active_warning: Dict[str, Any]
    ) -> None:
        """Check compliance with active VÉSZLEÁLLÁS and RÖVIDÍTÉS directives."""
        print(f"DEBUG _check_dispatch_compliance: active_warning={active_warning}, speed_kmh={speed_kmh}")
        status_tag = active_warning.get("status_tag") or ""
        print(f"DEBUG _check_dispatch_compliance: status_tag='{status_tag}'")

        # --- VÉSZLEÁLLÁS (Emergency Stop) compliance ---
        if status_tag == "VÉSZLEÁLLÁS":
            if "veszleallas_started_at" not in self._dispatch_compliance:
                self._dispatch_compliance["veszleallas_started_at"] = now()
                self._dispatch_compliance["veszleallas_counted"] = False
                self._log("compliance_check_started", {"type": "VÉSZLEÁLLÁS", "ui_visible": False})

            elapsed = now() - self._dispatch_compliance["veszleallas_started_at"]
            if elapsed >= 20.0 and speed_kmh > 5.0 and not self._dispatch_compliance.get("veszleallas_counted", False):
                # Driver failed to stop within 20 seconds
                self._metric_dispatch_miss += 1
                self._dispatch_compliance["veszleallas_counted"] = True
                # Update active warning with compliance status
                if self.active_warning:
                    self.active_warning["compliance_status"] = "MISSED"
                    self.active_warning["compliance_elapsed"] = elapsed
                self._log("dispatch_compliance_missed", {
                    "type": "VÉSZLEÁLLÁS",
                    "speed_kmh": speed_kmh,
                    "elapsed_s": round(elapsed, 1),
                    "ui_visible": False
                })
                await self.broadcast_snapshot()
            elif speed_kmh <= 5.0:
                # Driver complied (stopped)
                self._dispatch_compliance["complied"] = True
                if self.active_warning:
                    self.active_warning["compliance_status"] = "COMPLIED"
                self._log("dispatch_compliance_met", {"type": "VÉSZLEÁLLÁS", "ui_visible": False})
                await self.broadcast_snapshot()

        # --- RÖVIDÍTÉS (Short-Turn) compliance ---
        elif status_tag == "RÖVIDÍTÉS":
            target_stop = active_warning.get("target_stop")
            if target_stop:
                current_stop = tel.get("current_stop")
                
                # Track action acknowledgement for RÖVIDÍTÉS
                # If action was acknowledged, mark it
                if active_warning.get("action_acknowledged"):
                    self._dispatch_compliance["action_acknowledged"] = True
                
                if current_stop and current_stop != target_stop:
                    # Check if driver passed the target stop (current_stop changed to a different stop downstream)
                    # We consider the target stop "passed" if we're at a different stop downstream
                    # and speed > 5 km/h (moving)
                    if speed_kmh > 5.0 and not self._dispatch_compliance.get("rovidites_counted", False):
                        # Simple heuristic: if current_stop != target_stop and we were previously at target_stop,
                        # the driver passed it. Track with a simple state.
                        if self._dispatch_compliance.get("was_at_target_stop", False):
                            self._metric_dispatch_miss += 1
                            self._dispatch_compliance["rovidites_counted"] = True
                            if self.active_warning:
                                self.active_warning["compliance_status"] = "MISSED"
                            self._log("dispatch_compliance_missed", {
                                "type": "RÖVIDÍTÉS",
                                "target_stop": target_stop,
                                "current_stop": current_stop,
                                "speed_kmh": speed_kmh,
                                "ui_visible": False
                            })
                            await self.broadcast_snapshot()
                        elif current_stop == target_stop:
                            self._dispatch_compliance["was_at_target_stop"] = True
                            if self.active_warning:
                                self.active_warning["compliance_status"] = "AT_TARGET"
                            await self.broadcast_snapshot()
                
                # Check for unacknowledged directive at target stop or trip end
                if not self._dispatch_compliance.get("rovidites_counted", False):
                    if (current_stop == target_stop or self.trip_ended) and not self._dispatch_compliance.get("action_acknowledged", False):
                        # Directive was never acknowledged - count as missed
                        self._metric_dispatch_miss += 1
                        self._dispatch_compliance["rovidites_counted"] = True
                        if self.active_warning:
                            self.active_warning["compliance_status"] = "MISSED"
                        self._log("dispatch_compliance_missed", {
                            "type": "RÖVIDÍTÉS",
                            "target_stop": target_stop,
                            "current_stop": current_stop,
                            "reason": "unacknowledged",
                            "ui_visible": False
                        })
                        await self.broadcast_snapshot()
                    elif current_stop == target_stop and self._dispatch_compliance.get("action_acknowledged", False):
                        # Driver acknowledged at target stop
                        if self.active_warning:
                            self.active_warning["compliance_status"] = "COMPLIED"
                        self._log("dispatch_compliance_met", {"type": "RÖVIDÍTÉS", "ui_visible": False})
                        await self.broadcast_snapshot()
                    elif self.trip_ended and self._dispatch_compliance.get("action_acknowledged", False):
                        if self.active_warning:
                            self.active_warning["compliance_status"] = "COMPLIED"
                        await self.broadcast_snapshot()

    # --------------------------------------------------- Tiered Delay Gates
    async def _evaluate_tiered_delay_gates(self, tel: Dict[str, Any]) -> None:
        """Evaluate tiered delay gates (local warnings and AI dispatch gate)."""
        delay_sec = to_float(tel.get("delay_sec"))
        if delay_sec is None:
            return

        # --- Exact KÉSÉS Color Coding (no AI call) ---
        delay_severity = "normal"
        if delay_sec is not None:
            if delay_sec <= -30.0:
                delay_severity = "early_critical"      # Red
            elif delay_sec < 180.0:
                delay_severity = "normal"              # Green
            elif delay_sec < 300.0:
                delay_severity = "late_info"           # Cyan
            else:
                delay_severity = "late_critical"       # Red

        # --- Tier 1: Subtle Local Warning (|delay| >= 180s) ---
        tier1_active = abs(delay_sec) >= 180.0
        if tier1_active != self._delay_gate_tier1_active:
            self._delay_gate_tier1_active = tier1_active
            if tier1_active:
                self._log("delay_tier1_activated", {"delay_sec": delay_sec, "ui_visible": False})
            else:
                self._log("delay_tier1_cleared", {"delay_sec": delay_sec, "ui_visible": False})
            await self.broadcast_snapshot()

        # --- Tier 3: Major Recovery Auto-Clear (delay_sec < 60) ---
        # Clear any pending delay decision and Tier 1, but DO NOT re-arm Tier 2
        # Tier 2 should only fire once per trip (reset only in reset_trip())
        if delay_sec is not None and delay_sec < 60.0:
            if self.pending_delay_decision is not None:
                self.pending_delay_decision = None
                self.awaiting_delay_reason = False
                self.delay_reason = None
            self._delay_gate_tier1_active = False
            # NOTE: Do NOT re-arm _delay_gate_tier2_armed here. Tier 2 fires once per trip.
            # self._delay_gate_tier2_fired = False  # REMOVED: Do not reset on recovery
            self._log("delay_tier3_recovery", {"delay_sec": delay_sec, "ui_visible": False})
            await self.broadcast_snapshot()

        # --- Tier 2: First AI Decision Gate ---
        # Condition: delay_sec >= 300 (5 min late) OR (remaining_runtime > 0 AND delay_sec >= 0.4 * remaining)
        remaining_runtime = to_float(tel.get("scheduled_runtime_sec"))
        if remaining_runtime is not None:
            progress = to_float(tel.get("tour_completion_pct")) or 0.0
            elapsed_est = remaining_runtime * (progress / 100.0) if progress > 0 else 0.0
            remaining = remaining_runtime - elapsed_est
        else:
            remaining = None

        tier2_condition = (
            delay_sec >= 300.0 or
            (remaining is not None and remaining > 0 and delay_sec >= 0.4 * remaining)
        )

        if (tier2_condition and self._delay_gate_tier2_armed and not self._delay_gate_tier2_fired and self._delay_gate_last_fired_trip != self.trip_id):
            # Fire Tier 2 gate (50% delay trigger equivalent)
            self._delay_gate_tier2_armed = False
            self._delay_gate_tier2_fired = True
            self._delay_gate_last_fired_trip = self.trip_id
            self._warned_half = True  # Use existing flag to prevent re-triggering
            self.awaiting_delay_reason = True
            self._last_reminder_flash = now()
            self._log("delay_tier2_fired", {
                "delay_sec": delay_sec,
                "remaining_runtime": remaining,
                "tour_completion_pct": tel.get("tour_completion_pct"),
                "ui_visible": True
            })
            self._log("half_runtime_reached", {
                "runtime": tel.get("scheduled_runtime_sec"),
                "progress": tel.get("tour_completion_pct")
            })
            await self.broadcast({"type": "delay_reason_flash", "ts": now()})
            await self.broadcast_snapshot()

    def _get_connection_status(self) -> str:
        """Return explicit connection status: ONLINE, LAG, or OFFLINE."""
        if not self.latest_ts:
            return "OFFLINE"
        age = now() - self.latest_ts
        if self.sim_paused:
            return "OFFLINE"
        if age < 3.0:
            return "ONLINE"
        elif age < 10.0:
            return "LAG"
        else:
            return "OFFLINE"

    # ---------------------------------------------------------------- snapshot
    def get_snapshot(self) -> Dict[str, Any]:
        tel = clone(self.latest_raw or {})
        # Add telemetry_meta for debug page and UI convenience
        delay_sec = tel.get("delay_sec")
        layover_sec = self.config.get("layover_sec", 600)
        # Compute net return delay (delay after subtracting layover/turnaround time)
        net_return_delay_sec = None
        if delay_sec is not None:
            net_return_delay_sec = delay_sec - layover_sec
        # Determine delay severity for tiered gates (exact KÉSÉS color coding)
        delay_severity = "normal"
        if delay_sec is not None:
            if delay_sec <= -30.0:
                delay_severity = "early_critical"      # Red
            elif delay_sec < 180.0:
                delay_severity = "normal"              # Green
            elif delay_sec < 300.0:
                delay_severity = "late_info"           # Cyan
            else:
                delay_severity = "late_critical"       # Red
        # Derive conditions object (weather/visibility context)
        in_game_hour = tel.get("in_game_hour")
        ambient_temp_c = to_float(tel.get("ambient_temp_c"))
        is_night = False
        if in_game_hour is not None:
            is_night = in_game_hour >= 21 or in_game_hour < 5
        is_freezing = False
        if ambient_temp_c is not None:
            is_freezing = ambient_temp_c <= 2.0
        conditions_tags = []
        if is_night:
            conditions_tags.append("night")
        if is_freezing:
            conditions_tags.append("freezing")
        conditions = {
            "is_night": is_night,
            "is_freezing": is_freezing,
            "tags": conditions_tags,
            "ambient_temp_c": ambient_temp_c,
            "in_game_hour": in_game_hour,
        }

        telemetry_meta = {
            "delay_display": format_delay(delay_sec),
            "delay_severity": delay_severity,
            "delay_tier1_active": self._delay_gate_tier1_active,
            "delay_tier2_armed": self._delay_gate_tier2_armed,
            "delay_tier2_fired": self._delay_gate_tier2_fired,
            "next_stops": tel.get("next_stops") or [],
            "in_game_time": tel.get("in_game_time"),
            "route": tel.get("route"),
            "bus_type": tel.get("bus_type"),
            "current_stop": tel.get("current_stop"),
            "tour_completion_pct": tel.get("tour_completion_pct"),
            "scheduled_runtime_sec": tel.get("scheduled_runtime_sec"),
            "delay_sec": delay_sec,
            "layover_sec": layover_sec,
            "net_return_delay_sec": net_return_delay_sec,
            "conditions": conditions,
        }
        return {
            "ok": True,
            "telemetry": tel,
            "telemetry_meta": telemetry_meta,
            "telemetry_debug": {
                "packet_count": self.packet_count,
                "latest_ts": self.latest_ts,
                "latest_raw_keys": sorted(str(k) for k in self.latest_raw_packet),
                "latest_raw_packet": clone(self.latest_raw_packet),
                "latest_delay_keys": {
                    k: clone(v) for k, v in self.latest_raw_packet.items()
                    if "delay" in str(k).lower()
                },
                "debug_probe": clone(self.latest_debug_probe),
                "normalized": {
                    "route": tel.get("route"),
                    "bus_type": tel.get("bus_type"),
                    "in_game_time": tel.get("in_game_time"),
                    "delay_sec": tel.get("delay_sec"),
                    "scheduled_runtime_sec": tel.get("scheduled_runtime_sec"),
                    "tour_completion_pct": tel.get("tour_completion_pct"),
                    "current_stop": tel.get("current_stop"),
                },
            },
            "connection": {
                "online": bool(self.latest_ts and now() - self.latest_ts < 10),
                "last_packet_at": self.last_packet_at,
                "packet_count": self.packet_count,
                "dropped_or_stale_gaps": self._dropped_or_stale_gaps,
                "status": self._get_connection_status(),
            },
            "trip": {
                "trip_id": self.trip_id,
                "active": self.trip_active,
                "ended": self.trip_ended,
                "started_at": self.trip_started_at,
                "awaiting_delay_reason": self.awaiting_delay_reason,
                "awaiting_custom_stop": bool(
                    (self.pending_delay_decision or {}).get("require_user_stop_choice")
                ),
                "custom_stop": (self.pending_delay_decision or {}).get("selected_custom_stop"),
                "delay_reason": self.delay_reason,
                "bus_start_cycle": self._bus_start_cycle,
                "terminus_ready": self._terminus_ready,
                "sim_paused": self.sim_paused,
                "comfort_score": round(self._comfort_score, 1),
                "max_overspeed_kmh": round(self._max_overspeed_kmh, 1),
                "overspeed_duration_sec": round(self._overspeed_duration_sec, 1),
                "layover_sec": layover_sec,
                "net_return_delay_sec": net_return_delay_sec,
                "conditions": conditions,
            },
            "pending_delay_decision": clone(self.pending_delay_decision),
            "last_dispatch": clone(self.last_dispatch),
            "active_warning": clone(self.active_warning),
            "active_reminders": clone(self.active_reminders),
            "language": self.config.get("app_lang") or "hu",
        }


def parse_clock(value: str) -> Optional[str]:
    match = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", value.strip())
    if not match:
        return None
    hour = int(match.group(1)) % 24
    minute = int(match.group(2)) % 60
    second = int(match.group(3) or 0) % 60
    return f"{hour:02d}:{minute:02d}:{second:02d}"


def format_clock_value(value: Any) -> Optional[str]:
    number = to_float(value)
    if number is None or number < 0:
        return None
    total = int(number)
    if total >= 86400:
        total %= 86400
    return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"
