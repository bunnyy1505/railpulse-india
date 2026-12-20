"""Tests for quota-optimal on-demand caching, coalescing, adaptive TTL, and stale fallback."""

from __future__ import annotations

import asyncio
import unittest
from datetime import datetime
from pathlib import Path

from app.config import IST, Settings
from app.models import TrainLiveStatus, TrainRunState, TrainSummary
from app.providers.base import LiveRailProvider, ProviderError
from app.services.rail_service import RailService


class CountingStubProvider(LiveRailProvider):
    name = "stub"

    def __init__(self, run_state: TrainRunState = TrainRunState.IN_TRANSIT, delay_sec: float = 0.0) -> None:
        self.run_state = run_state
        self.delay_sec = delay_sec
        self.calls = 0
        self.fail_with: ProviderError | None = None

    async def search_trains(self, query: str, limit: int = 10) -> list[TrainSummary]:
        return []

    async def get_live_status(self, train_number: str, journey_date: str | None = None) -> TrainLiveStatus:
        self.calls += 1
        if self.delay_sec:
            await asyncio.sleep(self.delay_sec)
        if self.fail_with is not None:
            raise self.fail_with
        return TrainLiveStatus(
            train_number=train_number,
            train_name="Stub Express",
            train_type="Express",
            source_code="NDLS",
            source_name="New Delhi",
            destination_code="MMCT",
            destination_name="Mumbai Central",
            journey_date=journey_date or "2026-12-21",
            run_state=self.run_state,
            current_delay_minutes=10,
            last_updated_ist=datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            data_source="stub",
            is_demo=False,
            stops=[],
        )


def _make_settings(**overrides) -> Settings:
    defaults = dict(
        rail_provider="demo",
        enable_telemetry=False,
        telemetry_db_path=Path("data/unused.db"),
        delay_model_path=Path("models/nonexistent.json"),
        cache_ttl_seconds=90,
        cache_not_started_ttl_seconds=600,
        cache_arrived_ttl_seconds=3600,
        stale_if_error_ttl_seconds=600,
        min_refresh_cooldown_seconds=20,
        allow_demo_fallback=False,
    )
    defaults.update(overrides)
    return Settings(**defaults)


class TestOnDemandCaching(unittest.TestCase):
    def test_repeat_and_cooldown_prevent_extra_upstream_calls(self) -> None:
        async def run() -> None:
            svc = RailService(_make_settings())
            stub = CountingStubProvider()
            svc.primary_provider = stub

            first = await svc.get_live_status("12952")
            second = await svc.get_live_status("12952")
            forced = await svc.get_live_status("12952", bypass_cache=True)

            self.assertFalse(first.cached)
            self.assertTrue(second.cached)
            self.assertTrue(forced.cached)  # Blocked by 20s refresh cooldown
            self.assertEqual(stub.calls, 1)
            self.assertEqual(first.cache_expires_in_seconds, 90)
            self.assertGreater(second.cache_expires_in_seconds, 0)
            stats = svc.get_cache_stats()
            self.assertEqual(stats["saved_calls"], 2)

        asyncio.run(run())

    def test_adaptive_ttl_by_run_state(self) -> None:
        async def run() -> None:
            svc = RailService(_make_settings())
            svc.primary_provider = CountingStubProvider(run_state=TrainRunState.NOT_STARTED)
            not_started = await svc.get_live_status("22436")
            self.assertEqual(not_started.cache_expires_in_seconds, 600)

            svc.primary_provider = CountingStubProvider(run_state=TrainRunState.ARRIVED)
            arrived = await svc.get_live_status("12002")
            self.assertEqual(arrived.cache_expires_in_seconds, 3600)

        asyncio.run(run())

    def test_singleflight_coalesces_concurrent_requests(self) -> None:
        async def run() -> None:
            svc = RailService(_make_settings())
            stub = CountingStubProvider(delay_sec=0.08)
            svc.primary_provider = stub

            results = await asyncio.gather(*[svc.get_live_status("12301") for _ in range(10)])
            self.assertEqual(len(results), 10)
            self.assertEqual(stub.calls, 1)
            self.assertEqual(svc.coalesced_requests, 9)

        asyncio.run(run())

    def test_stale_while_error_on_rate_limit(self) -> None:
        async def run() -> None:
            svc = RailService(_make_settings(cache_ttl_seconds=1, min_refresh_cooldown_seconds=0))
            stub = CountingStubProvider()
            svc.primary_provider = stub

            first = await svc.get_live_status("12622")
            self.assertFalse(first.cached)

            await asyncio.sleep(1.1)
            stub.fail_with = ProviderError("Rate limit", status_code=429)
            stale = await svc.get_live_status("12622")

            self.assertTrue(stale.cached)
            self.assertIn("last cached", (stale.warning or "").lower())
            self.assertEqual(stub.calls, 2)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
