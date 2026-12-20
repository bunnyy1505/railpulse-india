"""Core service unit tests (compatible with both pytest and stdlib unittest)."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from app.config import IST
from app.data.trains_catalog import search_catalog
from app.models import DelaySeverity, TrainRunState
from app.providers.base import TrainNotFoundError, classify_delay
from app.providers.demo import DemoRailProvider
from app.services.cache import TTLCache
from app.services.delay_predictor import DelayPredictor
from app.services.telemetry import TelemetryStore


class TestRailPulseCore(unittest.TestCase):
    def test_catalog_search_matches_number_and_name(self) -> None:
        by_num = search_catalog("12952")
        self.assertTrue(by_num)
        self.assertEqual(by_num[0].train_number, "12952")

        by_name = search_catalog("vande bharat")
        self.assertTrue(any(t.train_number == "22436" for t in by_name))

        by_city = search_catalog("chennai")
        self.assertTrue(len(by_city) >= 2)

    def test_classify_delay_severity(self) -> None:
        self.assertEqual(classify_delay(0), DelaySeverity.ON_TIME)
        self.assertEqual(classify_delay(5), DelaySeverity.ON_TIME)
        self.assertEqual(classify_delay(12), DelaySeverity.MINOR)
        self.assertEqual(classify_delay(45), DelaySeverity.MODERATE)
        self.assertEqual(classify_delay(90), DelaySeverity.SEVERE)

    def test_demo_provider_returns_coherent_status(self) -> None:
        provider = DemoRailProvider()
        status = asyncio.run(provider.get_live_status("12952"))
        self.assertEqual(status.train_number, "12952")
        self.assertTrue(status.is_demo)
        self.assertGreater(len(status.stops), 3)
        self.assertGreaterEqual(status.progress_pct, 0.0)
        self.assertLessEqual(status.progress_pct, 100.0)
        self.assertIn(status.run_state, set(TrainRunState))

    def test_demo_provider_raises_for_unknown_train(self) -> None:
        provider = DemoRailProvider()
        with self.assertRaises(TrainNotFoundError):
            asyncio.run(provider.get_live_status("99999"))

    def test_ttl_cache_roundtrip(self) -> None:
        cache: TTLCache[str] = TTLCache(ttl_seconds=10)
        self.assertIsNone(cache.get("k1"))
        cache.set("k1", "v1")
        self.assertEqual(cache.get("k1"), "v1")
        self.assertEqual(cache.size(), 1)
        cache.clear()
        self.assertIsNone(cache.get("k1"))

    def test_delay_predictor_generates_trajectory_and_band(self) -> None:
        provider = DemoRailProvider()
        status = asyncio.run(provider.get_live_status("12622"))
        predictor = DelayPredictor()
        pred = predictor.predict(status, now_ist=datetime(2026, 12, 21, 1, 30, tzinfo=IST))
        self.assertEqual(pred.model_version, "heuristic-v1")
        self.assertGreaterEqual(pred.predicted_final_delay_minutes, 0)
        self.assertLessEqual(pred.uncertainty_band_minutes[0], pred.uncertainty_band_minutes[1])
        self.assertGreaterEqual(pred.confidence, 0.45)
        self.assertLessEqual(pred.confidence, 1.0)
        self.assertTrue(len(pred.factors) >= 1)

    def test_telemetry_store_records_snapshots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            store = TelemetryStore(db_path=db_path, enabled=True)
            provider = DemoRailProvider()
            status = asyncio.run(provider.get_live_status("22436"))
            status.prediction = DelayPredictor().predict(status)
            store.record(status)
            stats = store.get_stats()
            self.assertEqual(stats["snapshots"], 1)
            self.assertEqual(stats["unique_trains"], 1)


if __name__ == "__main__":
    unittest.main()
