from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

DelayReason = Literal["TRAFFIC", "SLOW_DRIVING"]
IncidentType = Literal[
    "BREAKDOWN", "DOOR_FAILURE", "ELECTRONICS_FAILURE",
    "CRASH", "ROUTE_CLOSED", "CUSTOM",
]


class DelayReasonRequest(BaseModel):
    reason: DelayReason


class CustomStopRequest(BaseModel):
    target_stop: str = Field(max_length=120)


class IncidentRequest(BaseModel):
    incident_type: IncidentType
    custom_incident: str = ""
    note: str = ""
    force: bool = False  # Bypass incident cooldown


class WarningResolveRequest(BaseModel):
    action: str = ""


class ProfileResetRequest(BaseModel):
    confirm: bool = False


class GradeRequest(BaseModel):
    reason: str = "manual"


class Thresholds(BaseModel):
    early_threshold_sec: float = -90
    hard_brake_mps2: float = -2.8
    hard_accel_mps2: float = 2.5
    high_lateral_g: float = 0.35


class ConfigUpdateRequest(BaseModel):
    nvidia_api_key: Optional[str] = None
    nvidia_base_url: Optional[str] = None
    nvidia_model: Optional[str] = None
    reasoning_effort: Optional[str] = None
    app_lang: Optional[Literal["hu", "en"]] = None
    host: Optional[str] = None
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    udp_port: Optional[int] = Field(default=None, ge=1, le=65535)
    thresholds: Optional[Thresholds] = None


class GenericRequest(BaseModel):
    payload: Dict[str, Any] = Field(default_factory=dict)
    reason: str = ""
    id: str = ""
    action: str = ""


# Logbook models
class LogbookEntryCreate(BaseModel):
    trip_id: Optional[str] = None
    route: Optional[str] = None
    bus_type: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    duration_minutes: Optional[int] = None
    distance_km: Optional[float] = None
    delay_sec: Optional[float] = None
    incidents_count: Optional[int] = None
    grade_score: Optional[int] = None
    notes: str = ""
    payload: Optional[Dict[str, Any]] = None


class LogbookEntryUpdate(BaseModel):
    notes: Optional[str] = None
    payload: Optional[Dict[str, Any]] = None


class LogbookEntryResponse(BaseModel):
    id: int
    ts: float
    trip_id: Optional[str] = None
    route: Optional[str] = None
    bus_type: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    duration_minutes: Optional[int] = None
    distance_km: Optional[float] = None
    delay_sec: Optional[float] = None
    incidents_count: Optional[int] = None
    grade_score: Optional[int] = None
    notes: str = ""
    payload: Dict[str, Any] = {}


def as_dict(model: BaseModel) -> Dict[str, Any]:
    return model.model_dump(exclude_none=True)
