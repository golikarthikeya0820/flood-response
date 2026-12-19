"""Pydantic schemas for API validation and clear response contracts."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


SourceType = Literal[
    "official_sensor",
    "emergency_helpline",
    "field_team",
    "citizen",
    "social_media",
]

LocationStatus = Literal["verified", "approximate", "unknown"]
SeverityLevel = Literal["critical", "high", "medium", "low", "unknown"]


class ReportCreateRequest(BaseModel):
    reporter_label: str = Field(..., min_length=2, max_length=120)
    source_type: SourceType = "citizen"
    raw_text: str = Field(..., min_length=10, max_length=3000)
    area_name: Optional[str] = Field(default=None, max_length=120)
    location_text: Optional[str] = Field(default=None, max_length=240)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_is_verified: bool = Field(
        default=False,
        description="Set true only when coordinates come from a verified GPS/official source.",
    )
    reported_people_affected: Optional[int] = Field(default=None, ge=0, le=50000)
    reported_water_depth_m: Optional[float] = Field(default=None, ge=0.0, le=20.0)
    reported_severity: Optional[SeverityLevel] = None
    has_vulnerable_groups: bool = False
    has_medical_emergency: bool = False


class VerifyLocationRequest(BaseModel):
    officer_name: str = Field(..., min_length=2, max_length=120)
    area_name: str = Field(..., min_length=2, max_length=120)
    location_text: str = Field(..., min_length=3, max_length=240)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    verification_note: str = Field(..., min_length=5, max_length=500)


class AllocationDecisionRequest(BaseModel):
    officer_name: str = Field(..., min_length=2, max_length=120)
    decision_note: str = Field(default="", max_length=500)


class ResourceReleaseRequest(BaseModel):
    officer_name: str = Field(..., min_length=2, max_length=120)
    note: str = Field(default="Simulated mission completed; unit back on standby.", max_length=500)


class ResourceStatusUpdateRequest(BaseModel):
    status: Literal["available", "busy"]
    officer_name: str = Field(default="Duty Officer", min_length=2, max_length=120)
    note: str = Field(default="", max_length=300)


class EnRouteStopRequest(BaseModel):
    description: str = Field(..., min_length=6, max_length=2000)
    area_name: str = Field(default="", max_length=120)
    location_text: Optional[str] = Field(default=None, max_length=240)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    location_is_verified: bool = False
    people_count: int = Field(default=0, ge=0, le=500)
    severity: Optional[SeverityLevel] = None
    notes: str = Field(default="", max_length=500)
    officer_name: str = Field(default="Duty Officer", min_length=2, max_length=120)
    current_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    current_lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class EnRouteStopDecisionRequest(BaseModel):
    officer_name: str = Field(default="Duty Officer", min_length=2, max_length=120)
    decision_note: str = Field(default="", max_length=400)
    current_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    current_lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class ShelterRecommendRequest(BaseModel):
    onboard_people: Optional[int] = Field(default=None, ge=0, le=500)
    current_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    current_lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class StartShelterTransportRequest(BaseModel):
    shelter_id: str = Field(..., min_length=2, max_length=64)
    onboard_people: int = Field(..., ge=1, le=500)
    officer_name: str = Field(default="Duty Officer", min_length=2, max_length=120)
    current_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    current_lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class ShelterDropoffRequest(BaseModel):
    officer_name: str = Field(default="Duty Officer", min_length=2, max_length=120)
    note: str = Field(default="Rescued people checked in safely at shelter (simulated).", max_length=400)


class CitizenRegisterRequest(BaseModel):
    name: str = Field(default="", max_length=120)
    mobile: str = Field(default="", max_length=254)
    email: Optional[str] = Field(default=None, max_length=254)
    password: Optional[str] = Field(default=None, max_length=128)


class CitizenLoginRequest(BaseModel):
    name: str = Field(default="", max_length=120)
    mobile: str = Field(default="", max_length=254)
    email: Optional[str] = Field(default=None, max_length=254)


class AdminLoginRequest(BaseModel):
    email: str = Field(default="", max_length=254)
    password: Optional[str] = Field(default="", max_length=128)


class LiveGpsUpdateRequest(BaseModel):
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    accuracy_m: Optional[float] = Field(default=None, ge=0.0, le=50000.0)
    recorded_at: Optional[str] = Field(default=None, max_length=64)


class SensorCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    area_name: str = Field(..., min_length=2, max_length=120)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    water_depth_cm: float = Field(default=0, ge=0, le=2000)
    critical_threshold_cm: float = Field(default=120, ge=10, le=2000)
    status: Literal["online", "offline"] = "online"
    is_simulated: bool = True


class SensorUpdateRequest(BaseModel):
    water_depth_cm: Optional[float] = Field(default=None, ge=0, le=2000)
    critical_threshold_cm: Optional[float] = Field(default=None, ge=10, le=2000)
    status: Optional[Literal["online", "offline"]] = None


class CallRequestCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    mobile: str = Field(..., min_length=8, max_length=20)
    location_text: Optional[str] = Field(default=None, max_length=240)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    description: str = Field(..., min_length=5, max_length=1500)
    people_count: int = Field(default=1, ge=1, le=500)
    has_vulnerable_groups: bool = False
    has_medical_emergency: bool = False


class CallRequestStatusUpdate(BaseModel):
    status: Literal["NEW", "REVIEWING", "CONTACTED", "RESOLVED"]


class EmergencyCallReportRequest(BaseModel):
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    accuracy_m: Optional[float] = Field(default=None, ge=0.0, le=50000.0)
    gps_status: Literal["GPS CAPTURED", "GPS UNAVAILABLE"] = "GPS UNAVAILABLE"
    captured_at: Optional[str] = Field(default=None, max_length=64)
