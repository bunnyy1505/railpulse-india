"""RapidAPI IRCTC live train status provider supporting popular Indian Railways RapidAPI hosts."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

import httpx

from app.config import IST
from app.data.station_coords import read_coords
from app.data.trains_catalog import TRAIN_BY_NUMBER, search_catalog
from app.models import StationStatus, StationStop, TrainLiveStatus, TrainRunState, TrainSummary
from app.providers.base import LiveRailProvider, ProviderError, TrainNotFoundError, classify_delay
from app.services.train_map import provider_position


def _parse_int_minutes(raw: Any) -> int:
    if raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(raw))
    text = str(raw).strip().lower()
    if not text or "on time" in text or "right time" in text or text == "0":
        return 0
    hours = re.search(r"(\d+)\s*h", text)
    mins = re.search(r"(\d+)\s*m", text)
    if hours or mins:
        total = (int(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)
        return max(0, total)
    digits = re.search(r"(\d+)", text)
    return int(digits.group(1)) if digits else 0


def _to_float(raw: Any, default: float = 0.0) -> float:
    if raw is None:
        return default
    try:
        return float(re.sub(r"[^\d.]", "", str(raw)) or default)
    except ValueError:
        return default


def _format_yyyymmdd(iso_date: str | None) -> str:
    if iso_date:
        try:
            return date.fromisoformat(iso_date).strftime("%Y%m%d")
        except ValueError:
            pass
    return datetime.now(IST).strftime("%Y%m%d")


class RapidApiIRCTCProvider(LiveRailProvider):
    """Calls RapidAPI Indian Railways endpoints (indian-railway-irctc / irctc1) using httpx."""

    name = "rapidapi"

    def __init__(self, api_key: str, host: str = "indian-railway-irctc.p.rapidapi.com", timeout: float = 12.0) -> None:
        self.api_key = api_key
        self.host = host
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "x-rapidapi-key": self.api_key,
            "x-rapidapi-host": self.host,
        }

    async def search_trains(self, query: str, limit: int = 10) -> list[TrainSummary]:
        # Always include fast local catalog matches first; supplement via RapidAPI if query looks specific.
        local = search_catalog(query, limit=limit)
        summaries = [
            TrainSummary(
                train_number=t.train_number,
                train_name=t.train_name,
                train_type=t.train_type,
                source_code=t.stops[0].station_code,
                source_name=t.stops[0].station_name,
                destination_code=t.stops[-1].station_code,
                destination_name=t.stops[-1].station_name,
                total_distance_km=t.total_distance_km,
                runs_on=list(t.runs_on),
                is_featured=t.is_featured,
            )
            for t in local
        ]
        if summaries and len(summaries) >= min(limit, 3):
            return summaries[:limit]

        cleaned = query.strip()
        if not cleaned or not self.api_key:
            return summaries[:limit]

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                if "irctc1" in self.host:
                    resp = await client.get(
                        f"https://{self.host}/api/v1/searchTrain",
                        params={"query": cleaned},
                        headers=self._headers(),
                    )
                else:
                    resp = await client.get(
                        f"https://{self.host}/api/trains-search/v1/train/{cleaned}",
                        params={"isH5": "true", "client": "web"},
                        headers=self._headers(),
                    )
                if resp.status_code != 200:
                    return summaries[:limit]
                payload = resp.json()
        except (httpx.HTTPError, ValueError):
            return summaries[:limit]

        raw_items = payload.get("data") or payload.get("body") or []
        if isinstance(raw_items, dict):
            raw_items = [raw_items]

        seen = {s.train_number for s in summaries}
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            num = str(item.get("train_number") or item.get("trainNo") or "").strip()
            if not num or num in seen:
                continue
            seen.add(num)
            summaries.append(
                TrainSummary(
                    train_number=num,
                    train_name=str(item.get("train_name") or item.get("trainName") or f"Train {num}"),
                    train_type=str(item.get("train_type") or item.get("type") or "Express"),
                    source_code=str(item.get("from_stn_code") or item.get("source") or ""),
                    source_name=str(item.get("from_stn_name") or item.get("sourceName") or ""),
                    destination_code=str(item.get("to_stn_code") or item.get("destination") or ""),
                    destination_name=str(item.get("to_stn_name") or item.get("destinationName") or ""),
                    total_distance_km=_to_float(item.get("distance"), 0.0),
                    runs_on=[],
                    is_featured=False,
                )
            )
            if len(summaries) >= limit:
                break
        return summaries[:limit]

    async def get_live_status(self, train_number: str, journey_date: str | None = None) -> TrainLiveStatus:
        cleaned = train_number.strip()
        if not self.api_key:
            raise ProviderError("RAPIDAPI_KEY is not configured.", status_code=503)

        dep_date_compact = _format_yyyymmdd(journey_date)
        iso_date = f"{dep_date_compact[:4]}-{dep_date_compact[4:6]}-{dep_date_compact[6:8]}"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                if "irctc1" in self.host:
                    resp = await client.get(
                        f"https://{self.host}/api/v1/liveTrainStatus",
                        params={"trainNo": cleaned, "startDay": "1"},
                        headers=self._headers(),
                    )
                else:
                    resp = await client.get(
                        f"https://{self.host}/api/trains/v1/train/status",
                        params={
                            "train_number": cleaned,
                            "departure_date": dep_date_compact,
                            "isH5": "true",
                            "client": "web",
                        },
                        headers=self._headers(),
                    )
        except httpx.TimeoutException as exc:
            raise ProviderError("Live rail API timed out. Please retry in a moment.", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Live rail API network error: {exc}", status_code=502) from exc

        if resp.status_code == 404:
            raise TrainNotFoundError(cleaned)
        if resp.status_code == 429:
            raise ProviderError("RapidAPI rate limit reached. Try again shortly.", status_code=429)
        if resp.status_code >= 400:
            raise ProviderError(f"RapidAPI returned HTTP {resp.status_code}.", status_code=502)

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderError("Invalid JSON response from RapidAPI.", status_code=502) from exc

        return self._normalize_payload(cleaned, iso_date, payload)

    def _normalize_payload(self, train_number: str, journey_date: str, payload: dict[str, Any]) -> TrainLiveStatus:
        body = payload.get("body") or payload.get("data") or payload
        if not isinstance(body, dict):
            raise ProviderError("Unexpected response structure from RapidAPI.", status_code=502)

        catalog_meta = TRAIN_BY_NUMBER.get(train_number)
        train_name = str(
            body.get("train_name")
            or body.get("trainName")
            or (catalog_meta.train_name if catalog_meta else f"Train {train_number}")
        )
        train_type = catalog_meta.train_type if catalog_meta else "Express"

        raw_stations = body.get("stations") or []
        if isinstance(raw_stations, dict):
            raw_stations = list(raw_stations.values())

        # Combine previous/current/upcoming lists used by some irctc1 schemas
        if not raw_stations:
            def station_list(key):
                rows = body.get(key) or []
                return list(rows.values()) if isinstance(rows, dict) else list(rows)

            raw_stations = (
                station_list("previous_stations")
                + ([body["current_station"]] if isinstance(body.get("current_station"), dict) else [])
                + station_list("upcoming_stations")
            )

        current_code = str(body.get("current_station") or body.get("current_stn_code") or "").strip()
        if isinstance(body.get("current_station"), dict):
            current = body["current_station"]
            current_code = str(current.get("station_code") or current.get("stationCode") or current.get("code") or "").strip()
        current_name = str(body.get("current_station_name") or current_code or "")
        current_delay = _parse_int_minutes(
            body.get("delay") or body.get("delay_minutes") or body.get("late_mins") or body.get("train_delay")
        )

        stops: list[StationStop] = []
        passed_current = False
        next_stop: StationStop | None = None
        for idx, st in enumerate(raw_stations):
            if not isinstance(st, dict):
                continue
            code = str(st.get("stationCode") or st.get("station_code") or st.get("code") or f"ST{idx}").strip()
            name = str(st.get("stationName") or st.get("station_name") or st.get("name") or code).strip()
            dist = _to_float(st.get("distance") or st.get("distance_from_source"), 0.0)
            delay_min = _parse_int_minutes(st.get("delay") or st.get("arrivalDelay") or st.get("delay_minutes"))
            sched_arr = st.get("arrivalTime") or st.get("sta") or st.get("scheduled_arrival")
            sched_dep = st.get("departureTime") or st.get("std") or st.get("scheduled_departure")
            exp_arr = st.get("expectedArrival") or st.get("eta") or st.get("actual_arrival") or sched_arr
            exp_dep = st.get("expectedDeparture") or st.get("etd") or st.get("actual_departure") or sched_dep
            platform = str(st.get("platform") or st.get("platform_number") or "").strip() or None

            has_departed = bool(st.get("has_departed") or st.get("departed"))
            if code == current_code and current_code:
                st_status = StationStatus.AT_STATION
                passed_current = True
                current_name = name
                if delay_min:
                    current_delay = max(current_delay, delay_min)
            elif has_departed or (current_code and not passed_current):
                st_status = StationStatus.DEPARTED
            else:
                st_status = StationStatus.UPCOMING

            lat, lng = read_coords(st) or (None, None)
            stop_obj = StationStop(
                latitude=lat,
                longitude=lng,
                sequence=idx + 1,
                station_code=code,
                station_name=name,
                distance_km=dist,
                day=int(st.get("dayCount") or st.get("day") or 1),
                scheduled_arrival=str(sched_arr) if sched_arr else None,
                scheduled_departure=str(sched_dep) if sched_dep else None,
                expected_arrival=str(exp_arr) if exp_arr else None,
                expected_departure=str(exp_dep) if exp_dep else None,
                halt_minutes=_parse_int_minutes(st.get("haltTime") or st.get("halt")),
                delay_minutes=delay_min,
                platform=platform,
                status=st_status,
            )
            stops.append(stop_obj)
            if next_stop is None and st_status == StationStatus.UPCOMING:
                next_stop = stop_obj

        total_dist = stops[-1].distance_km if stops else (catalog_meta.total_distance_km if catalog_meta else 0.0)
        covered = 0.0
        for s in stops:
            if s.status in {StationStatus.DEPARTED, StationStatus.AT_STATION}:
                covered = max(covered, s.distance_km)
        progress_pct = round(min(100.0, (covered / max(1.0, total_dist)) * 100.0), 1) if total_dist > 0 else 0.0

        raw_msg = str(
            body.get("train_status_message")
            or body.get("current_location_info")
            or body.get("status_note")
            or body.get("message")
            or f"Last reported near {current_name or 'en route'}."
        )
        msg_l = raw_msg.lower()
        if "cancel" in msg_l:
            run_state = TrainRunState.CANCELLED
        elif "yet to start" in msg_l or "not started" in msg_l:
            run_state = TrainRunState.NOT_STARTED
        elif "arrived at destination" in msg_l or (body.get("stations") and progress_pct >= 99.5):
            run_state = TrainRunState.ARRIVED
        else:
            run_state = TrainRunState.IN_TRANSIT

        source_code = stops[0].station_code if stops else (catalog_meta.stops[0].station_code if catalog_meta else "")
        source_name = stops[0].station_name if stops else (catalog_meta.stops[0].station_name if catalog_meta else "")
        dest_code = stops[-1].station_code if stops else (catalog_meta.stops[-1].station_code if catalog_meta else "")
        dest_name = stops[-1].station_name if stops else (catalog_meta.stops[-1].station_name if catalog_meta else "")

        return TrainLiveStatus(
            train_number=train_number,
            train_name=train_name,
            train_type=train_type,
            source_code=source_code,
            source_name=source_name,
            destination_code=dest_code,
            destination_name=dest_name,
            journey_date=journey_date,
            run_state=run_state,
            delay_severity=classify_delay(current_delay),
            current_delay_minutes=current_delay,
            average_speed_kmph=_to_float(body.get("average_speed") or body.get("avg_speed"), 0.0),
            current_station_code=current_code or None,
            current_station_name=current_name or None,
            next_station_code=next_stop.station_code if next_stop else None,
            next_station_name=next_stop.station_name if next_stop else None,
            next_station_eta=next_stop.expected_arrival if next_stop else None,
            next_station_platform=next_stop.platform if next_stop else None,
            status_message=raw_msg,
            map_position=provider_position(body.get("current_location") or body.get("currentLocation")),
            distance_covered_km=covered,
            total_distance_km=total_dist,
            progress_pct=progress_pct,
            last_updated_ist=datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            data_source=f"rapidapi:{self.host}",
            is_demo=False,
            stops=stops,
        )
