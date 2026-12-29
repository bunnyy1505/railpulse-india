"""The satellite map must distinguish station reports from timetable speeds."""

import unittest

from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.railradar import RailRadarProvider


class TestSatellite(unittest.TestCase):
    def test_provider_preserves_stopped_and_missing_speed(self):
        provider = RailRadarProvider(api_key="example")
        for reading, expected in [
            ({"speedKmh": 0}, 0),
            ({"speedKmph": "82.1"}, 82.1),
            ({"speedKmh": -1}, None),
            ({"speedKmh": "NaN"}, None),
            ({}, None),
        ]:
            status = provider.normalize_payload("12952", "2026-12-29", {
                "status": "running",
                "train": {"avgSpeed": 78},
                "currentLocation": reading,
            })
            self.assertEqual(status.reported_speed_kmph, expected)
            self.assertEqual(status.average_speed_kmph, expected if expected is not None else 78)

    def test_viewer_assets_and_credits(self):
        with TestClient(create_app()) as client:
            page = client.get("/").text
            self.assertIn('id="flight"', page)
            self.assertIn("EOX IT Services GmbH", page)
            for filename in ["flight.css", "flight-path.js", "flight-camera.js", "flight-train.js", "flight.js"]:
                self.assertIn("/static/" + filename, page)
                self.assertEqual(client.get("/static/" + filename).status_code, 200)
