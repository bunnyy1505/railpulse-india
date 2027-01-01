"""Passenger tools and bounded read-only reports over the configured history store."""

from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Path, Query, Request

from app.providers.base import ProviderError
from app.services.connections import check_connection
from app.services.telemetry import OBSERVED, STORE_ERRORS

router = APIRouter(prefix="/api/trains", tags=["Journey tools"])
NUMBER = r"^[0-9]{5}$"
CODE = r"^[A-Z0-9]{1,8}$"


@router.get("/{number}/connection")
async def connection(request: Request, day: date, departure: datetime,
                     number: str = Path(pattern=NUMBER), station: str = Query(pattern=CODE),
                     walk: int = Query(20, ge=1, le=180), onward: str | None = Query(None, pattern=CODE)):
    """Departure is the scheduled onward departure at the transfer station, in IST."""
    try:
        return await check_connection(request.app.state.rail_service, number, day.isoformat(),
                                      station, departure, walk, onward)
    except ProviderError as exc:
        raise HTTPException(exc.status_code, "Could not verify this train with the provider.") from exc
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{number}/history")
def history(request: Request, number: str = Path(pattern=NUMBER), day: date | None = None):
    """At most 30 completed service dates or the latest 250 observed updates on one day."""
    store = request.app.state.rail_service.telemetry
    if not store.enabled:
        return {"enabled": False, "trips": [], "observations": []}
    param = "%s" if store.backend == "postgresql" else "?"
    # psycopg interprets literal LIKE wildcards as placeholders in bound queries.
    observed = OBSERVED.replace("%", "%%") if store.backend == "postgresql" else OBSERVED
    try:
        with store.connection() as conn:
            if day:
                rows = conn.execute(f"""
                    SELECT captured_at_ist, current_station_code, delay_minutes, run_state,
                           progress_pct, distance_covered_km, predicted_final_delay, data_source
                    FROM status_snapshots WHERE {observed} AND train_number = {param}
                      AND journey_date = {param} AND run_state IN ('IN_TRANSIT', 'ARRIVED')
                    ORDER BY id DESC LIMIT 250
                """, (number, day.isoformat())).fetchall()
                return {"enabled": True, "observations": [dict(r) for r in reversed(rows)]}
            rows = conn.execute(f"""
                SELECT journey_date, delay_minutes FROM status_snapshots WHERE id IN (
                    SELECT MAX(id) FROM status_snapshots WHERE {observed}
                    AND train_number = {param} AND run_state = 'ARRIVED'
                    GROUP BY journey_date ORDER BY journey_date DESC LIMIT 30
                ) ORDER BY journey_date DESC
            """, (number,)).fetchall()
            delays = [max(0, row["delay_minutes"]) for row in rows]
            return {"enabled": True, "trips": [dict(r) for r in rows],
                    "on_time_pct": round(100 * sum(d <= 5 for d in delays) / len(delays)) if delays else None,
                    "mean_delay": round(sum(delays) / len(delays), 1) if delays else None}
    except STORE_ERRORS:
        raise HTTPException(503, "Journey history unavailable.") from None
