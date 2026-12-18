from __future__ import annotations

import json
import sqlite3
import time
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import DB_PATH, PROFILE_PATH, DATA_DIR

DEFAULT_PROFILE: Dict[str, Any] = {
    "driver_name": "Ismeretlen sofőr",
    "created_at": None,
    "updated_at": None,
    "overall_rating": "Új sofőr / New driver",
    "total_runs": 0,
    "average_score": None,
    "recurring_issues": [],
    "strengths": [],
    "incident_history": [],
    "notes": "Automatikusan létrehozott alap sofőr akta. / Auto-created baseline driver file.",
    "last_grade": None,
}


def _now() -> float:
    return time.time()


def _ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def _connect() -> sqlite3.Connection:
    _ensure_data_dir()
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                type TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS grades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                trip_id TEXT,
                score INTEGER,
                rating TEXT,
                summary TEXT,
                details_json TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                trip_id TEXT,
                incident_type TEXT,
                note TEXT,
                directive TEXT,
                payload_json TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS logbook (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                trip_id TEXT,
                route TEXT,
                bus_type TEXT,
                start_time TEXT,
                end_time TEXT,
                duration_minutes INTEGER,
                distance_km REAL,
                delay_sec REAL,
                incidents_count INTEGER,
                grade_score INTEGER,
                notes TEXT,
                payload_json TEXT
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_grades_ts ON grades(ts)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_incidents_ts ON incidents(ts)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_logbook_ts ON logbook(ts)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_logbook_trip ON logbook(trip_id)")
        conn.commit()
    finally:
        conn.close()


def log_event(event_type: str, payload: Dict[str, Any]) -> None:
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO events(ts, type, payload_json) VALUES (?, ?, ?)",
            (_now(), event_type, json.dumps(payload, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()


def log_incident(trip_id: Optional[str], incident_type: str, note: str, directive: str, payload: Dict[str, Any]) -> int:
    conn = _connect()
    try:
        cur = conn.execute(
            """
            INSERT INTO incidents(ts, trip_id, incident_type, note, directive, payload_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (_now(), trip_id, incident_type, note, directive, json.dumps(payload, ensure_ascii=False)),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def save_grade(trip_id: Optional[str], grade: Dict[str, Any]) -> int:
    conn = _connect()
    try:
        cur = conn.execute(
            """
            INSERT INTO grades(ts, trip_id, score, rating, summary, details_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                _now(),
                trip_id,
                int(grade.get("score", 0)),
                str(grade.get("rating", "")),
                str(grade.get("summary", "")),
                json.dumps(grade, ensure_ascii=False),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_grades(limit: int = 20) -> List[Dict[str, Any]]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, ts, trip_id, score, rating, summary, details_json FROM grades ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            try:
                item["details"] = json.loads(item.pop("details_json") or "{}")
            except Exception:
                item["details"] = {}
            out.append(item)
        return out
    finally:
        conn.close()


def list_incidents(limit: int = 30) -> List[Dict[str, Any]]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, ts, trip_id, incident_type, note, directive, payload_json FROM incidents ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["payload"] = json.loads(item.pop("payload_json") or "{}")
            except Exception:
                item["payload"] = {}
            out.append(item)
        return out
    finally:
        conn.close()


def list_events(limit: int = 50) -> List[Dict[str, Any]]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, ts, type, payload_json FROM events ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["payload"] = json.loads(item.pop("payload_json") or "{}")
            except Exception:
                item["payload"] = {}
            out.append(item)
        return out
    finally:
        conn.close()


# -------------------------
# Logbook functions
# -------------------------
def save_logbook_entry(entry: Dict[str, Any]) -> int:
    """Save a logbook entry for a completed route."""
    conn = _connect()
    try:
        cur = conn.execute(
            """
            INSERT INTO logbook(ts, trip_id, route, bus_type, start_time, end_time, 
                                duration_minutes, distance_km, delay_sec, incidents_count,
                                grade_score, notes, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _now(),
                entry.get("trip_id"),
                entry.get("route"),
                entry.get("bus_type"),
                entry.get("start_time"),
                entry.get("end_time"),
                entry.get("duration_minutes"),
                entry.get("distance_km"),
                entry.get("delay_sec"),
                entry.get("incidents_count"),
                entry.get("grade_score"),
                entry.get("notes"),
                json.dumps(entry.get("payload") or {}, ensure_ascii=False),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_logbook_entries(limit: int = 50) -> List[Dict[str, Any]]:
    """List logbook entries, newest first."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, ts, trip_id, route, bus_type, start_time, end_time, duration_minutes, distance_km, delay_sec, incidents_count, grade_score, notes, payload_json FROM logbook ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["payload"] = json.loads(item.pop("payload_json") or "{}")
            except Exception:
                item["payload"] = {}
            out.append(item)
        return out
    finally:
        conn.close()


def get_logbook_entry(entry_id: int) -> Optional[Dict[str, Any]]:
    """Get a single logbook entry by ID."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id, ts, trip_id, route, bus_type, start_time, end_time, duration_minutes, distance_km, delay_sec, incidents_count, grade_score, notes, payload_json FROM logbook WHERE id = ?",
            (entry_id,),
        ).fetchone()
        if not row:
            return None
        item = dict(row)
        try:
            item["payload"] = json.loads(item.pop("payload_json") or "{}")
        except Exception:
            item["payload"] = {}
        return item
    finally:
        conn.close()


def get_logbook_entries_by_trip(trip_id: str) -> List[Dict[str, Any]]:
    """Get all logbook entries for a specific trip."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, ts, trip_id, route, bus_type, start_time, end_time, duration_minutes, distance_km, delay_sec, incidents_count, grade_score, notes, payload_json FROM logbook WHERE trip_id = ? ORDER BY ts DESC",
            (trip_id,),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["payload"] = json.loads(item.pop("payload_json") or "{}")
            except Exception:
                item["payload"] = {}
            out.append(item)
        return out
    finally:
        conn.close()


def ensure_profile() -> Dict[str, Any]:
    _ensure_data_dir()
    if not PROFILE_PATH.exists():
        profile = deepcopy(DEFAULT_PROFILE)
        profile["created_at"] = _now()
        profile["updated_at"] = _now()
        save_profile(profile)
        return profile
    try:
        with PROFILE_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("profile not dict")
    except Exception:
        data = deepcopy(DEFAULT_PROFILE)
        data["created_at"] = _now()
    # normalize
    base = deepcopy(DEFAULT_PROFILE)
    base.update(data)
    if base.get("created_at") is None:
        base["created_at"] = _now()
    base["updated_at"] = base.get("updated_at") or _now()
    save_profile(base)
    return base


def load_profile() -> Dict[str, Any]:
    return ensure_profile()


def save_profile(profile: Dict[str, Any]) -> Dict[str, Any]:
    _ensure_data_dir()
    profile = deepcopy(profile)
    profile["updated_at"] = _now()
    with PROFILE_PATH.open("w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
    return profile


def reset_profile() -> Dict[str, Any]:
    profile = deepcopy(DEFAULT_PROFILE)
    profile["created_at"] = _now()
    profile["updated_at"] = _now()
    return save_profile(profile)


def update_profile_with_grade(grade: Dict[str, Any], trip_summary: Dict[str, Any], incidents: List[Dict[str, Any]]) -> Dict[str, Any]:
    profile = ensure_profile()
    profile["total_runs"] = int(profile.get("total_runs", 0)) + 1
    score = float(grade.get("score", 0))
    # running average
    prev_avg = profile.get("average_score")
    if prev_avg is None:
        profile["average_score"] = round(score, 2)
    else:
        n = profile["total_runs"]
        profile["average_score"] = round(((float(prev_avg) * (n - 1)) + score) / n, 2)

    profile["overall_rating"] = grade.get("rating") or profile.get("overall_rating")
    # merge recurring issues (keep unique, most recent first, cap 12)
    new_issues = [str(x).strip() for x in (grade.get("recurring_issues") or []) if str(x).strip()]
    existing = [str(x).strip() for x in (profile.get("recurring_issues") or []) if str(x).strip()]
    merged: List[str] = []
    for item in new_issues + existing:
        if item.lower() not in [m.lower() for m in merged]:
            merged.append(item)
    profile["recurring_issues"] = merged[:12]

    # strengths (optional, keep 6)
    new_strengths = [str(x).strip() for x in (grade.get("strengths") or []) if str(x).strip()]
    ex_strengths = [str(x).strip() for x in (profile.get("strengths") or []) if str(x).strip()]
    merged_s: List[str] = []
    for item in new_strengths + ex_strengths:
        if item.lower() not in [m.lower() for m in merged_s]:
            merged_s.append(item)
    profile["strengths"] = merged_s[:6]

    # incident history summary (cap 30)
    hist = list(profile.get("incident_history") or [])
    for inc in incidents[-5:]:
        hist.insert(
            0,
            {
                "ts": inc.get("ts", _now()),
                "type": inc.get("incident_type") or inc.get("type"),
                "note": inc.get("note") or (inc.get("payload") or {}).get("note", ""),
                "directive": inc.get("directive") or (inc.get("payload") or {}).get("directive"),
            },
        )
    profile["incident_history"] = hist[:30]

    profile["last_grade"] = {
        "ts": _now(),
        "score": grade.get("score"),
        "rating": grade.get("rating"),
        "summary": grade.get("summary"),
        "trip": {
            "route": trip_summary.get("route"),
            "bus_type": trip_summary.get("bus_type"),
            "delay_sec": trip_summary.get("delay_sec"),
            "reason": trip_summary.get("delay_reason"),
        },
    }
    profile["notes"] = grade.get("driver_file_note") or profile.get("notes")
    return save_profile(profile)
