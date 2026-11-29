"""Shared data contracts (schema 1.0).

Mirrors `frontend/src/types/contracts.ts`; change both together. Every timestamp is an aware
UTC datetime and serialises as ISO-8601 with a `Z` suffix. All telemetry in this project is
SYNTHETIC; nothing here describes a real vehicle.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    model_validator,
)

SCHEMA_VERSION = "1.0"


def _to_utc(v: datetime) -> datetime:
    if v.tzinfo is None:
        raise ValueError("timestamp must include a timezone (use UTC, e.g. 2026-11-28T10:00:00Z)")
    return v.astimezone(UTC)


def iso_z(v: datetime) -> str:
    return v.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


UtcDatetime = Annotated[datetime, AfterValidator(_to_utc), PlainSerializer(iso_z, return_type=str)]

RiskState = Literal["NORMAL", "WATCH", "CRITICAL", "SENSOR_FAULT", "RECOVERING"]
Confidence = Literal["high", "medium", "low"]
DataQuality = Literal["good", "degraded", "poor"]
OperatingMode = Literal["riding", "parked", "charging"]
SensorStatus = Literal["ok", "degraded", "fault"]
EvidenceSignal = Literal[
    "temperature_slope",
    "temperature_spread",
    "voltage_deviation",
    "idle_heating",
    "high_absolute_temperature",
    "bms_fault",
    "data_quality",
]
RecommendedAction = Literal[
    "CONTINUE_MONITORING",
    "INSPECT_AND_OPERATE_CONSERVATIVELY",
    "URGENT_SAFE_STOP_AND_INSPECT",
    "REQUEST_STOP_CHARGING_SIMULATED",
    "INSPECT_SENSORS_VISIBILITY_LOST",
    "MONITOR_RECOVERY",
]
IncidentEventKind = Literal[
    "opened",
    "escalated",
    "de_escalated",
    "recovering",
    "closed",
    "acknowledged",
    "sensor_fault",
    "rider_warned",
    "rider_acknowledged",
    "rider_unresponsive",
    "rider_messaged",
]
RiderAlertLevel = Literal["critical", "advisory", "monitoring_unavailable", "cleared"]
RiderStatus = Literal["warned", "acknowledged", "unresponsive"]
Role = Literal["admin", "operator", "viewer", "rider"]
StaffRole = Literal["admin", "operator", "viewer"]

# Lower number = more urgent; used for fleet sorting.
STATE_PRIORITY: dict[str, int] = {"CRITICAL": 0, "WATCH": 1, "SENSOR_FAULT": 2, "RECOVERING": 3, "NORMAL": 4}


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- telemetry


class TelemetryPacket(Model):
    """One battery reading. `None` means "not measured" and is never replaced by 0."""

    schema_version: Literal["1.0"] = "1.0"
    vehicle_id: str = Field(min_length=1, max_length=64)
    pack_id: str = Field(min_length=1, max_length=64)
    timestamp: UtcDatetime
    sequence: int = Field(ge=0)
    max_cell_temp_c: float | None
    min_cell_temp_c: float | None
    cell_voltage_delta_v: float | None
    current_a: float
    soc_pct: float = Field(ge=0, le=100)
    ambient_temp_c: float
    # Per cell-group arrays (index = group G1..Gn). Needed for localization.
    cell_temps_c: list[float | None] | None = None
    cell_voltages_v: list[float | None] | None = None
    pack_voltage_v: float
    charging: bool
    operating_mode: OperatingMode
    sensor_status: SensorStatus
    bms_fault: bool = False
    synthetic: bool = True

    @model_validator(mode="after")
    def _min_le_max(self) -> TelemetryPacket:
        lo, hi = self.min_cell_temp_c, self.max_cell_temp_c
        if lo is not None and hi is not None and lo > hi:
            raise ValueError("min_cell_temp_c is greater than max_cell_temp_c")
        t, v = self.cell_temps_c, self.cell_voltages_v
        if t is not None and v is not None and len(t) != len(v):
            raise ValueError("cell_temps_c and cell_voltages_v must have the same number of groups")
        return self


class VehiclePosition(Model):
    """Where a vehicle is (vortex_vehicle_positions). Kept apart from TelemetryPacket so the
    risk engine's contract is unchanged. SIMULATED positions in Kolkata for the demo."""

    vehicle_id: str = Field(min_length=1, max_length=64)
    timestamp: UtcDatetime
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    speed_kmh: float = Field(ge=0, le=200)
    heading_deg: float = Field(ge=0, le=360)
    mode: OperatingMode
    place: str | None = None
    route: str | None = None
    synthetic: bool = True


class RejectedPacket(Model):
    """Published to the rejected topic: what was wrong, never silently dropped."""

    received_at: UtcDatetime
    vehicle_id: str | None
    reasons: list[str]
    raw: str = Field(max_length=8192)


# ---------------------------------------------------------------- decisions


class FeatureSet(Model):
    vehicle_id: str
    computed_at: UtcDatetime
    window_s: float
    valid_points: int
    coverage: float
    max_cell_temp_c: float | None
    min_cell_temp_c: float | None
    temp_slope_c_per_min: float | None
    temp_spread_c: float | None
    spread_slope_c_per_min: float | None
    voltage_spread_v: float | None
    max_voltage_residual_v: float | None
    voltage_outlier_group: str | None
    hottest_group: str | None
    hottest_group_slope_c_per_min: float | None
    ambient_adjusted_rise_c: float | None
    idle: bool | None
    idle_duration_s: float | None
    idle_slope_c_per_min: float | None
    group_temps_c: list[float | None] | None
    group_slopes_c_per_min: list[float | None] | None
    voltage_residuals_v: list[float | None] | None
    gap_packets: int
    current_a: float | None
    ambient_temp_c: float | None
    soc_pct: float | None
    charging: bool | None
    data_quality: DataQuality
    quality_flags: list[str]


class Evidence(Model):
    signal: EvidenceSignal
    value: float | None
    unit: str
    threshold: float | None
    window_s: float | None
    persisted_s: float | None
    contribution: int
    group_id: str | None
    description: str


class Localization(Model):
    group_id: str | None
    basis: str


class RiskDecision(Model):
    vehicle_id: str
    risk_state: RiskState
    previous_state: RiskState | None
    state_changed: bool
    risk_score: int = Field(ge=0, le=100)
    confidence: Confidence
    data_quality: DataQuality
    evidence: list[Evidence]
    localization: Localization
    recommended_action: RecommendedAction
    explanation: str
    features: FeatureSet | None
    source_sequence: int | None
    event_timestamp: UtcDatetime | None
    created_at: UtcDatetime
    synthetic: bool = True


# ---------------------------------------------------------------- incidents & health


class Incident(Model):
    incident_id: str
    vehicle_id: str
    opened_at: UtcDatetime
    last_updated_at: UtcDatetime
    state: RiskState
    peak_state: RiskState
    score: int
    peak_score: int
    confidence: Confidence
    data_quality: DataQuality
    evidence: list[Evidence]
    localization_basis: str
    localization_group_id: str | None
    recommended_action: RecommendedAction
    acknowledged_by: str | None = None
    acknowledged_at: UtcDatetime | None = None
    closed_at: UtcDatetime | None = None
    source_event_sequence: int | None = None
    # Rider warning (SIMULATED rider app): set when a Critical warning was sent to the rider.
    rider_status: RiderStatus | None = None
    rider_warned_at: UtcDatetime | None = None
    rider_acknowledged_at: UtcDatetime | None = None
    synthetic: bool = True


class IncidentEvent(Model):
    event_id: str
    incident_id: str
    vehicle_id: str
    kind: IncidentEventKind
    at: UtcDatetime
    state: RiskState | None
    score: int | None
    actor: str | None = None
    actor_user_id: str | None = None
    note: str | None = None


class SystemHealth(Model):
    stream_mode: Literal["local", "condense"]
    events_per_s: float
    accepted_total: int
    rejected_total: int
    duplicate_total: int
    late_total: int
    stale_vehicles: list[str]
    stream_lag_ms: float | None
    alert_latency_p50_ms: float | None
    alert_latency_p95_ms: float | None
    at: UtcDatetime


# ---------------------------------------------------------------- rider warnings (SIMULATED)


class RiderAlert(Model):
    """Published by the rider notifier to vortex_rider_alerts. Advisory only: it tells the rider
    to get to safety; it never commands the vehicle or overrides the BMS."""

    alert_id: str
    vehicle_id: str
    level: RiderAlertLevel
    title: str
    message: str
    steps: list[str]
    requires_ack: bool
    risk_state: RiskState
    risk_score: int
    group_id: str | None
    decision_created_at: UtcDatetime
    created_at: UtcDatetime
    simulated: bool = True
    synthetic: bool = True


class RiderAlertView(Model):
    """A rider alert plus what happened to it after delivery (backend read model)."""

    alert: RiderAlert
    delivered_at: UtcDatetime
    acknowledged_at: UtcDatetime | None = None
    acknowledged_by: str | None = None
    unresponsive_at: UtcDatetime | None = None
    superseded_at: UtcDatetime | None = None
    reminded_at: UtcDatetime | None = None  # Critical warning pushed again (not yet acknowledged)
    incident_id: str | None = None


# ---------------------------------------------------------------- live feed messages


class VehicleStateMsg(Model):
    type: Literal["vehicle_state"] = "vehicle_state"
    decision: RiskDecision
    sent_at: UtcDatetime


class IncidentMsg(Model):
    type: Literal["incident_opened", "incident_updated"]
    incident: Incident
    event: IncidentEvent | None
    sent_at: UtcDatetime


class AckMsg(Model):
    type: Literal["ack"] = "ack"
    incident: Incident
    event: IncidentEvent
    sent_at: UtcDatetime


class RiderAlertMsg(Model):
    type: Literal["rider_alert"] = "rider_alert"
    rider_alert: RiderAlertView
    sent_at: UtcDatetime


class HealthMsg(Model):
    type: Literal["system_health"] = "system_health"
    health: SystemHealth
    sent_at: UtcDatetime


# ---------------------------------------------------------------- REST read models


class VehicleSummary(Model):
    vehicle_id: str
    risk_state: RiskState
    risk_score: int
    confidence: Confidence
    data_quality: DataQuality
    recommended_action: RecommendedAction
    localization: Localization
    explanation: str
    max_cell_temp_c: float | None
    temp_spread_c: float | None
    temp_slope_c_per_min: float | None
    soc_pct: float | None
    current_a: float | None
    charging: bool | None
    ambient_temp_c: float | None
    last_packet_at: UtcDatetime | None
    last_packet_age_s: float | None
    open_incident_id: str | None
    incident_acknowledged: bool
    synthetic: bool
    updated_at: UtcDatetime


class HistoryPoint(Model):
    t: UtcDatetime
    max_cell_temp_c: float | None
    min_cell_temp_c: float | None
    group_temps_c: list[float | None] | None
    group_voltages_v: list[float | None] | None
    voltage_residuals_v: list[float | None] | None
    current_a: float | None
    soc_pct: float | None
    ambient_temp_c: float | None
    charging: bool | None
    temp_slope_c_per_min: float | None
    temp_spread_c: float | None
    risk_score: int
    risk_state: RiskState


class VehicleDetail(Model):
    summary: VehicleSummary
    decision: RiskDecision | None
    latest_packet: TelemetryPacket | None
    open_incident: Incident | None


class RiderInbox(Model):
    """What the SIMULATED rider app shows for one vehicle."""

    vehicle_id: str
    current: RiderAlertView | None
    recent: list[RiderAlertView]
    ack_timeout_s: int


class MyVehicle(Model):
    """A vehicle as its assigned rider sees it."""

    summary: VehicleSummary
    decision: RiskDecision | None
    rider_alert: RiderAlertView | None


class IncidentDetail(Model):
    incident: Incident
    events: list[IncidentEvent]


def utcnow() -> datetime:
    """Wall clock for services only. The risk engine never calls this."""
    return datetime.now(UTC)
