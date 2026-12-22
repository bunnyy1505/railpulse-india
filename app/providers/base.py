"""Abstract provider interface and shared errors for live Indian Railways feeds."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import BetweenStationsResponse, DelaySeverity, StationOption, TrainLiveStatus, TrainSummary


class ProviderError(Exception):
    """Base error raised by a rail data provider."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class TrainNotFoundError(ProviderError):
    """Raised when the requested train number cannot be found."""

    def __init__(self, train_number: str) -> None:
        super().__init__(f"Train {train_number} was not found.", status_code=404)
        self.train_number = train_number


def classify_delay(delay_minutes: int) -> DelaySeverity:
    if delay_minutes <= 5:
        return DelaySeverity.ON_TIME
    if delay_minutes <= 20:
        return DelaySeverity.MINOR
    if delay_minutes <= 60:
        return DelaySeverity.MODERATE
    return DelaySeverity.SEVERE


class LiveRailProvider(ABC):
    """Pluggable interface implemented by live API and demo providers."""

    name: str

    @abstractmethod
    async def search_trains(self, query: str, limit: int = 10) -> list[TrainSummary]:
        """Search trains by number, name, or route."""

    @abstractmethod
    async def get_live_status(self, train_number: str, journey_date: str | None = None) -> TrainLiveStatus:
        """Fetch live running status for a 5-digit train number and optional YYYY-MM-DD journey date."""

    async def search_stations(self, query: str, limit: int = 8) -> list[StationOption]:
        """Optional: live station search across all Indian Railways junctions."""
        return []

    async def find_trains_between(
        self,
        from_code: str,
        to_code: str,
        journey_date: str | None = None,
    ) -> BetweenStationsResponse:
        """Optional: find trains running from boarding station to destination station."""
        raise ProviderError("Trains-between-stations is not supported by this provider.", status_code=501)
