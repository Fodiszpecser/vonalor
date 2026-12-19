from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Dict, Set

# Shift history persistence
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SHIFT_HISTORY_PATH = DATA_DIR / "shift_history.json"
MAX_SHIFT_HISTORY = 20

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .ai_client import AIClient
from .config import BASE_DIR, load_config, public_config, save_config
from .models import (
    ConfigUpdateRequest,
    CustomStopRequest,
    DelayReasonRequest,
    GradeRequest,
    IncidentRequest,
    LogbookEntryCreate,
    LogbookEntryUpdate,
    ProfileResetRequest,
    WarningResolveRequest,
)
from .profile_store import (
    ensure_profile,
    get_logbook_entries_by_trip,
    get_logbook_entry,
    init_db,
    list_events,
    list_grades,
    list_incidents,
    list_logbook_entries,
    load_profile,
    log_event,
    log_incident,
    reset_profile,
    save_grade,
    save_logbook_entry,
    update_profile_with_grade,
)
from .telemetry_engine import TelemetryEngine

app = FastAPI(title="Vonalőr by Fődiszpécser", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = BASE_DIR / "frontend"


class WSManager:
    def __init__(self) -> None:
        self.clients: Set[WebSocket] = set()
        self.lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self.lock:
            self.clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self.lock:
            self.clients.discard(ws)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        data = json.dumps(message, ensure_ascii=False)
        async with self.lock:
            clients = list(self.clients)
        dead: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(ws)
        if dead:
            async with self.lock:
                for ws in dead:
                    self.clients.discard(ws)


ws_manager = WSManager()
config: Dict[str, Any] = {}
ai_client: AIClient | None = None
engine: TelemetryEngine | None = None
_udp_task_started = False
_config_lock = asyncio.Lock()


async def broadcast_event(event_type: str, payload: Dict[str, Any] = None) -> None:
    # Support both calling conventions:
    # 1. broadcast_event("type", payload) - from main.py
    # 2. broadcast_event({"type": "snapshot", ...}) - from telemetry_engine
    if isinstance(event_type, dict) and payload is None:
        # Called with single message dict
        msg = dict(event_type)
        msg.setdefault("ts", time.time())
        await ws_manager.broadcast(msg)
        return

    # Original two-arg calling convention
    msg = {"type": event_type, "payload": payload, "ts": time.time()}
    # For snapshot messages, also merge snapshot at top-level for convenience
    if event_type == "snapshot" and isinstance(payload, dict):
        # payload already has type/snapshot fields
        merged = dict(payload)
        merged.setdefault("type", "snapshot")
        await ws_manager.broadcast(merged)
        return
    # also include common top-level fields when present
    for k in ("trip_id", "question", "options", "message"):
        if isinstance(payload, dict) and k in payload:
            msg[k] = payload[k]
    await ws_manager.broadcast(msg)


def _engine() -> TelemetryEngine:
    assert engine is not None
    return engine


def _ai() -> AIClient:
    assert ai_client is not None
    return ai_client


def _log(event_type: str, payload: Dict[str, Any]) -> None:
    try:
        log_event(event_type, payload)
    except Exception:
        pass


async def _periodic_tick() -> None:
    while True:
        try:
            if engine is not None:
                await engine.tick()
        except Exception:
            pass
        await asyncio.sleep(1.0)


@app.on_event("startup")
async def on_startup() -> None:
    global config, ai_client, engine, _udp_task_started
    config = load_config()
    init_db()
    ensure_profile()
    ai_client = AIClient(config)
    engine = TelemetryEngine(config=config, on_broadcast=broadcast_event, on_log=_log)
    await engine.start_udp()
    if not _udp_task_started:
        asyncio.create_task(_periodic_tick())
        _udp_task_started = True
    _log("server_started", {"port": config.get("port"), "udp_port": config.get("udp_port")})


@app.on_event("shutdown")
async def on_shutdown() -> None:
    if engine is not None:
        await engine.stop_udp()


# -------------------- Static frontend --------------------
@app.get("/")
async def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/debug")
async def debug_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "debug.html")


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# -------------------- API --------------------
@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {"ok": True, "app": "Vonalőr by Fődiszpécser", "ts": time.time()}


@app.get("/api/config")
async def get_config() -> Dict[str, Any]:
    return {"ok": True, "config": public_config(config)}


@app.post("/api/reminder/dismiss")
async def dismiss_reminder(payload: Dict[str, Any]) -> Dict[str, Any]:
    reminder_id = str((payload or {}).get("id") or "").strip()
    if not reminder_id:
        raise HTTPException(status_code=400, detail="missing_reminder_id")
    eng = _engine()
    async with eng.lock:
        result = eng.dismiss_reminder(reminder_id)
    await eng.broadcast_snapshot()
    return {"ok": True, **result}


@app.post("/api/config")
async def update_config(req: ConfigUpdateRequest) -> Dict[str, Any]:
    global config
    async with _config_lock:
        current = dict(config)
        data = req.model_dump(exclude_none=True)
        # handle masked key: empty string means keep existing
        if "nvidia_api_key" in data:
            if data["nvidia_api_key"] == "":
                data.pop("nvidia_api_key")
            else:
                current["nvidia_api_key"] = data["nvidia_api_key"]
                data.pop("nvidia_api_key", None)
        # thresholds merge
        if "thresholds" in data and isinstance(data["thresholds"], dict):
            current_thresholds = dict(current.get("thresholds") or {})
            current_thresholds.update(data["thresholds"])
            current["thresholds"] = current_thresholds
            data.pop("thresholds")
        current.update(data)
        config = save_config(current)
        _ai().update_config(config)
        _engine().update_config(config)

        # If UDP port changed, restart UDP listener
        # (Simple approach: always safe to restart)
        try:
            await _engine().stop_udp()
            await _engine().start_udp()
        except Exception:
            # if restart fails (e.g. port busy), keep running with previous state
            pass

        _log("config_updated", {"keys": list(req.model_dump(exclude_none=True).keys())})
        await _engine().broadcast_snapshot()
        return {"ok": True, "config": public_config(config)}


@app.get("/api/state")
async def get_state() -> Dict[str, Any]:
    return {"ok": True, "state": _engine().get_snapshot()}


@app.get("/api/profile")
async def get_profile() -> Dict[str, Any]:
    profile = load_profile()
    grades = list_grades(limit=20)
    incidents = list_incidents(limit=30)
    return {"ok": True, "profile": profile, "grades": grades, "incidents": incidents}


@app.post("/api/profile/reset")
async def post_profile_reset(req: ProfileResetRequest) -> Dict[str, Any]:
    if not req.confirm:
        raise HTTPException(status_code=400, detail="confirm_required")
    profile = reset_profile()
    _log("profile_reset", {})
    await _engine().broadcast("profile_reset", {"profile": profile})
    await _engine().broadcast_snapshot()
    return {"ok": True, "profile": profile}


# -------------------- Logbook API --------------------
@app.get("/api/logbook")
async def get_logbook(limit: int = 50) -> Dict[str, Any]:
    entries = list_logbook_entries(limit=limit)
    return {"ok": True, "entries": entries}


@app.get("/api/logbook/{entry_id}")
async def get_logbook_entry_api(entry_id: int) -> Dict[str, Any]:
    entry = get_logbook_entry(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="logbook_entry_not_found")
    return {"ok": True, "entry": entry}


@app.get("/api/logbook/trip/{trip_id}")
async def get_logbook_by_trip(trip_id: str) -> Dict[str, Any]:
    entries = get_logbook_entries_by_trip(trip_id)
    return {"ok": True, "entries": entries}


@app.post("/api/logbook")
async def create_logbook_entry(req: LogbookEntryCreate) -> Dict[str, Any]:
    entry_id = save_logbook_entry(req.model_dump(exclude_none=True))
    entry = get_logbook_entry(entry_id)
    _log("logbook_entry_created", {"entry_id": entry_id, "trip_id": req.trip_id})
    await _engine().broadcast("logbook_updated", {"entry": entry})
    return {"ok": True, "entry": entry}


@app.patch("/api/logbook/{entry_id}")
async def update_logbook_entry(entry_id: int, req: LogbookEntryUpdate) -> Dict[str, Any]:
    # For simplicity, we'll just return the current entry (full update would need more logic)
    entry = get_logbook_entry(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="logbook_entry_not_found")
    return {"ok": True, "entry": entry}


@app.delete("/api/logbook/{entry_id}")
async def delete_logbook_entry(entry_id: int) -> Dict[str, Any]:
    # Note: DELETE not implemented in storage layer yet
    raise HTTPException(status_code=501, detail="delete_not_implemented")


# -------------------- Shifts History API --------------------
@app.get("/api/shifts")
async def get_shifts(limit: int = 20) -> Dict[str, Any]:
    """Get shift history (newest first, capped at MAX_SHIFT_HISTORY)."""
    if not SHIFT_HISTORY_PATH.exists():
        return {"ok": True, "shifts": []}
    try:
        with SHIFT_HISTORY_PATH.open("r", encoding="utf-8") as f:
            history = json.load(f)
            if not isinstance(history, list):
                history = []
    except Exception:
        history = []
    # Cap at limit
    history = history[:max(1, min(limit, MAX_SHIFT_HISTORY))]
    return {"ok": True, "shifts": history}


@app.post("/api/delay/reason")
async def post_delay_reason(req: DelayReasonRequest) -> Dict[str, Any]:
    eng = _engine()
    async with eng.lock:
        # Idempotent: if there's already a pending decision, return it
        if eng.pending_delay_decision:
            return {"ok": True, "decision": eng.pending_delay_decision, "note": "already_processed"}
        if not eng.awaiting_delay_reason:
            raise HTTPException(status_code=409, detail="not_awaiting_delay_reason")
        context = eng.mark_delay_reason(req.reason)

    # Call AI outside lock
    # Include layover and net return delay for AI to distinguish covered vs actual delay
    layover_sec = config.get("layover_sec", 600)
    delay_sec_val = context.get("delay_sec")
    net_return_delay_sec = (delay_sec_val - layover_sec) if delay_sec_val is not None else None
    payload = {
        "route": context.get("route"),
        "bus_type": context.get("bus_type"),
        "delay_sec": delay_sec_val,
        "scheduled_runtime_sec": context.get("scheduled_runtime_sec"),
        "tour_completion_pct": (eng.latest_raw or {}).get("tour_completion_pct"),
        "next_stops": (eng.latest_raw or {}).get("next_stops") or [],
        "delay_reason": req.reason,
        "driver_profile": (lambda profile: {
            "average_score": profile.get("average_score"),
            "recurring_issues": profile.get("recurring_issues") or [],
            "incident_history": (profile.get("incident_history") or [])[-10:],
            "strengths": profile.get("strengths") or [],
            "overall_rating": profile.get("overall_rating"),
            "total_runs": profile.get("total_runs"),
            "notes": profile.get("notes"),
        })(load_profile()),
        "units": "SI_preferred",
        "metrics": eng.metrics,
        "language": config.get("app_lang", "hu"),
        "layover_sec": layover_sec,
        "net_return_delay_sec": net_return_delay_sec,
    }
    decision = await _ai().decide_delay(payload)

    # Send FUTÁR delay alert to in-game display
    await eng.send_delay_alert(
        delay_sec=float(context.get("delay_sec") or 0),
        reason=req.reason,
        duration=8.0,
    )

    async with eng.lock:
        # Only apply if still same trip and no newer decision
        eng.apply_delay_decision(decision)
    _log("delay_decision", {"reason": req.reason, "decision": decision, "trip_id": eng.trip_id})
    await eng.broadcast_snapshot()
    return {"ok": True, "decision": decision}


@app.post("/api/delay/custom-stop")
async def post_delay_custom_stop(req: CustomStopRequest) -> Dict[str, Any]:
    eng = _engine()
    async with eng.lock:
        # 409 only for truly invalid states (e.g. no active trip). Allow local stop selection during
        # an active delay/dispatch flow even if require_user_stop_choice was not explicitly set.
        if not eng.trip_active:
            raise HTTPException(status_code=409, detail="no_active_trip")
        has_delay_dispatch_flow = bool(eng.pending_delay_decision) or (
            isinstance(eng.active_warning, dict) and eng.active_warning.get("status_tag", "").startswith("OFFLINE")
        )
        if not has_delay_dispatch_flow:
            raise HTTPException(status_code=409, detail="no_pending_delay_decision")
        try:
            result = eng.set_custom_stop(req.target_stop)
        except ValueError as e:
            # Empty/invalid stop is a bad request, not a state conflict.
            raise HTTPException(status_code=400, detail=str(e))
    _log("delay_custom_stop", result)
    await eng.broadcast_snapshot()
    return {"ok": True, **result}


@app.post("/api/incident")
async def post_incident(req: IncidentRequest) -> Dict[str, Any]:
    eng = _engine()
    async with eng.lock:
        if eng.active_warning:
            raise HTTPException(status_code=409, detail="active_warning_exists")

        # Check incident cooldown (15s per signature)
        # Allow bypass with force=true
        force = (req.model_dump().get("force") if hasattr(req, "model_dump") else False) or False
        if not force:
            cooldown_check = eng.check_incident_cooldown(
                incident_type=req.incident_type,
                custom_incident=req.custom_incident or "",
                note=req.note or "",
            )
            if not cooldown_check.get("allowed", True):
                retry_after = cooldown_check.get("retry_after_sec", 15)
                raise HTTPException(
                    status_code=429,
                    detail={
                        "ok": False,
                        "cooldown": True,
                        "retry_after_sec": retry_after,
                        "message": f"Incident cooldown active. Try again in {retry_after:.1f}s or use force=true.",
                    },
                )
    incident = req.model_dump()
    # Build rich, SI-oriented operational payload for the AI (AI is called only on this incident gate).
    tel = eng.latest_raw or {}
    profile = load_profile()
    next_stops = tel.get("next_stops") if isinstance(tel.get("next_stops"), list) else []
    next_stops = [str(s).strip() for s in next_stops[:5] if s is not None and str(s).strip()]
    # Include conditions (weather/visibility context) for AI decision
    conditions = (eng.latest_raw or {}).get("conditions") or {}
    payload = {
        "incident": {
            "incident_type": incident.get("incident_type"),
            "custom_incident": incident.get("custom_incident", ""),
            "note": incident.get("note", ""),
        },
        "telemetry": {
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
        },
        "conditions": conditions,
        "trip": eng.trip_summary(),
        "driver_profile": {
            "average_score": profile.get("average_score"),
            "recurring_issues": profile.get("recurring_issues") or [],
            "incident_history": (profile.get("incident_history") or [])[-10:],
            "strengths": profile.get("strengths") or [],
            "overall_rating": profile.get("overall_rating"),
            "total_runs": profile.get("total_runs"),
            "notes": profile.get("notes"),
        },
        "language": config.get("app_lang", "hu"),
    }
    decision = await _ai().decide_incident(payload)
    async with eng.lock:
        warning = eng.apply_incident_decision(incident, decision)
        trip_id = eng.trip_id
    # Send FUTÁR alert to in-game display
    await eng.send_incident_alert(
        incident_type=str(incident.get("incident_type")),
        note=str(incident.get("note") or incident.get("custom_incident") or ""),
        duration=10.0,
    )
    # persist incident
    try:
        log_incident(
            trip_id=trip_id,
            incident_type=str(incident.get("incident_type")),
            note=str(incident.get("note") or incident.get("custom_incident") or ""),
            directive=str(decision.get("directive") or ""),
            payload={"incident": incident, "decision": decision, "telemetry": eng.latest_raw},
        )
    except Exception:
        pass
    _log("incident_decision", {"incident": incident, "decision": decision, "trip_id": trip_id})
    await eng.broadcast_snapshot()
    return {"ok": True, "decision": decision, "warning": warning}


async def _run_grade(reason: str, eng: TelemetryEngine) -> Dict[str, Any]:
    # snapshot under lock
    async with eng.lock:
        trip = eng.trip_summary()
        metrics = dict(eng.metrics)
        conditions = eng.latest_raw.get("conditions", {})
        # Do NOT include active_warning in grading payload to avoid context pollution
        trip_id = eng.trip_id

    incidents = list_incidents(limit=50)
    # filter to current trip when possible
    trip_incidents = [i for i in incidents if i.get("trip_id") == trip_id]
    recent_incidents = trip_incidents[:10] if trip_incidents else incidents[:5]

    payload = {
        "reason": reason,
        "trip": trip,
        "metrics": metrics,
        "thresholds": config.get("thresholds", {}),
        "driver_profile": load_profile(),
        "recent_incidents": recent_incidents,
        "language": config.get("app_lang", "hu"),
        "conditions": conditions,
        # explicit note to model (also enforced in prompt)
        "critical_rule": "Do NOT evaluate or penalize stop dwell time / megállóhelyi állásidő.",
    }
    grade = await _ai().grade_run(payload)

    # Save grade + update profile
    try:
        save_grade(trip_id=trip_id, grade=grade)
    except Exception:
        pass
    try:
        updated_profile = update_profile_with_grade(grade, trip, recent_incidents)
    except Exception:
        updated_profile = load_profile()

    _log("grade_completed", {"reason": reason, "trip_id": trip_id, "score": grade.get("score")})
    result = {"grade": grade, "profile": updated_profile, "trip_id": trip_id}
    return result


@app.post("/api/warning/resolve")
async def post_warning_resolve(req: WarningResolveRequest) -> Dict[str, Any]:
    eng = _engine()
    async with eng.lock:
        warning = eng.active_warning
        if not warning:
            # nothing to resolve; return 409 for consistency
            raise HTTPException(status_code=409, detail="no_active_warning")
        cancels_route = bool(warning.get("cancels_route")) or (warning.get("decision") in {"SHORT_TURN", "CANCEL_AND_WAIT"})
        resolved = eng.resolve_warning()
        trip_id = resolved.get("trip_id")

    grade_result = None
    if cancels_route:
        # automatic grading when route is cancelled/aborted
        grade_result = await _run_grade(reason="auto_cancelled_route", eng=eng)
        async with eng.lock:
            # reset trip counters/state for next route
            eng.mark_trip_graded()
        # Send FUTÁR grade alert to in-game display
        await eng.send_grade_alert(
            score=int(grade_result.get("grade", {}).get("score", 0)),
            rating=str(grade_result.get("grade", {}).get("rating", "")),
            duration=10.0,
        )
        await eng.broadcast("grade_result", {"type": "grade_result", **grade_result, "auto": True})
    _log("warning_resolved_api", {"trip_id": trip_id, "cancels_route": cancels_route, "action": req.action})
    await eng.broadcast_snapshot()
    return {"ok": True, "resolved": True, "cancels_route": cancels_route, "grade": grade_result}


@app.post("/api/warning/acknowledge")
async def post_warning_acknowledge(req: Dict[str, Any]) -> Dict[str, Any]:
    eng = _engine()
    async with eng.lock:
        warning = eng.active_warning
        if not warning:
            return {"ok": True, "acknowledged": False, "message": "no_active_warning"}
        if warning.get("status_tag") != "RÖVIDÍTÉS":
            return {"ok": False, "message": "only_applicable_to_short_turn"}
        warning["action_acknowledged"] = True
        warning["compliance_status"] = "AT_TARGET"
        trip_id = eng.trip_id
    _log("warning_acknowledged", {"trip_id": trip_id, "ui_visible": False})
    await eng.broadcast_snapshot()
    return {"ok": True, "acknowledged": True}


@app.post("/api/shift/grade")
async def post_shift_grade(req: GradeRequest) -> Dict[str, Any]:
    eng = _engine()
    grade_result = await _run_grade(reason=req.reason or "manual", eng=eng)
    async with eng.lock:
        eng.mark_trip_graded()
    # Send FUTÁR grade alert to in-game display
    await eng.send_grade_alert(
        score=int(grade_result.get("grade", {}).get("score", 0)),
        rating=str(grade_result.get("grade", {}).get("rating", "")),
        duration=10.0,
    )
    await eng.broadcast("grade_result", {"type": "grade_result", **grade_result, "auto": False})
    await eng.broadcast_snapshot()
    return {"ok": True, **grade_result}


# -------------------- WebSocket --------------------
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws_manager.connect(ws)
    try:
        # send immediate snapshot
        if engine is not None:
            await ws.send_text(json.dumps(engine.get_snapshot(), ensure_ascii=False))
        # keep alive; we don't require client messages, but accept them
        while True:
            try:
                msg = await ws.receive_text()
                # optional ping/pong or client hello
                if msg:
                    try:
                        data = json.loads(msg)
                        if isinstance(data, dict) and data.get("type") == "ping":
                            await ws.send_text(json.dumps({"type": "pong", "ts": time.time()}, ensure_ascii=False))
                    except Exception:
                        # ignore non-json
                        pass
            except WebSocketDisconnect:
                break
            except Exception:
                # continue listening; small sleep prevents tight loop on weird states
                await asyncio.sleep(0.1)
    finally:
        await ws_manager.disconnect(ws)


# Convenience: serve locales for frontend (optional)
@app.get("/api/locales/{lang}")
async def get_locale(lang: str) -> Dict[str, Any]:
    lang_code = "en" if lang.lower() == "en" else "hu"
    path = BASE_DIR / "backend" / "locales" / f"{lang_code}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="locale_not_found")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/api/logs")
async def get_logs() -> Dict[str, Any]:
    return {"ok": True, "events": list_events(limit=100), "grades": list_grades(limit=20), "incidents": list_incidents(limit=30)}


@app.get("/api/debug/ai")
async def get_ai_debug(limit: int = 20) -> Dict[str, Any]:
    limit = max(1, min(limit, 60))
    events = _ai().get_debug_events(limit=limit)
    return {
        "ok": True,
        "count": len(events),
        "events": events,
        "config": {
            "nvidia_model": config.get("nvidia_model"),
            "nvidia_base_url": config.get("nvidia_base_url"),
            "reasoning_effort": config.get("reasoning_effort"),
            "app_lang": config.get("app_lang"),
        },
    }


@app.post("/api/debug/ai/clear")
async def clear_ai_debug() -> Dict[str, Any]:
    _ai().clear_debug_events()
    return {"ok": True}


# -------------------- Debug: Telemetry replay --------------------
@app.post("/api/debug/telemetry/replay")
async def replay_telemetry(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Accept a raw UDP-like telemetry packet and feed it into the engine for debug/replay.
    This is read-only and does not persist anything; it just runs normalization and gates.
    """
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a JSON object")
    await _engine().handle_packet(payload, addr=("replay", 0))
    return {"ok": True, "state": _engine().get_snapshot()}
