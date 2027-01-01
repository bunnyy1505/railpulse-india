"""Assess a transfer at a specific halt using the train's arrival forecast."""

import re
from datetime import date, datetime, time, timedelta

from app.config import IST
from app.models import StationStatus, TrainLiveStatus, TrainRunState
from app.providers.base import ProviderError


def assess(trip: TrainLiveStatus, station: str, departure: datetime, walk: int) -> dict:
    if trip.run_state in (TrainRunState.CANCELLED, TrainRunState.UNKNOWN):
        raise ValueError("No usable arrival forecast for this service.")
    if trip.cached and not trip.cache_expires_in_seconds:
        raise ValueError("The last update is stale. Refresh before checking a connection.")
    stop = next((s for s in trip.stops if s.station_code == station and s.scheduled_arrival
                 and s.status != StationStatus.DEPARTED), None)
    if not stop or not trip.prediction:
        raise ValueError("Choose an upcoming stop with a scheduled arrival.")
    if departure.tzinfo is None:
        departure = departure.replace(tzinfo=IST)
    departure = departure.astimezone(IST).replace(second=0, microsecond=0)
    day = date.fromisoformat(trip.journey_date) + timedelta(days=stop.day - 1)
    planned = datetime.combine(day, time.fromisoformat(stop.scheduled_arrival), IST)
    if stop.status == StationStatus.AT_STATION or trip.run_state == TrainRunState.ARRIVED:
        low = mid = high = stop.delay_minutes
    elif station == trip.destination_code:
        low, high = trip.prediction.uncertainty_band_minutes
        mid = trip.prediction.predicted_final_delay_minutes
    else:
        point = next((p for p in trip.prediction.trajectory if p.station_code == station), None)
        if not point:
            raise ValueError("No delay estimate for this station.")
        low, mid, high = point.lower_bound_minutes, point.predicted_delay_minutes, point.upper_bound_minutes
    earliest, eta, latest = [planned + timedelta(minutes=n) for n in (low, mid, high)]
    deadline = departure - timedelta(minutes=walk)
    category = "unlikely" if earliest > deadline else "tight" if latest >= deadline else "buffer"
    return dict(station=station, arrival=eta.isoformat(), earliest=earliest.isoformat(), latest=latest.isoformat(),
                departure=departure.isoformat(), transfer_minutes=walk,
                margin_minutes=int((deadline - eta).total_seconds() // 60), risk=category,
                model=trip.prediction.model_version, simulated=trip.is_demo, source=trip.data_source)


async def check_connection(rail, number: str, day: str, station: str, departure: datetime,
                           walk: int, onward: str | None = None) -> dict:
    trip = await rail.get_live_status(number, day)
    if trip.journey_date != day or trip.train_number != number:
        raise ValueError("The provider returned a different service date or train.")
    result = assess(trip, station, departure, walk)
    result["alternatives"] = []
    if not onward or onward == station:
        return result
    ready = datetime.fromisoformat(result["latest"]) + timedelta(minutes=walk)
    after = datetime.fromisoformat(result["departure"])
    try:
        # Query the unfiltered timetable once, then check the origin weekday of
        # each option, even when boarding a service on its second day.
        timetable = await rail.find_trains_between(station, onward)
    except (ProviderError, ValueError):
        result["alternative_note"] = "Onward timetable unavailable."
        return result
    if timetable.is_demo and not trip.is_demo:
        result["alternative_note"] = "No live timetable available for alternatives."
        return result
    options = []
    for item in timetable.trains:
        if (item.train_number == number or item.from_code != station or item.to_code != onward
                or not re.fullmatch(r"[0-9]{5}", item.train_number) or not item.runs_on):
            continue
        try:
            clock = time.fromisoformat(item.departure_time)
        except ValueError:
            continue
        runs = {d[:3].lower() for d in item.runs_on}
        for offset in range(2):
            board = datetime.combine(after.date() + timedelta(days=offset), clock, IST)
            origin = board.date() - timedelta(days=item.from_day - 1)
            if (origin.strftime("%a").lower() not in runs and "dai" not in runs
                    or board <= after or board < ready or board > after + timedelta(days=1)):
                continue
            options.append(dict(number=item.train_number, name=item.train_name,
                                departure=board.isoformat(), service_date=origin.isoformat()))
    result["alternatives"] = sorted(options, key=lambda t: t["departure"])[:3]
    return result
