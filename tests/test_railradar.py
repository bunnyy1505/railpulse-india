"""Unit tests for the RailRadar live train status provider."""

from __future__ import annotations

import asyncio
import unittest

from app.models import DelaySeverity, StationStatus, TrainRunState
from app.providers.base import ProviderError
from app.providers.railradar import RailRadarProvider


SAMPLE_LIVE = {
    "success": True,
    "data": {
        "trainNumber": "12919",
        "journeyDate": "2026-12-21",
        "lastUpdatedAt": "2026-12-20T21:15:00Z",
        "overallDelayMinutes": 18,
        "currentLocation": {
            "stationCode": "UJN",
            "status": "departed",
            "segmentProgress": 0.5,
            "speedKmh": 92.4,
        },
        "exceptions": [],
    },
    "meta": {
        "traceId": "tr_abc123",
        "source": "tracking-engine",
    },
}

SAMPLE_SCHEDULE = {
    "success": True,
    "data": {
        "train": {"trainName": "Malwa SF Express", "type": "Superfast"},
        "route": [
            {"stationCode": "INDB", "stationName": "Indore Jn", "distance": 0, "departure": "12:15"},
            {"stationCode": "UJN", "stationName": "Ujjain Jn", "distance": 79, "arrival": "13:45", "departure": "14:00"},
            {"stationCode": "BPL", "stationName": "Bhopal Jn", "distance": 263, "arrival": "17:20", "departure": "17:25"},
            {"stationCode": "NDLS", "stationName": "New Delhi", "distance": 964, "arrival": "04:15"},
        ],
    },
}


class TestRailRadarProvider(unittest.TestCase):
    def test_normalize_live_and_schedule(self) -> None:
        provider = RailRadarProvider(api_key="rg_test_key")
        status = provider.normalize_payload(
            train_number="12919",
            journey_date="2026-12-21",
            live_payload=SAMPLE_LIVE,
            schedule_payload=SAMPLE_SCHEDULE,
        )
        self.assertEqual(status.train_number, "12919")
        self.assertEqual(status.train_name, "Malwa SF Express")
        self.assertEqual(status.train_type, "Superfast")
        self.assertEqual(status.run_state, TrainRunState.IN_TRANSIT)
        self.assertEqual(status.delay_severity, DelaySeverity.MINOR)
        self.assertEqual(status.current_delay_minutes, 18)
        self.assertEqual(status.average_speed_kmph, 92.4)
        self.assertEqual(status.current_station_code, "UJN")
        self.assertEqual(status.next_station_code, "BPL")
        # Interpolated between UJN (79 km) and BPL (263 km) at segmentProgress=0.5 => 171.0 km
        self.assertEqual(status.distance_covered_km, 171.0)
        self.assertFalse(status.is_demo)
        self.assertEqual(status.data_source, "railradar:tracking-engine")
        self.assertEqual(len(status.stops), 4)
        self.assertEqual(status.stops[0].status, StationStatus.DEPARTED)
        self.assertEqual(status.stops[2].status, StationStatus.UPCOMING)

    def test_missing_key_raises_provider_error(self) -> None:
        provider = RailRadarProvider(api_key="")
        with self.assertRaises(ProviderError):
            asyncio.run(provider.get_live_status("12919"))


if __name__ == "__main__":
    unittest.main()
