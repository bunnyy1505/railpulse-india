"""Orchestrates live rail providers with quota-optimal on-demand caching:

1. Adaptive state-aware TTL (2m IN_TRANSIT, 10m NOT_STARTED, 1h ARRIVED/CANCELLED)
2. Singleflight request coalescing (concurrent requests share 1 upstream call)
3. Minimum refresh cooldown (prevents ?refresh=true spam from exhausting quotas)
4. Stale-while-error fallback (serves last real cached response during 429/timeout)
"""

from __future__ import annotations

import asyncio

from app.config import Settings
from app.data.stations import resolve_station_code, search_stations as search_local_stations
from app.models import BetweenStationsResponse, StationOption, TrainLiveStatus, TrainRunState, TrainSummary
from app.providers.base import LiveRailProvider, ProviderError
from app.providers.demo import DemoRailProvider
from app.providers.railradar import RailRadarProvider
from app.providers.railway_engine import RailwayEngineProvider
from app.providers.rapidapi import RapidApiIRCTCProvider
from app.services.cache import TTLCache
from app.services.delay_predictor import DelayPredictor
from app.services.telemetry import TelemetryStore
from app.services.train_map import prepare_map


class RailService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.cache: TTLCache[TrainLiveStatus] = TTLCache(
            ttl_seconds=settings.cache_ttl_seconds,
            stale_ttl_seconds=settings.stale_if_error_ttl_seconds,
        )
        self.predictor = DelayPredictor(model_path=settings.delay_model_path)
        self.telemetry = TelemetryStore(
            settings.telemetry_db_path, settings.enable_telemetry, settings.telemetry_database_url
        )
        self.demo_provider = DemoRailProvider()
        self.primary_provider: LiveRailProvider = self._build_primary_provider(settings)
        self._inflight: dict[str, asyncio.Future[TrainLiveStatus]] = {}
        self._inflight_lock = asyncio.Lock()
        self.upstream_calls = 0
        self.coalesced_requests = 0

    def _build_primary_provider(self, settings: Settings) -> LiveRailProvider:
        if settings.active_provider_name == "railradar" and settings.railradar_api_key:
            return RailRadarProvider(
                api_key=settings.railradar_api_key,
                base_url=settings.railradar_base_url,
                timeout=settings.railradar_timeout_seconds,
                route_cache_ttl_seconds=settings.route_cache_ttl_seconds,
            )
        if settings.active_provider_name == "railway_engine" and settings.railway_engine_api_key:
            return RailwayEngineProvider(
                api_key=settings.railway_engine_api_key,
                base_url=settings.railway_engine_base_url,
                timeout=settings.railway_engine_timeout_seconds,
                route_cache_ttl_seconds=settings.route_cache_ttl_seconds,
            )
        if settings.active_provider_name == "rapidapi" and settings.rapidapi_key:
            return RapidApiIRCTCProvider(
                api_key=settings.rapidapi_key,
                host=settings.rapidapi_host,
                timeout=settings.rapidapi_timeout_seconds,
            )
        return self.demo_provider

    def _ttl_for_state(self, state: TrainRunState) -> int:
        if state == TrainRunState.NOT_STARTED:
            return self.settings.cache_not_started_ttl_seconds
        if state in {TrainRunState.ARRIVED, TrainRunState.CANCELLED}:
            return self.settings.cache_arrived_ttl_seconds
        return self.settings.cache_ttl_seconds

    def get_cache_stats(self) -> dict[str, object]:
        base = self.cache.stats()
        route_entries = 0
        route_hits = 0
        if isinstance(self.primary_provider, (RailRadarProvider, RailwayEngineProvider)):
            route_entries = self.primary_provider.route_cache.size()
            route_hits = self.primary_provider.route_cache.hits
        saved = base["hits"] + base["stale_hits"] + self.coalesced_requests + route_hits
        return {
            **base,
            "entries": self.cache.size(),
            "route_cache_entries": route_entries,
            "coalesced": self.coalesced_requests,
            "upstream_calls": self.upstream_calls,
            "saved_calls": saved,
            "default_ttl_seconds": self.settings.cache_ttl_seconds,
            "refresh_cooldown_seconds": self.settings.min_refresh_cooldown_seconds,
        }

    async def search_trains(self, query: str, limit: int = 10) -> list[TrainSummary]:
        return await self.primary_provider.search_trains(query, limit=limit)

    async def search_stations(self, query: str, limit: int = 8) -> list[StationOption]:
        local = [StationOption(code=m.code, name=m.name, state=m.state) for m in search_local_stations(query, limit=limit)]
        cleaned = query.strip()
        if len(cleaned) < 2:
            return local[:limit]
        # Query live all-India station directory (24h cached) and merge unique matches.
        try:
            remote = await self.primary_provider.search_stations(cleaned, limit=limit)
        except ProviderError:
            remote = []
        if not remote:
            return local[:limit]
        merged: list[StationOption] = []
        seen: set[str] = set()
        for item in (*local, *remote):
            if item.code not in seen:
                seen.add(item.code)
                merged.append(item)
            if len(merged) >= limit:
                break
        return merged

    async def find_trains_between(
        self,
        from_station: str,
        to_station: str,
        journey_date: str | None = None,
    ) -> BetweenStationsResponse:
        src = resolve_station_code(from_station)
        dst = resolve_station_code(to_station)
        try:
            return await self.primary_provider.find_trains_between(src, dst, journey_date=journey_date)
        except ProviderError as exc:
            if exc.status_code == 501 or (
                self.settings.allow_demo_fallback
                and self.primary_provider.name != "demo"
                and exc.status_code in {429, 502, 503, 504}
            ):
                fallback = await self.demo_provider.find_trains_between(src, dst, journey_date=journey_date)
                return fallback.model_copy(update={"data_source": "demo_fallback"})
            raise

    async def get_live_status(
        self,
        train_number: str,
        journey_date: str | None = None,
        bypass_cache: bool = False,
    ) -> TrainLiveStatus:
        cleaned = train_number.strip()
        cache_key = f"{cleaned}:{journey_date or 'auto'}"

        # Always check cache first; even ?refresh=true respects the minimum cooldown window.
        cached, remaining_ttl = self.cache.get_with_meta(cache_key)
        if cached is not None:
            age = self.cache.get_age_seconds(cache_key)
            within_cooldown = age is not None and age < self.settings.min_refresh_cooldown_seconds
            if not bypass_cache or within_cooldown:
                return cached.model_copy(
                    update={
                        "cached": True,
                        "cache_expires_in_seconds": remaining_ttl,
                        "tracking_mode": "on_demand",
                    }
                )

        # Singleflight coalescing: concurrent misses for the same train share one upstream request.
        async with self._inflight_lock:
            existing = self._inflight.get(cache_key)
            if existing is not None:
                self.coalesced_requests += 1
                is_owner = False
            else:
                loop = asyncio.get_running_loop()
                existing = loop.create_future()
                self._inflight[cache_key] = existing
                is_owner = True

        if not is_owner:
            shared = await asyncio.shield(existing)
            return shared.model_copy(
                update={
                    "cached": True,
                    "cache_expires_in_seconds": max(1, self.settings.cache_ttl_seconds),
                    "tracking_mode": "on_demand",
                }
            )

        try:
            status = await self._fetch_and_enrich(cleaned, journey_date, cache_key)
            existing.set_result(status)
            return status
        except Exception as exc:
            existing.set_exception(exc)
            raise
        finally:
            async with self._inflight_lock:
                self._inflight.pop(cache_key, None)

    async def _fetch_and_enrich(
        self,
        train_number: str,
        journey_date: str | None,
        cache_key: str,
    ) -> TrainLiveStatus:
        try:
            self.upstream_calls += 1
            status = await self.primary_provider.get_live_status(train_number, journey_date=journey_date)
        except ProviderError as exc:
            # Prefer last real cached response over failing or switching to demo when upstream blips.
            stale = self.cache.get_stale(cache_key)
            if stale is not None and exc.status_code in {429, 502, 503, 504}:
                return stale.model_copy(
                    update={
                        "cached": True,
                        "cache_expires_in_seconds": 0,
                        "tracking_mode": "on_demand",
                        "warning": f"Serving last cached position ({exc.message}).",
                    }
                )
            if (
                self.settings.allow_demo_fallback
                and self.primary_provider.name != "demo"
                and exc.status_code in {429, 502, 503, 504}
            ):
                status = await self.demo_provider.get_live_status(train_number, journey_date=journey_date)
                status = status.model_copy(
                    update={
                        "data_source": "demo_fallback",
                        "warning": f"Live feed unavailable ({exc.message}). Showing simulated IST status.",
                    }
                )
            else:
                raise

        prepare_map(status)
        status.prediction = self.predictor.predict(status)
        status.cached = False
        status.tracking_mode = "on_demand"

        ttl = self._ttl_for_state(status.run_state)
        status.cache_expires_in_seconds = ttl
        self.cache.set(cache_key, status, ttl_seconds=ttl)
        await asyncio.to_thread(self.telemetry.record, status)
        return status
