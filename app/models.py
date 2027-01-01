"""Pydantic response and request schemas for the live train status API."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class TrainRunState(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    IN_TRANSIT = "IN_TRANSIT"
    ARRIVED = "ARRIVED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


class StationStatus(str, Enum):
    DEPARTED = "DEPARTED"
    AT_STATION = "AT_STATION"
    UPCOMING = "UPCOMING"


class DelaySeverity(str, Enum):
    ON_TIME = "ON_TIME"
    MINOR = "MINOR"
    MODERATE = "MODERATE"
    SEVERE = "SEVERE"


class StationStop(BaseModel):
    sequence: int
    station_code: str
    station_name: str
    state: str = ""
    distance_km: float = 0.0
    day: int = 1
    scheduled_arrival: str | None = None
    scheduled_departure: str | None = None
    expected_arrival: str | None = None
    expected_departure: str | None = None
    halt_minutes: int = 0
    delay_minutes: int = 0
    platform: str | None = None
    status: StationStatus = StationStatus.UPCOMING
    predicted_delay_minutes: int | None = None
    latitude: float | None = None
    longitude: float | None = None


class StationForecastPoint(BaseModel):
    station_code: str
    station_name: str
    distance_km: float
    predicted_delay_minutes: int
    lower_bound_minutes: int
    upper_bound_minutes: int


class DelayPrediction(BaseModel):
    model_version: str
    current_delay_minutes: int
    predicted_final_delay_minutes: int
    delay_delta_minutes: int = Field(
        description="Positive means delay is expected to grow; negative means expected recovery."
    )
    confidence: float = Field(ge=0.0, le=1.0)
    congestion_risk: str
    uncertainty_band_minutes: list[int] = Field(min_length=2, max_length=2)
    factors: list[str] = Field(default_factory=list)
    trajectory: list[StationForecastPoint] = Field(default_factory=list)


class RoutePoint(BaseModel):
    latitude: float
    longitude: float
    distance_km: float | None = None


class MapPosition(RoutePoint):
    kind: Literal["provider", "station", "estimate", "origin", "destination"]


class TrainLiveStatus(BaseModel):
    train_number: str
    train_name: str
    train_type: str = "Express"
    source_code: str
    source_name: str
    destination_code: str
    destination_name: str
    journey_date: str
    run_state: TrainRunState = TrainRunState.UNKNOWN
    delay_severity: DelaySeverity = DelaySeverity.ON_TIME
    current_delay_minutes: int = 0
    average_speed_kmph: float = 0.0
    reported_speed_kmph: float | None = None
    current_station_code: str | None = None
    current_station_name: str | None = None
    next_station_code: str | None = None
    next_station_name: str | None = None
    next_station_eta: str | None = None
    next_station_platform: str | None = None
    status_message: str = ""
    distance_covered_km: float = 0.0
    total_distance_km: float = 0.0
    progress_pct: float = 0.0
    coach_position: str | None = None
    last_updated_ist: str
    data_source: str
    is_demo: bool = False
    cached: bool = False
    cache_expires_in_seconds: int = 0
    tracking_mode: str = "on_demand"
    warning: str | None = None
    stops: list[StationStop] = Field(default_factory=list)
    map_position: MapPosition | None = None
    track_source: str | None = None
    map_path: list[RoutePoint] = Field(default_factory=list)
    prediction: DelayPrediction | None = None


class TrainSummary(BaseModel):
    train_number: str
    train_name: str
    train_type: str
    source_code: str
    source_name: str
    destination_code: str
    destination_name: str
    total_distance_km: float
    runs_on: list[str] = Field(default_factory=list)
    is_featured: bool = False


class SearchResponse(BaseModel):
    query: str
    count: int
    results: list[TrainSummary]


class StationOption(BaseModel):
    code: str
    name: str
    state: str = ""


class StationSearchResponse(BaseModel):
    query: str
    count: int
    results: list[StationOption]


class BetweenTrainItem(BaseModel):
    train_number: str
    train_name: str
    train_type: str = "Express"
    from_code: str
    from_name: str
    departure_time: str
    from_day: int = 1
    to_code: str
    to_name: str
    arrival_time: str
    to_day: int = 1
    distance_km: float = 0.0
    duration_minutes: int = 0
    halts_between: int = 0
    runs_on: list[str] = Field(default_factory=list)


class BetweenStationsResponse(BaseModel):
    from_code: str
    from_name: str
    to_code: str
    to_name: str
    journey_date: str | None = None
    count: int
    data_source: str
    is_demo: bool = False
    cached: bool = False
    trains: list[BetweenTrainItem] = Field(default_factory=list)


class AskHistoryTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=600)


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=400)
    journey_date: str | None = None
    train_number: str | None = Field(default=None, description="Active train context for follow-up questions")
    history: list[AskHistoryTurn] = Field(default_factory=list, description="Recent conversation turns")
    language: str = Field(default="en", pattern="^(en|hi)$", description="Response language: 'en' or 'hi'")


class AskResponse(BaseModel):
    policy_url: str | None = None
    journey_options: list[BetweenTrainItem] = Field(default_factory=list)
    service_date: str | None = None
    question: str
    intent: str
    answer: str
    answer_source: str
    matched_train_number: str | None = None
    matched_station_code: str | None = None
    live_status: TrainLiveStatus | None = None
    suggestions: list[TrainSummary] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str
    version: str
    provider: str
    is_demo_default: bool
    llm_provider: str
    delay_model_version: str
    cache_entries: int
    cache_stats: dict[str, Any] = Field(default_factory=dict)
    telemetry: dict[str, Any]
    server_time_ist: str
