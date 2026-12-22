"""Tests for station search and trains-between-stations with date filtering."""

from __future__ import annotations

import asyncio
import os
import unittest

from app.data.stations import resolve_station_code, search_stations
from app.providers.demo import DemoRailProvider
from app.providers.railradar import RailRadarProvider

try:
    from fastapi.testclient import TestClient

    from app.main import create_app

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


SAMPLE_BETWEEN_PAYLOAD = {
    "success": True,
    "data": {
        "from": {"code": "NDLS", "name": "New Delhi"},
        "to": {"code": "MMCT", "name": "Mumbai Central"},
        "trains": [
            {
                "train": {
                    "number": "12952",
                    "name": "New Delhi - Mumbai Central Tejas Rajdhani Express",
                    "type": "Rajdhani Express",
                    "runDays": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
                },
                "from": {"code": "NDLS", "name": "New Delhi", "departure": "16:55", "day": 1},
                "to": {"code": "MMCT", "name": "Mumbai Central", "arrival": "08:35", "day": 2},
                "distance": 1386.5,
                "duration": 940,
                "totalHaltsBetween": 6,
            },
            {
                "train": {
                    "number": "22436",
                    "name": "Vande Bharat Express",
                    "type": "Vande Bharat",
                    "runDays": ["tue", "wed", "fri", "sat", "sun"],
                },
                "from": {"code": "NDLS", "name": "New Delhi", "departure": "06:00", "day": 1},
                "to": {"code": "BSB", "name": "Varanasi Jn", "arrival": "14:00", "day": 1},
                "distance": 759.0,
                "duration": 480,
                "totalHaltsBetween": 2,
            },
        ],
    },
    "meta": {"source": "database"},
}


class TestBetweenStations(unittest.TestCase):
    def test_station_search_and_resolve(self) -> None:
        delhi_hits = search_stations("delhi")
        self.assertTrue(any(s.code == "NDLS" for s in delhi_hits))
        self.assertEqual(resolve_station_code("mumbai"), "MMCT")
        self.assertEqual(resolve_station_code("ndls"), "NDLS")
        self.assertEqual(resolve_station_code("hyderabad"), "SC")
        self.assertEqual(resolve_station_code("chennai"), "MAS")
        self.assertEqual(resolve_station_code("vizag"), "VSKP")

    def test_demo_between_filters_direction_and_weekday(self) -> None:
        provider = DemoRailProvider()
        # 2026-12-21 is Monday — 22436 (NDLS->BSB) does NOT run on Mon/Thu
        mon = asyncio.run(provider.find_trains_between("NDLS", "BSB", journey_date="2026-12-21"))
        self.assertEqual(mon.count, 0)
        tue = asyncio.run(provider.find_trains_between("NDLS", "BSB", journey_date="2026-12-22"))
        self.assertEqual(tue.count, 1)
        self.assertEqual(tue.trains[0].train_number, "22436")

        # Reverse direction should not match forward train
        rev = asyncio.run(provider.find_trains_between("BSB", "NDLS", journey_date="2026-12-22"))
        self.assertEqual(rev.count, 0)

    def test_railradar_between_normalize_and_date_filter(self) -> None:
        provider = RailRadarProvider(api_key="rg_test")
        parsed = provider.normalize_between_payload("NDLS", "MMCT", SAMPLE_BETWEEN_PAYLOAD)
        self.assertEqual(parsed.count, 2)
        self.assertFalse(parsed.is_demo)
        # Sorted by departure time: 06:00 then 16:55
        self.assertEqual(parsed.trains[0].train_number, "22436")
        self.assertEqual(parsed.trains[1].train_number, "12952")
        # Monday filter excludes 22436
        filtered = provider._filter_between_by_date(parsed, "2026-12-21", "mon", cached=True)
        self.assertEqual(filtered.count, 1)
        self.assertEqual(filtered.trains[0].train_number, "12952")
        self.assertTrue(filtered.cached)


@unittest.skipUnless(HAS_FASTAPI, "fastapi/httpx not installed in this environment")
class TestBetweenAPI(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["RAIL_PROVIDER"] = "demo"
        os.environ["ENABLE_TELEMETRY"] = "false"
        self.client = TestClient(create_app())

    def test_station_search_and_between_endpoints(self) -> None:
        st_resp = self.client.get("/api/stations/search", params={"q": "chennai"})
        self.assertEqual(st_resp.status_code, 200)
        self.assertTrue(any(item["code"] == "MAS" for item in st_resp.json()["results"]))

        bt_resp = self.client.get("/api/trains/between", params={"from": "delhi", "to": "mumbai", "date": "2026-12-22"})
        self.assertEqual(bt_resp.status_code, 200)
        body = bt_resp.json()
        self.assertEqual(body["from_code"], "NDLS")
        self.assertEqual(body["to_code"], "MMCT")
        self.assertTrue(any(t["train_number"] == "12952" for t in body["trains"]))


if __name__ == "__main__":
    unittest.main()
