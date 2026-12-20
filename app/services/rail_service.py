"""Orchestrates live rail providers, TTL caching, AI delay prediction, and telemetry logging."""

from __future__ import annotations

from app.config import Settings
from app.models import TrainLiveStatus, TrainSummary
from app.providers.base import LiveRailProvider, ProviderError
from app.providers.demo import DemoRailProvider
from app.providers.railway_engine import RailwayEngineProvider
from app.providers.rapidapi import RapidApiIRCTCProvider
from app.services.cache import TTLCache
from app.services.delay_predictor import DelayPredictor
from app.services.telemetry import TelemetryStore


class RailService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.cache: TTLCache[TrainLiveStatus] = TTLCache(ttl_seconds=settings.cache_ttl_seconds)
        self.predictor = DelayPredictor(model_path=settings.delay_model_path)
        self.telemetry = TelemetryStore(db_path=settings.telemetry_db_path, enabled=settings.enable_telemetry)
        self.demo_provider = DemoRailProvider()
        self.primary_provider: LiveRailProvider = self._build_primary_provider(settings)

    def _build_primary_provider(self, settings: Settings) -> LiveRailProvider:
        if settings.active_provider_name == "railway_engine" and settings.railway_engine_api_key:
            return RailwayEngineProvider(
                api_key=settings.railway_engine_api_key,
                base_url=settings.railway_engine_base_url,
                timeout=settings.railway_engine_timeout_seconds,
            )
        if settings.active_provider_name == "rapidapi" and settings.rapidapi_key:
            return RapidApiIRCTCProvider(
                api_key=settings.rapidapi_key,
                host=settings.rapidapi_host,
                timeout=settings.rapidapi_timeout_seconds,
            )
        return self.demo_provider

    async def search_trains(self, query: str, limit: int = 10) -> list[TrainSummary]:
        return await self.primary_provider.search_trains(query, limit=limit)

    async def get_live_status(
        self,
        train_number: str,
        journey_date: str | None = None,
        bypass_cache: bool = False,
    ) -> TrainLiveStatus:
        cleaned = train_number.strip()
        cache_key = f"{cleaned}:{journey_date or 'auto'}"

        if not bypass_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached.model_copy(update={"cached": True})

        try:
            status = await self.primary_provider.get_live_status(cleaned, journey_date=journey_date)
        except ProviderError as exc:
            if (
                self.settings.allow_demo_fallback
                and self.primary_provider.name != "demo"
                and exc.status_code in {429, 502, 503, 504}
            ):
                status = await self.demo_provider.get_live_status(cleaned, journey_date=journey_date)
                status = status.model_copy(
                    update={
                        "data_source": "demo_fallback",
                        "warning": f"Live feed unavailable ({exc.message}). Showing simulated IST status.",
                    }
                )
            else:
                raise

        status.prediction = self.predictor.predict(status)
        status.cached = False

        self.cache.set(cache_key, status)
        self.telemetry.record(status)
        return status
