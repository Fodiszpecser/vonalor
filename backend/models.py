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
    target_stop: str = Field(min_length=1, max_length=120)


class IncidentRequest(BaseModel):
    incident_type: IncidentType
    custom_incident: str = ""
    note: str = ""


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


def as_dict(model: BaseModel) -> Dict[str, Any]:
    return model.model_dump(exclude_none=True)
