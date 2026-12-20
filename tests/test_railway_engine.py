"""Unit tests for the Railway Engine live train status provider."""

from __future__ import annotations

import asyncio
import unittest

from app.models import DelaySeverity, StationStatus, TrainRunState
from app.providers.base import ProviderError
from app.providers.railway_engine import RailwayEngineProvider


SAMPLE_STATUS_PAYLOAD = {
    "status": "SUCCESS",
    "data": {
        "trainNumber": "12919",
        "trainName": "MALWA EXPRESS",
        "state": "RUNNING",
        "freshness": "LIVE",
        "confidence": "HIGH",
        "speedKmph": 86,
        "delayMinutes": 14,
        "delaySource": "PROVIDER_REPORTED",
        "currentStation": {
            "code": "NDLS",
            "name": "NEW DELHI",
            "departureActual": "14:15",
        },
        "nextStation": {
            "code": "AGC",
            "name": "AGRA CANTT",
            "eta": "16:42",
            "etaBasis": "PROGRESS_OBSERVED",
            "platform": 2,
        },
        "routeProgress": {
            "completedStops": 18,
            "totalStops": 44,
            "percent": 40.9,
        },
    },
    "meta": {
        "requestId": "req_01JAZ8F29N",
        "generatedAt": "2026-12-21T02:30:00Z",
        "source": "whereismytrain",
        "cached": False,
    },
}

SAMPLE_ROUTE_PAYLOAD = {
    "status": "SUCCESS",
    "data": {
        "stops": [
            {"code": "JAT", "name": "JAMMU TAWI", "distanceKm": 0, "departure": "07:00"},
            {"code": "NDLS", "name": "NEW DELHI", "distanceKm": 576, "arrival": "14:00", "departure": "14:15"},
            {"code": "AGC", "name": "AGRA CANTT", "distanceKm": 771, "arrival": "16:28", "departure": "16:33"},
            {"code": "DADN", "name": "DR AMBEDKAR NAGAR", "distanceKm": 1420, "arrival": "05:10"},
        ]
    },
}


class TestRailwayEngineProvider(unittest.TestCase):
    def test_normalize_status_and_route(self) -> None:
        provider = RailwayEngineProvider(api_key="rwe1_test_key")
        status = provider.normalize_payload(
            train_number="12919",
            journey_date="2026-12-21",
            status_payload=SAMPLE_STATUS_PAYLOAD,
            route_payload=SAMPLE_ROUTE_PAYLOAD,
        )
        self.assertEqual(status.train_number, "12919")
        self.assertEqual(status.train_name, "MALWA EXPRESS")
        self.assertEqual(status.run_state, TrainRunState.IN_TRANSIT)
        self.assertEqual(status.delay_severity, DelaySeverity.MINOR)
        self.assertEqual(status.current_delay_minutes, 14)
        self.assertEqual(status.average_speed_kmph, 86.0)
        self.assertEqual(status.current_station_code, "NDLS")
        self.assertEqual(status.next_station_code, "AGC")
        self.assertEqual(status.next_station_eta, "16:42")
        self.assertEqual(status.next_station_platform, "2")
        self.assertEqual(status.progress_pct, 40.9)
        self.assertFalse(status.is_demo)
        self.assertIn("railway_engine:", status.data_source)
        self.assertIn("LIVE", status.status_message)
        self.assertEqual(len(status.stops), 4)
        self.assertEqual(status.stops[0].status, StationStatus.DEPARTED)
        self.assertEqual(status.stops[1].status, StationStatus.AT_STATION)
        self.assertEqual(status.stops[2].status, StationStatus.UPCOMING)

    def test_missing_key_raises_provider_error(self) -> None:
        provider = RailwayEngineProvider(api_key="")
        with self.assertRaises(ProviderError):
            asyncio.run(provider.get_live_status("12952"))


if __name__ == "__main__":
    unittest.main()
