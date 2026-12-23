"""Dedicated, decoupled router for ticket availability & official IRCTC booking redirects."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.services.tickets import (
    TicketAvailabilityResponse,
    TicketBookingLinks,
    TicketService,
    build_booking_links,
)


router = APIRouter(prefix="/api/tickets", tags=["Tickets & IRCTC"])


def _get_ticket_service(request: Request) -> TicketService:
    svc = getattr(request.app.state, "ticket_service", None)
    if svc is None:
        svc = TicketService(request.app.state.settings)
        request.app.state.ticket_service = svc
    return svc


def _validate_train_number(train: str) -> str:
    cleaned = train.strip()
    if not cleaned.isdigit() or len(cleaned) != 5:
        raise HTTPException(status_code=400, detail="Please provide a valid 5-digit train number.")
    return cleaned


@router.get("/booking-link", response_model=TicketBookingLinks)
async def get_booking_link(
    train: str = Query(..., description="5-digit train number"),
    from_code: str = Query(..., alias="from", min_length=2, max_length=10),
    to_code: str = Query(..., alias="to", min_length=2, max_length=10),
    date: str = Query(..., description="Journey date (YYYY-MM-DD)"),
    travel_class: str = Query(default="3A", alias="class"),
    quota: str = Query(default="GN"),
) -> TicketBookingLinks:
    num = _validate_train_number(train)
    return build_booking_links(num, from_code, to_code, date, travel_class, quota)


@router.get("/availability", response_model=TicketAvailabilityResponse)
async def check_ticket_availability(
    request: Request,
    train: str = Query(..., description="5-digit train number"),
    from_code: str = Query(..., alias="from", min_length=2, max_length=10),
    to_code: str = Query(..., alias="to", min_length=2, max_length=10),
    date: str | None = Query(default=None, description="Journey date (YYYY-MM-DD)"),
    travel_class: str = Query(default="3A", alias="class"),
    quota: str = Query(default="GN"),
) -> TicketAvailabilityResponse:
    num = _validate_train_number(train)
    svc = _get_ticket_service(request)
    return await svc.check_availability(
        train_number=num,
        from_code=from_code,
        to_code=to_code,
        journey_date=date,
        travel_class=travel_class,
        quota=quota,
    )
