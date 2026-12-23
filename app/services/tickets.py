"""Decoupled ticket availability & official IRCTC booking-link service.

Kept intentionally independent from RailService so seat-availability providers
(RailRadar paid tier, RapidAPI, etc.) can evolve without touching live tracking.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, Field

from app.config import IST, Settings
from app.services.cache import TTLCache


IRCTC_BOOKING_URL = "https://www.irctc.co.in/nget/train-search"
VALID_CLASSES: tuple[str, ...] = ("1A", "2A", "3A", "3E", "SL", "CC", "EC", "2S")
VALID_QUOTAS: tuple[str, ...] = ("GN", "TQ", "PT", "LD", "SS")


class SeatDayStatus(BaseModel):
    date: str
    status: str
    fare_inr: int | None = None
    confirm_probability: str | None = None


class TicketBookingLinks(BaseModel):
    irctc_url: str
    confirmtkt_url: str
    train_number: str
    from_code: str
    to_code: str
    journey_date: str
    travel_class: str
    quota: str
    copy_summary: str


class TicketAvailabilityResponse(BaseModel):
    train_number: str
    from_code: str
    to_code: str
    journey_date: str
    travel_class: str
    quota: str
    live_available: bool
    provider: str
    cached: bool = False
    message: str
    upgrade_required: bool = False
    days: list[SeatDayStatus] = Field(default_factory=list)
    booking: TicketBookingLinks


def build_booking_links(
    train_number: str,
    from_code: str,
    to_code: str,
    journey_date: str,
    travel_class: str = "3A",
    quota: str = "GN",
) -> TicketBookingLinks:
    src = from_code.strip().upper()
    dst = to_code.strip().upper()
    cls = travel_class.strip().upper() if travel_class.strip().upper() in VALID_CLASSES else "3A"
    qta = quota.strip().upper() if quota.strip().upper() in VALID_QUOTAS else "GN"

    try:
        norm_date = date.fromisoformat(journey_date).isoformat()
    except ValueError:
        norm_date = datetime.now(IST).date().isoformat()

    ddmmyyyy = date.fromisoformat(norm_date).strftime("%d-%m-%Y")
    # Official IRCTC train-search portal (IRCTC does not expose unauthenticated prefill GET params reliably)
    irctc_url = IRCTC_BOOKING_URL
    confirmtkt_qs = urlencode({"src": src, "dst": dst, "doj": ddmmyyyy, "quota": qta, "class": cls})
    confirmtkt_url = f"https://www.confirmtkt.com/rbooking-d/trains/from/{src}/to/{dst}/{ddmmyyyy}?{confirmtkt_qs}"

    summary = f"Train {train_number} | {src} → {dst} | {ddmmyyyy} | Class {cls} | Quota {qta}"
    return TicketBookingLinks(
        irctc_url=irctc_url,
        confirmtkt_url=confirmtkt_url,
        train_number=train_number,
        from_code=src,
        to_code=dst,
        journey_date=norm_date,
        travel_class=cls,
        quota=qta,
        copy_summary=summary,
    )


class TicketService:
    """Checks live seat availability when supported by the configured API plan."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        # Cache availability responses for 5 min to preserve API quota.
        self._cache: TTLCache[TicketAvailabilityResponse] = TTLCache(
            ttl_seconds=300,
            stale_ttl_seconds=900,
            max_size=256,
        )

    async def check_availability(
        self,
        train_number: str,
        from_code: str,
        to_code: str,
        journey_date: str | None = None,
        travel_class: str = "3A",
        quota: str = "GN",
    ) -> TicketAvailabilityResponse:
        norm_date = journey_date or datetime.now(IST).date().isoformat()
        booking = build_booking_links(train_number, from_code, to_code, norm_date, travel_class, quota)
        cache_key = f"{booking.train_number}:{booking.from_code}:{booking.to_code}:{booking.journey_date}:{booking.travel_class}:{booking.quota}"

        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached.model_copy(update={"cached": True})

        if not self.settings.railradar_api_key:
            return TicketAvailabilityResponse(
                train_number=booking.train_number,
                from_code=booking.from_code,
                to_code=booking.to_code,
                journey_date=booking.journey_date,
                travel_class=booking.travel_class,
                quota=booking.quota,
                live_available=False,
                provider="none",
                message=(
                    "Live seat availability requires a RailRadar Developer/Growth API key. "
                    "You can still book or check real-time seats directly on IRCTC below."
                ),
                upgrade_required=True,
                booking=booking,
            )

        try:
            async with httpx.AsyncClient(timeout=self.settings.railradar_timeout_seconds) as client:
                resp = await client.get(
                    f"{self.settings.railradar_base_url}/v1/trains/{booking.train_number}/seats",
                    params={
                        "from": booking.from_code,
                        "to": booking.to_code,
                        "date": booking.journey_date,
                        "class": booking.travel_class,
                        "quota": booking.quota,
                    },
                    headers={"Authorization": f"Bearer {self.settings.railradar_api_key}"},
                )
        except httpx.HTTPError as exc:
            return TicketAvailabilityResponse(
                train_number=booking.train_number,
                from_code=booking.from_code,
                to_code=booking.to_code,
                journey_date=booking.journey_date,
                travel_class=booking.travel_class,
                quota=booking.quota,
                live_available=False,
                provider="railradar",
                message=f"Could not reach live seat availability ({exc}). Open IRCTC to check directly.",
                booking=booking,
            )

        if resp.status_code == 403:
            res = TicketAvailabilityResponse(
                train_number=booking.train_number,
                from_code=booking.from_code,
                to_code=booking.to_code,
                journey_date=booking.journey_date,
                travel_class=booking.travel_class,
                quota=booking.quota,
                live_available=False,
                provider="railradar:free-tier",
                message=(
                    "Live seat counts need a RailRadar Developer plan (free tier covers live tracking & schedules). "
                    "Use the official IRCTC button below to view real-time seats and book instantly."
                ),
                upgrade_required=True,
                booking=booking,
            )
            self._cache.set(cache_key, res, ttl_seconds=1800)
            return res

        if resp.status_code != 200:
            return TicketAvailabilityResponse(
                train_number=booking.train_number,
                from_code=booking.from_code,
                to_code=booking.to_code,
                journey_date=booking.journey_date,
                travel_class=booking.travel_class,
                quota=booking.quota,
                live_available=False,
                provider="railradar",
                message=f"Seat availability returned HTTP {resp.status_code}. Check directly on IRCTC below.",
                booking=booking,
            )

        try:
            payload = resp.json()
        except ValueError:
            payload = {}

        days = self._parse_days(payload)
        result = TicketAvailabilityResponse(
            train_number=booking.train_number,
            from_code=booking.from_code,
            to_code=booking.to_code,
            journey_date=booking.journey_date,
            travel_class=booking.travel_class,
            quota=booking.quota,
            live_available=bool(days),
            provider="railradar:live",
            message="Live seat availability fetched." if days else "No seat data returned for this date/class.",
            days=days,
            booking=booking,
        )
        self._cache.set(cache_key, result)
        return result

    def _parse_days(self, payload: dict[str, Any]) -> list[SeatDayStatus]:
        data = payload.get("data") if isinstance(payload, dict) else None
        raw_days: list[Any] = []
        if isinstance(data, dict):
            raw_days = data.get("availability") or data.get("days") or data.get("seats") or []
        elif isinstance(data, list):
            raw_days = data

        parsed: list[SeatDayStatus] = []
        for entry in raw_days:
            if not isinstance(entry, dict):
                continue
            d_str = str(entry.get("date") or entry.get("journeyDate") or "").strip()
            status_str = str(entry.get("status") or entry.get("availabilityStatus") or "Check IRCTC").strip()
            raw_fare = entry.get("fare") if entry.get("fare") is not None else entry.get("totalFare")
            fare_int: int | None = None
            if raw_fare is not None:
                try:
                    fare_int = int(round(float(raw_fare)))
                except (TypeError, ValueError):
                    fare_int = None
            prob = entry.get("confirmProbability") or entry.get("probability")
            parsed.append(
                SeatDayStatus(
                    date=d_str,
                    status=status_str,
                    fare_inr=fare_int,
                    confirm_probability=str(prob) if prob else None,
                )
            )
        return parsed
