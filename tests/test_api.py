"""FastAPI endpoint integration tests (runs when fastapi + httpx are installed)."""

from __future__ import annotations

import os
import unittest

try:
    from fastapi.testclient import TestClient

    from app.main import create_app

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "fastapi/httpx not installed in this environment")
class TestRailPulseAPI(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["RAIL_PROVIDER"] = "demo"
        os.environ["ENABLE_TELEMETRY"] = "false"
        self.client = TestClient(create_app())

    def test_health_endpoint(self) -> None:
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["provider"], "demo")

    def test_homepage_served(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("RailPulse", resp.text)
        self.assertIn("voice-ask-btn", resp.text)

    def test_voice_module_served(self) -> None:
        resp = self.client.get("/static/voice.js")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("SpeechRecognition", resp.text)
        self.assertIn("speechSynthesis", resp.text)

    def test_corridor_map_module_served(self) -> None:
        resp = self.client.get("/static/corridor-map.js")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("RailPulseMap", resp.text)
        self.assertIn("https://tile.openstreetmap.org/{z}/{x}/{y}.png", resp.text)
        self.assertIn("www.openstreetmap.org/copyright", resp.text)
        self.assertIn("www.google.com/maps/search/?api=1", resp.text)

    def test_search_and_live_status(self) -> None:
        search = self.client.get("/api/trains/search", params={"q": "rajdhani"})
        self.assertEqual(search.status_code, 200)
        self.assertGreaterEqual(search.json()["count"], 2)

        status = self.client.get("/api/trains/12952/status")
        self.assertEqual(status.status_code, 200)
        data = status.json()
        self.assertEqual(data["train_number"], "12952")
        self.assertIn("prediction", data)

    def test_invalid_train_number_rejected(self) -> None:
        resp = self.client.get("/api/trains/abc/status")
        self.assertEqual(resp.status_code, 400)

    def test_ask_endpoint_deterministic(self) -> None:
        resp = self.client.post("/api/ask", json={"question": "Will 12952 reach Vadodara on time?"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["matched_train_number"], "12952")
        self.assertEqual(body["matched_station_code"], "BRC")
        self.assertTrue(len(body["answer"]) > 20)


if __name__ == "__main__":
    unittest.main()
