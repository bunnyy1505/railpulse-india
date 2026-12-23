"""Unit and API tests for the decoupled ticket availability & IRCTC booking module."""

from __future__ import annotations

import asyncio
import os
import unittest

from app.config import Settings
from app.services.tickets import IRCTC_BOOKING_URL, TicketService, build_booking_links

try:
    from fastapi.testclient import TestClient

    from app.main import create_app

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


class TestTicketService(unittest.TestCase):
    def test_build_booking_links_normalizes_and_sanitizes(self) -> None:
        links = build_booking_links(
            train_number="12952",
            from_code="ndls",
            to_code="mmct",
            journey_date="2026-12-26",
            travel_class="3a",
            quota="tq",
        )
        self.assertEqual(links.irctc_url, IRCTC_BOOKING_URL)
        self.assertEqual(links.from_code, "NDLS")
        self.assertEqual(links.to_code, "MMCT")
        self.assertEqual(links.travel_class, "3A")
        self.assertEqual(links.quota, "TQ")
        self.assertIn("NDLS/to/MMCT/26-12-2026", links.confirmtkt_url)
        self.assertIn("Train 12952", links.copy_summary)

    def test_availability_without_key_returns_honest_irctc_fallback(self) -> None:
        settings = Settings(railradar_api_key="", rail_provider="demo", enable_telemetry=False)
        svc = TicketService(settings)
        res = asyncio.run(svc.check_availability("12952", "NDLS", "MMCT", "2026-12-26", "3A", "GN"))
        self.assertFalse(res.live_available)
        self.assertTrue(res.upgrade_required)
        self.assertEqual(res.booking.irctc_url, IRCTC_BOOKING_URL)
        self.assertEqual(res.days, [])

    def test_parse_days_extracts_live_seat_entries(self) -> None:
        svc = TicketService(Settings(rail_provider="demo", enable_telemetry=False))
        days = svc._parse_days(
            {
                "data": {
                    "availability": [
                        {"date": "2026-12-26", "status": "AVAILABLE-42", "fare": 2450, "confirmProbability": "99%"},
                        {"date": "2026-12-27", "status": "RAC-8", "fare": 2450},
                    ]
                }
            }
        )
        self.assertEqual(len(days), 2)
        self.assertEqual(days[0].status, "AVAILABLE-42")
        self.assertEqual(days[0].fare_inr, 2450)
        self.assertEqual(days[0].confirm_probability, "99%")


@unittest.skipUnless(HAS_FASTAPI, "fastapi/httpx not installed in this environment")
class TestTicketAPI(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["RAIL_PROVIDER"] = "demo"
        os.environ["ENABLE_TELEMETRY"] = "false"
        self.client = TestClient(create_app())

    def test_booking_link_endpoint_and_validation(self) -> None:
        ok = self.client.get(
            "/api/tickets/booking-link",
            params={"train": "12952", "from": "NDLS", "to": "MMCT", "date": "2026-12-26", "class": "2A", "quota": "GN"},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["irctc_url"], IRCTC_BOOKING_URL)
        self.assertEqual(ok.json()["travel_class"], "2A")

        bad = self.client.get(
            "/api/tickets/booking-link",
            params={"train": "bad", "from": "NDLS", "to": "MMCT", "date": "2026-12-26"},
        )
        self.assertEqual(bad.status_code, 400)

    def test_tickets_js_served(self) -> None:
        resp = self.client.get("/static/tickets.js")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("RailPulseTickets", resp.text)


if __name__ == "__main__":
    unittest.main()
