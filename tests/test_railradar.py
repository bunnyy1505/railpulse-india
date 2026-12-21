"""Unit tests for the RailRadar live train status provider (real v1 schema)."""

from __future__ import annotations

import asyncio
import unittest

from app.models import DelaySeverity, StationStatus, TrainRunState
from app.providers.base import ProviderError
from app.providers.railradar import RailRadarProvider


SAMPLE_LIVE_RESPONSE = {
    "success": True,
    "data": {
        "trainNumber": "12952",
        "trainName": "New Delhi - Mumbai Central Tejas Rajdhani Express",
        "startDate": "2026-12-20",
        "lastUpdatedAt": "2026-12-21T03:00:02+05:30",
        "status": "running",
        "isLive": True,
        "trackingMode": "real-time",
        "delayMinutes": 169,
        "train": {
            "number": "12952",
            "name": "New Delhi - Mumbai Central Tejas Rajdhani Express",
            "type": "Rajdhani Express",
            "source": {"code": "NDLS", "name": "New Delhi"},
            "destination": {"code": "MMCT", "name": "Mumbai Central"},
            "distance": 1386.5,
            "avgSpeed": 88.5,
            "coachPosition": "ENG-LPR-A2-A1-H1-PC-B3-B2-B1-LPR",
        },
        "previousHalt": {"stationCode": "NAD", "stationName": "Nagda Jn", "distance": 691.1},
        "nextHalt": {"stationCode": "RTM", "stationName": "Ratlam Jn", "distance": 732.5},
        "currentLocation": {
            "stationCode": "KUH",
            "stationName": "Khachrod",
            "status": "departed",
            "isHalt": False,
            "distanceFromOriginKm": 704.9,
            "speedKmh": 118.2,
            "delayMinutes": 169,
        },
        "route": [
            {
                "stationCode": "NDLS",
                "stationName": "New Delhi",
                "isHalt": True,
                "status": "departed",
                "scheduledDeparture": "2026-12-20T16:55:00+05:30",
                "actualDeparture": "2026-12-20T17:09:10+05:30",
                "delayDeparture": 14,
                "departureDay": 1,
                "platform": "3",
                "distance": 0,
            },
            {
                "stationCode": "KUH",
                "stationName": "Khachrod",
                "isHalt": False,
                "status": "departed",
                "distance": 704.9,
            },
            {
                "stationCode": "RTM",
                "stationName": "Ratlam Jn",
                "isHalt": True,
                "status": "upcoming",
                "scheduledArrival": "2026-12-21T00:30:00+05:30",
                "scheduledDeparture": "2026-12-21T00:33:00+05:30",
                "actualArrival": "2026-12-21T03:17:00+05:30",
                "actualDeparture": "2026-12-21T03:20:00+05:30",
                "delayArrival": 167,
                "arrivalDay": 2,
                "platform": "4",
                "distance": 732.5,
            },
            {
                "stationCode": "MMCT",
                "stationName": "Mumbai Central",
                "isHalt": True,
                "status": "upcoming",
                "scheduledArrival": "2026-12-21T08:35:00+05:30",
                "actualArrival": "2026-12-21T11:18:00+05:30",
                "delayArrival": 163,
                "arrivalDay": 2,
                "platform": "1",
                "distance": 1386.5,
            },
        ],
    },
    "meta": {"source": "tracking-engine"},
}


class TestRailRadarProvider(unittest.TestCase):
    def test_normalize_live_filters_non_halts_and_preserves_metrics(self) -> None:
        provider = RailRadarProvider(api_key="rg_test_key")
        status = provider.normalize_payload(
            train_number="12952",
            journey_date="2026-12-20",
            live_payload=SAMPLE_LIVE_RESPONSE,
        )
        self.assertEqual(status.train_number, "12952")
        self.assertEqual(status.train_type, "Rajdhani Express")
        self.assertEqual(status.run_state, TrainRunState.IN_TRANSIT)
        self.assertEqual(status.delay_severity, DelaySeverity.SEVERE)
        self.assertEqual(status.current_delay_minutes, 169)
        self.assertEqual(status.average_speed_kmph, 118.2)
        self.assertEqual(status.distance_covered_km, 704.9)
        self.assertEqual(status.total_distance_km, 1386.5)
        self.assertEqual(status.progress_pct, 50.8)
        self.assertEqual(status.current_station_code, "KUH")
        self.assertEqual(status.next_station_code, "RTM")
        self.assertEqual(status.next_station_eta, "03:17")
        self.assertEqual(status.next_station_platform, "4")
        self.assertFalse(status.is_demo)
        self.assertEqual(status.data_source, "railradar:real-time")
        # Non-halt passing cabin KUH is excluded from the halt timeline (3 halts remain).
        self.assertEqual([s.station_code for s in status.stops], ["NDLS", "RTM", "MMCT"])
        self.assertEqual(status.stops[0].status, StationStatus.DEPARTED)
        self.assertEqual(status.stops[1].halt_minutes, 3)
        self.assertEqual(status.stops[1].delay_minutes, 167)
        self.assertEqual(status.coach_position, "ENG-LPR-A2-A1-H1-PC-B3-B2-B1-LPR")
        self.assertIsNotNone(status.stops[0].latitude)
        self.assertIsNotNone(status.stops[0].longitude)
        self.assertIn("Khachrod", status.status_message)
        self.assertIn("Ratlam Jn", status.status_message)

    def test_missing_key_raises_provider_error(self) -> None:
        provider = RailRadarProvider(api_key="")
        with self.assertRaises(ProviderError):
            asyncio.run(provider.get_live_status("12952"))


if __name__ == "__main__":
    unittest.main()
