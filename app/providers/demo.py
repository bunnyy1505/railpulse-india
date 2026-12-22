"""Realistic IST-clock-synced demo provider so the app runs cleanly out of the box without API keys."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta

from app.config import IST
from app.data.station_coords import get_station_coords
from app.data.stations import STATION_INDEX
from app.data.trains_catalog import CATALOG_TRAINS, TRAIN_BY_NUMBER, CatalogStop, CatalogTrain, search_catalog
from app.models import (
    BetweenStationsResponse,
    BetweenTrainItem,
    StationStatus,
    StationStop,
    TrainLiveStatus,
    TrainRunState,
    TrainSummary,
)
from app.providers.base import LiveRailProvider, TrainNotFoundError, classify_delay


def _catalog_to_summary(train: CatalogTrain) -> TrainSummary:
    return TrainSummary(
        train_number=train.train_number,
        train_name=train.train_name,
        train_type=train.train_type,
        source_code=train.stops[0].station_code,
        source_name=train.stops[0].station_name,
        destination_code=train.stops[-1].station_code,
        destination_name=train.stops[-1].station_name,
        total_distance_km=train.total_distance_km,
        runs_on=list(train.runs_on),
        is_featured=train.is_featured,
    )


def _stop_dt(journey_date: date, day_offset: int, hhmm: str | None) -> datetime | None:
    if not hhmm:
        return None
    hour, minute = map(int, hhmm.split(":"))
    return datetime(
        journey_date.year,
        journey_date.month,
        journey_date.day,
        hour,
        minute,
        tzinfo=IST,
    ) + timedelta(days=day_offset - 1)


def _deterministic_int(seed_text: str, low: int, high: int) -> int:
    digest = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
    span = max(1, high - low + 1)
    return low + (int(digest[:8], 16) % span)


class DemoRailProvider(LiveRailProvider):
    """Generates coherent, deterministic live running status synchronized to the current IST clock."""

    name = "demo"

    async def search_trains(self, query: str, limit: int = 10) -> list[TrainSummary]:
        matches = search_catalog(query, limit=limit) if query.strip() else list(CATALOG_TRAINS[:limit])
        return [_catalog_to_summary(t) for t in matches]

    async def find_trains_between(
        self,
        from_code: str,
        to_code: str,
        journey_date: str | None = None,
    ) -> BetweenStationsResponse:
        src = from_code.strip().upper()
        dst = to_code.strip().upper()
        weekday_filter: str | None = None
        if journey_date:
            try:
                weekday_filter = date.fromisoformat(journey_date).strftime("%a").lower()
            except ValueError:
                weekday_filter = None

        items: list[BetweenTrainItem] = []
        for train in CATALOG_TRAINS:
            idx_from = next((i for i, s in enumerate(train.stops) if s.station_code == src), None)
            idx_to = next((i for i, s in enumerate(train.stops) if s.station_code == dst), None)
            if idx_from is None or idx_to is None or idx_from >= idx_to:
                continue
            run_days_lower = [d.lower()[:3] for d in train.runs_on]
            if weekday_filter and weekday_filter not in run_days_lower:
                continue

            st_from = train.stops[idx_from]
            st_to = train.stops[idx_to]
            dep_dt = _stop_dt(date.today(), st_from.day, st_from.departure or st_from.arrival)
            arr_dt = _stop_dt(date.today(), st_to.day, st_to.arrival or st_to.departure)
            duration_min = int((arr_dt - dep_dt).total_seconds() // 60) if (dep_dt and arr_dt and arr_dt >= dep_dt) else 0
            items.append(
                BetweenTrainItem(
                    train_number=train.train_number,
                    train_name=train.train_name,
                    train_type=train.train_type,
                    from_code=st_from.station_code,
                    from_name=st_from.station_name,
                    departure_time=st_from.departure or st_from.arrival or "--",
                    from_day=st_from.day,
                    to_code=st_to.station_code,
                    to_name=st_to.station_name,
                    arrival_time=st_to.arrival or st_to.departure or "--",
                    to_day=st_to.day,
                    distance_km=round(max(0.0, st_to.distance_km - st_from.distance_km), 1),
                    duration_minutes=duration_min,
                    halts_between=max(0, idx_to - idx_from - 1),
                    runs_on=list(train.runs_on),
                )
            )

        items.sort(key=lambda item: item.departure_time)
        src_info = STATION_INDEX.get(src)
        dst_info = STATION_INDEX.get(dst)
        return BetweenStationsResponse(
            from_code=src,
            from_name=src_info.name if src_info else src,
            to_code=dst,
            to_name=dst_info.name if dst_info else dst,
            journey_date=journey_date,
            count=len(items),
            data_source="demo",
            is_demo=True,
            trains=items,
        )

    async def get_live_status(self, train_number: str, journey_date: str | None = None) -> TrainLiveStatus:
        cleaned = train_number.strip()
        train = TRAIN_BY_NUMBER.get(cleaned)
        if not train:
            raise TrainNotFoundError(cleaned)

        now_ist = datetime.now(IST)
        if journey_date:
            try:
                jdate = date.fromisoformat(journey_date)
            except ValueError:
                jdate = now_ist.date()
        else:
            jdate = self._pick_active_journey_date(train, now_ist)

        return self._simulate_status(train, jdate, now_ist)

    def _pick_active_journey_date(self, train: CatalogTrain, now_ist: datetime) -> date:
        """Choose today or yesterday's run if an overnight train is currently en route."""
        for delta_days in (0, -1, -2):
            candidate = now_ist.date() + timedelta(days=delta_days)
            start_dt = _stop_dt(candidate, train.stops[0].day, train.stops[0].departure)
            end_dt = _stop_dt(candidate, train.stops[-1].day, train.stops[-1].arrival)
            if start_dt and end_dt and start_dt <= now_ist <= end_dt + timedelta(hours=2):
                return candidate
        return now_ist.date()

    def _simulate_status(self, train: CatalogTrain, jdate: date, now_ist: datetime) -> TrainLiveStatus:
        # Base delay reflects train priority and corridor congestion (consistent across refreshes).
        base_seed = f"{train.train_number}:{jdate.isoformat()}"
        if train.train_type in {"Vande Bharat", "Shatabdi"}:
            base_delay = _deterministic_int(base_seed, 0, 18)
        elif train.train_type == "Rajdhani":
            base_delay = _deterministic_int(base_seed, 0, 34)
        else:
            base_delay = _deterministic_int(base_seed, 4, 62)

        # Mild winter fog bump in northern plains during Dec–Jan overnight hours
        if now_ist.month in {12, 1} and (now_ist.hour >= 22 or now_ist.hour <= 8):
            if any(s.state in {"Delhi", "Uttar Pradesh", "Bihar"} for s in train.stops):
                base_delay += _deterministic_int(f"{base_seed}:fog", 5, 22)

        # Gentle 15-minute window drift for realism
        bucket = int(now_ist.timestamp() // 900)

        stops_out: list[StationStop] = []
        stop_schedule_bounds: list[tuple[CatalogStop, datetime | None, datetime | None, int]] = []

        for idx, stop in enumerate(train.stops):
            # Delay gently evolves along the route
            jitter = _deterministic_int(f"{base_seed}:{idx}:{bucket // 4}", -6, 10)
            ratio = stop.distance_km / max(1.0, train.total_distance_km)
            raw_delay = base_delay + int((ratio - 0.25) * 14 * train.congestion_index) + jitter
            delay_min = max(0, raw_delay) if idx > 0 else max(0, base_delay // 4)

            sched_arr = _stop_dt(jdate, stop.day, stop.arrival)
            sched_dep = _stop_dt(jdate, stop.day, stop.departure)
            exp_arr = sched_arr + timedelta(minutes=delay_min) if sched_arr else None
            exp_dep = sched_dep + timedelta(minutes=delay_min) if sched_dep else None
            stop_schedule_bounds.append((stop, exp_arr, exp_dep, delay_min))

        first_dep = stop_schedule_bounds[0][2]
        last_arr = stop_schedule_bounds[-1][1]
        assert first_dep is not None and last_arr is not None

        current_station_code: str | None = None
        current_station_name: str | None = None
        next_station_code: str | None = None
        next_station_name: str | None = None
        next_station_eta: str | None = None
        next_station_platform: str | None = None
        distance_covered = 0.0
        current_delay = 0
        avg_speed = 0.0
        run_state = TrainRunState.IN_TRANSIT
        status_message = ""

        if now_ist < first_dep:
            run_state = TrainRunState.NOT_STARTED
            mins_to_start = int((first_dep - now_ist).total_seconds() // 60)
            hours, mins = divmod(max(0, mins_to_start), 60)
            current_station_code = train.stops[0].station_code
            current_station_name = train.stops[0].station_name
            next_station_code = train.stops[1].station_code
            next_station_name = train.stops[1].station_name
            next_station_eta = stop_schedule_bounds[1][1].strftime("%H:%M") if stop_schedule_bounds[1][1] else None
            next_station_platform = train.stops[1].platform
            current_delay = stop_schedule_bounds[0][3]
            status_message = (
                f"Scheduled to depart {train.stops[0].station_name} at {first_dep.strftime('%H:%M')} IST "
                f"(in {hours}h {mins}m)."
            )
            for idx, (stop, exp_arr, exp_dep, dmin) in enumerate(stop_schedule_bounds):
                stops_out.append(
                    StationStop(
                        sequence=idx + 1,
                        station_code=stop.station_code,
                        station_name=stop.station_name,
                        state=stop.state,
                        distance_km=stop.distance_km,
                        day=stop.day,
                        scheduled_arrival=stop.arrival,
                        scheduled_departure=stop.departure,
                        expected_arrival=exp_arr.strftime("%H:%M") if exp_arr else None,
                        expected_departure=exp_dep.strftime("%H:%M") if exp_dep else None,
                        halt_minutes=stop.halt_minutes,
                        delay_minutes=dmin,
                        platform=stop.platform,
                        status=StationStatus.AT_STATION if idx == 0 else StationStatus.UPCOMING,
                    )
                )
        elif now_ist >= last_arr:
            run_state = TrainRunState.ARRIVED
            distance_covered = train.total_distance_km
            current_delay = stop_schedule_bounds[-1][3]
            current_station_code = train.stops[-1].station_code
            current_station_name = train.stops[-1].station_name
            status_message = (
                f"Arrived at {train.stops[-1].station_name} ({train.stops[-1].station_code}) at "
                f"{last_arr.strftime('%H:%M')} IST"
                + (f", delayed by {current_delay} min." if current_delay > 5 else ", right on time.")
            )
            for idx, (stop, exp_arr, exp_dep, dmin) in enumerate(stop_schedule_bounds):
                stops_out.append(
                    StationStop(
                        sequence=idx + 1,
                        station_code=stop.station_code,
                        station_name=stop.station_name,
                        state=stop.state,
                        distance_km=stop.distance_km,
                        day=stop.day,
                        scheduled_arrival=stop.arrival,
                        scheduled_departure=stop.departure,
                        expected_arrival=exp_arr.strftime("%H:%M") if exp_arr else None,
                        expected_departure=exp_dep.strftime("%H:%M") if exp_dep else None,
                        halt_minutes=stop.halt_minutes,
                        delay_minutes=dmin,
                        platform=stop.platform,
                        status=StationStatus.AT_STATION
                        if idx == len(stop_schedule_bounds) - 1
                        else StationStatus.DEPARTED,
                    )
                )
        else:
            run_state = TrainRunState.IN_TRANSIT
            at_idx: int | None = None
            prev_idx = 0

            for idx, (stop, exp_arr, exp_dep, dmin) in enumerate(stop_schedule_bounds):
                if exp_arr and exp_dep and exp_arr <= now_ist <= exp_dep:
                    at_idx = idx
                    break
                if exp_dep and exp_dep < now_ist:
                    prev_idx = idx

            if at_idx is not None:
                cur_stop, cur_arr, cur_dep, cur_delay = stop_schedule_bounds[at_idx]
                distance_covered = cur_stop.distance_km
                current_delay = cur_delay
                current_station_code = cur_stop.station_code
                current_station_name = cur_stop.station_name
                if at_idx + 1 < len(stop_schedule_bounds):
                    nxt, nxt_arr, _, _ = stop_schedule_bounds[at_idx + 1]
                    next_station_code = nxt.station_code
                    next_station_name = nxt.station_name
                    next_station_eta = nxt_arr.strftime("%H:%M") if nxt_arr else None
                    next_station_platform = nxt.platform
                status_message = (
                    f"Halted at {cur_stop.station_name} ({cur_stop.station_code}), PF {cur_stop.platform}. "
                    f"Expected departure {cur_dep.strftime('%H:%M') if cur_dep else '--'} IST."
                )
                for idx, (stop, exp_arr, exp_dep, dmin) in enumerate(stop_schedule_bounds):
                    st = (
                        StationStatus.DEPARTED
                        if idx < at_idx
                        else StationStatus.AT_STATION
                        if idx == at_idx
                        else StationStatus.UPCOMING
                    )
                    stops_out.append(
                        StationStop(
                            sequence=idx + 1,
                            station_code=stop.station_code,
                            station_name=stop.station_name,
                            state=stop.state,
                            distance_km=stop.distance_km,
                            day=stop.day,
                            scheduled_arrival=stop.arrival,
                            scheduled_departure=stop.departure,
                            expected_arrival=exp_arr.strftime("%H:%M") if exp_arr else None,
                            expected_departure=exp_dep.strftime("%H:%M") if exp_dep else None,
                            halt_minutes=stop.halt_minutes,
                            delay_minutes=dmin,
                            platform=stop.platform,
                            status=st,
                        )
                    )
            else:
                prev_stop, _, prev_dep, prev_delay = stop_schedule_bounds[prev_idx]
                nxt_idx = min(prev_idx + 1, len(stop_schedule_bounds) - 1)
                nxt_stop, nxt_arr, _, nxt_delay = stop_schedule_bounds[nxt_idx]
                span_sec = max(60.0, (nxt_arr - prev_dep).total_seconds()) if (prev_dep and nxt_arr) else 3600.0
                elapsed_sec = max(0.0, (now_ist - prev_dep).total_seconds()) if prev_dep else 0.0
                frac = min(0.98, max(0.02, elapsed_sec / span_sec))
                segment_km = max(0.0, nxt_stop.distance_km - prev_stop.distance_km)
                distance_covered = round(prev_stop.distance_km + segment_km * frac, 1)
                current_delay = int(round(prev_delay + (nxt_delay - prev_delay) * frac))
                avg_speed = round(min(130.0, max(58.0, (segment_km / (span_sec / 3600.0)) * (1.0 - 0.05 * frac))), 1)
                current_station_code = prev_stop.station_code
                current_station_name = prev_stop.station_name
                next_station_code = nxt_stop.station_code
                next_station_name = nxt_stop.station_name
                next_station_eta = nxt_arr.strftime("%H:%M") if nxt_arr else None
                next_station_platform = nxt_stop.platform
                km_left = max(1, int(round(nxt_stop.distance_km - distance_covered)))
                status_message = (
                    f"Departed {prev_stop.station_name} ({prev_stop.station_code}). "
                    f"Running {km_left} km before {nxt_stop.station_name} ({nxt_stop.station_code})."
                )
                for idx, (stop, exp_arr, exp_dep, dmin) in enumerate(stop_schedule_bounds):
                    st = StationStatus.DEPARTED if idx <= prev_idx else StationStatus.UPCOMING
                    stops_out.append(
                        StationStop(
                            sequence=idx + 1,
                            station_code=stop.station_code,
                            station_name=stop.station_name,
                            state=stop.state,
                            distance_km=stop.distance_km,
                            day=stop.day,
                            scheduled_arrival=stop.arrival,
                            scheduled_departure=stop.departure,
                            expected_arrival=exp_arr.strftime("%H:%M") if exp_arr else None,
                            expected_departure=exp_dep.strftime("%H:%M") if exp_dep else None,
                            halt_minutes=stop.halt_minutes,
                            delay_minutes=dmin,
                            platform=stop.platform,
                            status=st,
                        )
                    )

        progress_pct = round(min(100.0, max(0.0, (distance_covered / max(1.0, train.total_distance_km)) * 100.0)), 1)

        for stop in stops_out:
            lat, lng = get_station_coords(stop.station_code)
            stop.latitude = lat
            stop.longitude = lng

        demo_coaches = {
            "Rajdhani": "ENG-LPR-A5-A4-A3-A2-A1-H1-PC-B11-B10-B9-B8-B7-B6-B5-B4-B3-B2-B1-LPR",
            "Vande Bharat": "ENG-C1-C2-C3-C4-C5-C6-C7-E1-E2-C8-C9-C10-C11-C12-C14-ENG",
            "Shatabdi": "ENG-EOG-C1-C2-C3-C4-C5-C6-C7-C8-C9-C10-E1-E2-EOG",
        }.get(train.train_type, "ENG-SLR-GEN-S1-S2-S3-S4-S5-S6-S7-PC-B1-B2-B3-A1-GEN-SLR")

        return TrainLiveStatus(
            train_number=train.train_number,
            train_name=train.train_name,
            train_type=train.train_type,
            source_code=train.stops[0].station_code,
            source_name=train.stops[0].station_name,
            destination_code=train.stops[-1].station_code,
            destination_name=train.stops[-1].station_name,
            journey_date=jdate.isoformat(),
            run_state=run_state,
            delay_severity=classify_delay(current_delay),
            current_delay_minutes=current_delay,
            average_speed_kmph=avg_speed,
            current_station_code=current_station_code,
            current_station_name=current_station_name,
            next_station_code=next_station_code,
            next_station_name=next_station_name,
            next_station_eta=next_station_eta,
            next_station_platform=next_station_platform,
            status_message=status_message,
            distance_covered_km=distance_covered,
            total_distance_km=train.total_distance_km,
            progress_pct=progress_pct,
            coach_position=demo_coaches,
            last_updated_ist=now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            data_source="demo",
            is_demo=True,
            warning="Simulated live status synced to IST clock. Set RAILWAY_ENGINE_API_KEY (free) or RAPIDAPI_KEY in .env for real live feeds.",
            stops=stops_out,
        )
