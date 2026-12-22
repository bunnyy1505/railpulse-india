"""Tests for manual multi-turn follow-up questions in /api/ask and default 2-min live TTL."""

from __future__ import annotations

import os
import unittest

from app.config import get_settings

try:
    from fastapi.testclient import TestClient

    from app.main import create_app

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "fastapi/httpx not installed in this environment")
class TestAskFollowUps(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["RAIL_PROVIDER"] = "demo"
        os.environ["ENABLE_TELEMETRY"] = "false"
        self.client = TestClient(create_app())

    def test_follow_up_inherits_train_from_history_without_auto_chips(self) -> None:
        resp = self.client.post(
            "/api/ask",
            json={
                "question": "Which platform is next?",
                "history": [
                    {"role": "user", "content": "Where is 12952 right now?"},
                    {"role": "assistant", "content": "12952 Mumbai Tejas Rajdhani Express is en route."},
                ],
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["matched_train_number"], "12952")
        self.assertEqual(body["intent"], "platform")
        # Manual follow-up config starts empty — no auto-generated chips.
        self.assertEqual(body["follow_ups"], [])

    def test_coach_follow_up_with_explicit_train_context(self) -> None:
        resp = self.client.post(
            "/api/ask",
            json={
                "question": "Where is coach B1?",
                "train_number": "12952",
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["matched_train_number"], "12952")
        self.assertEqual(body["intent"], "coach")
        self.assertIn("B1", body["answer"])

    def test_hindi_language_response(self) -> None:
        resp = self.client.post(
            "/api/ask",
            json={
                "question": "ट्रेन 12952 अभी कहाँ है?",
                "language": "hi",
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["matched_train_number"], "12952")
        self.assertIn("ट्रेन 12952", body["answer"])

    def test_default_live_cache_ttl_is_two_minutes(self) -> None:
        prev_ttl = os.environ.pop("CACHE_TTL_SECONDS", None)
        try:
            settings = get_settings()
            self.assertEqual(settings.cache_ttl_seconds, 120)
        finally:
            if prev_ttl is not None:
                os.environ["CACHE_TTL_SECONDS"] = prev_ttl


if __name__ == "__main__":
    unittest.main()
