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
        self.assertIn("vande-bharat-day.jpg", resp.text)
        self.assertIn("vande-bharat-dusk.jpg", resp.text)

    def test_hero_photo_assets_served(self) -> None:
        for asset in ("/static/assets/vande-bharat-day.jpg", "/static/assets/vande-bharat-dusk.jpg"):
            resp = self.client.get(asset)
            self.assertEqual(resp.status_code, 200)
            self.assertGreater(len(resp.content), 100_000)

    def test_media_endpoint_and_bg_engine(self) -> None:
        media = self.client.get("/api/media")
        self.assertEqual(media.status_code, 200)
        body = media.json()
        self.assertIn("model_url", body)
        self.assertIn("video_url", body)
        script = self.client.get("/static/bg-engine.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("GLTFLoader", script.text)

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
