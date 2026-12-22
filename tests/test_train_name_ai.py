"""Tests for AI train-name extraction, Hindi transliteration, and interactive suggestions."""

from __future__ import annotations

import asyncio
import unittest
from datetime import datetime
from pathlib import Path

from app.config import IST, Settings
from app.models import TrainLiveStatus, TrainRunState, TrainSummary
from app.providers.base import LiveRailProvider
from app.services.nl_query import NaturalLanguageQueryService, extract_train_search_query
from app.services.rail_service import RailService


class StubNameSearchProvider(LiveRailProvider):
    name = "stub"

    async def search_trains(self, query: str, limit: int = 10) -> list[TrainSummary]:
        q = query.lower()
        if "malwa" in q:
            return [
                TrainSummary(
                    train_number="12919", train_name="Malwa SF Express", train_type="Superfast",
                    source_code="DADN", source_name="Dr Ambedkar Nagar",
                    destination_code="SVDK", destination_name="Katra", total_distance_km=1639,
                ),
                TrainSummary(
                    train_number="12920", train_name="Malwa SF Express (Down)", train_type="Superfast",
                    source_code="SVDK", source_name="Katra",
                    destination_code="DADN", destination_name="Dr Ambedkar Nagar", total_distance_km=1639,
                ),
            ]
        if "charminar" in q:
            return [
                TrainSummary(
                    train_number="12759", train_name="Hyderabad Charminar SF Exp", train_type="Superfast",
                    source_code="TBM", source_name="Tambaram",
                    destination_code="HYB", destination_name="Hyderabad", total_distance_km=790,
                )
            ]
        return []

    async def get_live_status(self, train_number: str, journey_date: str | None = None) -> TrainLiveStatus:
        return TrainLiveStatus(
            train_number=train_number,
            train_name="Malwa SF Express" if train_number == "12919" else "Hyderabad Charminar SF Exp",
            train_type="Superfast",
            source_code="DADN",
            source_name="Dr Ambedkar Nagar",
            destination_code="SVDK",
            destination_name="Katra",
            journey_date="2026-12-23",
            run_state=TrainRunState.IN_TRANSIT,
            current_delay_minutes=12,
            average_speed_kmph=82.0,
            current_station_code="BPL",
            current_station_name="Bhopal Jn",
            next_station_code="VGLJ",
            next_station_name="Jhansi Jn",
            next_station_eta="04:20",
            progress_pct=42.0,
            last_updated_ist=datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            data_source="stub",
            is_demo=False,
            stops=[],
        )


class TestTrainNameAI(unittest.TestCase):
    def test_extract_train_search_query_handles_english_hinglish_and_hindi(self) -> None:
        self.assertEqual(extract_train_search_query("Where is Malwa Express right now?"), "malwa express")
        self.assertEqual(extract_train_search_query("charminar kahan hai batao"), "charminar")
        self.assertEqual(extract_train_search_query("वंदे भारत अभी कहाँ है?"), "vande bharat")
        self.assertEqual(extract_train_search_query("Which platform is next?"), "")

    def test_ai_assistant_recognizes_train_name_and_returns_alternatives(self) -> None:
        async def run() -> None:
            settings = Settings(
                rail_provider="demo",
                enable_telemetry=False,
                telemetry_db_path=Path("data/unused.db"),
                delay_model_path=Path("models/none.json"),
            )
            svc = RailService(settings)
            svc.primary_provider = StubNameSearchProvider()
            ai = NaturalLanguageQueryService(svc, settings)

            resp = await ai.answer("Where is Malwa Express right now?")
            self.assertEqual(resp.matched_train_number, "12919")
            self.assertIn("Malwa SF Express", resp.answer)
            # Offers the down direction train as an interactive suggestion chip
            self.assertEqual([s.train_number for s in resp.suggestions], ["12920"])

            hindi_resp = await ai.answer("चारमीनार कहाँ है?", language="hi")
            self.assertEqual(hindi_resp.matched_train_number, "12759")
            self.assertIn("12759", hindi_resp.answer)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
