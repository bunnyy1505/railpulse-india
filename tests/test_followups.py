"""Tests for multi-turn follow-up questions and contextual chips in /api/ask."""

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
class TestAskFollowUps(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["RAIL_PROVIDER"] = "demo"
        os.environ["ENABLE_TELEMETRY"] = "false"
        self.client = TestClient(create_app())

    def test_follow_up_inherits_train_from_history(self) -> None:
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
        self.assertTrue(len(body["follow_ups"]) >= 2)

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


if __name__ == "__main__":
    unittest.main()
