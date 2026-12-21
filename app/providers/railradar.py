"""RailRadar API provider (https://api.railradar.in — free developer tier).

Fetches live running status (including full route, halts, platforms, speeds,
and predicted delays) in a SINGLE call via:
    GET {base_url}/v1/trains/{train_number}/live
using `Authorization: Bearer <RAILRADAR_API_KEY>` (keys prefixed with `rg_`).
Falls back to a 24-hour cached schedule call only if a response omits `route`.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx

from app.config import IST
from app.data.station_coords import get_station_coords
from app.data.trains_catalog import TRAIN_BY_NUMBER, search_catalog
from app.models import StationStatus, StationStop, TrainLiveStatus, TrainRunState, TrainSummary
from app.providers.base import LiveRailProvider, ProviderError, TrainNotFoundError, classify_delay
from app.services.cache import TTLCache


def _to_float(raw: Any, default: float = 0.0) -> float:
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _to_int(raw: Any, default: int = 0) -> int:
    if raw is None:
        return default
    try:
        return int(round(float(raw)))
    except (TypeError, ValueError):
        return default


def _parse_iso_dt(raw: Any) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if "T" not in text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(IST)
    except ValueError:
        return None


def _format_time(raw: Any) -> str | None:
    if not raw:
        return None
    dt = _parse_iso_dt(raw)
    if dt is not None:
        return dt.strftime("%H:%M")
    text = str(raw).strip()
    return text[:5] if len(text) >= 5 and text[2] == ":" else text


def _compute_halt_minutes(stop: dict[str, Any]) -> int:
    if stop.get("haltMinutes") is not None:
        return max(0, _to_int(stop.get("haltMinutes"), 0))
    if stop.get("halt") is not None:
        return max(0, _to_int(stop.get("halt"), 0))
    arr_dt = _parse_iso_dt(stop.get("scheduledArrival"))
    dep_dt = _parse_iso_dt(stop.get("scheduledDeparture"))
    if arr_dt and dep_dt and dep_dt >= arr_dt:
        return int(round((dep_dt - arr_dt).total_seconds() / 60.0))
    return 0


class RailRadarProvider(LiveRailProvider):
    """Pluggable provider for the RailRadar REST API (api.railradar.in)."""

    name = "railradar"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.railradar.in",
        timeout: float = 12.0,
        route_cache_ttl_seconds: int = 86400,
    ) -> None:
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # Static train schedules rarely change — caching for 24h cuts live API calls when fallback is needed.
        self.route_cache: TTLCache[dict[str, Any]] = TTLCache(
            ttl_seconds=route_cache_ttl_seconds,
            stale_ttl_seconds=route_cache_ttl_seconds,
            max_size=512,
        )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    async def search_trains(self, query: str, limit: int = 10) -> list[TrainSummary]:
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
        cleaned = query.strip()
        if not cleaned or not self.api_key or len(summaries) >= min(limit, 3):
            return summaries[:limit]

        # If user typed a 5-digit number not in local catalog, fetch basic schedule metadata directly.
        if cleaned.isdigit() and len(cleaned) == 5 and all(s.train_number != cleaned for s in summaries):
            sched = await self._fetch_schedule(cleaned)
            if sched:
                sdata = sched.get("data") if isinstance(sched.get("data"), dict) else sched
                tinfo = sdata.get("train") if isinstance(sdata.get("train"), dict) else sdata
                src_obj = tinfo.get("source") if isinstance(tinfo.get("source"), dict) else {}
                dst_obj = tinfo.get("destination") if isinstance(tinfo.get("destination"), dict) else {}
                summaries.insert(
                    0,
                    TrainSummary(
                        train_number=cleaned,
                        train_name=str(tinfo.get("name") or tinfo.get("trainName") or f"Train {cleaned}"),
                        train_type=str(tinfo.get("type") or tinfo.get("trainType") or "Express"),
                        source_code=str(src_obj.get("code") or tinfo.get("sourceStationCode") or ""),
                        source_name=str(src_obj.get("name") or ""),
                        destination_code=str(dst_obj.get("code") or tinfo.get("destinationStationCode") or ""),
                        destination_name=str(dst_obj.get("name") or ""),
                        total_distance_km=_to_float(tinfo.get("distance"), 0.0),
                        runs_on=list(tinfo.get("runDays") or []),
                        is_featured=False,
                    ),
                )
        return summaries[:limit]

    async def _fetch_schedule(self, train_number: str) -> dict[str, Any] | None:
        cached = self.route_cache.get(train_number)
        if cached is not None:
            return cached
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(
                    f"{self.base_url}/v1/trains/{train_number}",
                    headers=self._headers(),
                )
                if resp.status_code == 200:
                    payload = resp.json()
                    if isinstance(payload, dict):
                        self.route_cache.set(train_number, payload)
                        return payload
        except (httpx.HTTPError, ValueError):
            return self.route_cache.get_stale(train_number)
        return self.route_cache.get_stale(train_number)

    async def get_live_status(self, train_number: str, journey_date: str | None = None) -> TrainLiveStatus:
        cleaned = train_number.strip()
        if not self.api_key:
            raise ProviderError(
                "RAILRADAR_API_KEY is not configured. Add your rg_* key to .env.",
                status_code=503,
            )

        params: dict[str, str] = {}
        if journey_date:
            try:
                params["date"] = date.fromisoformat(journey_date).isoformat()
            except ValueError:
                pass

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                live_resp = await client.get(
                    f"{self.base_url}/v1/trains/{cleaned}/live",
                    params=params,
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            raise ProviderError("RailRadar API timed out. Please retry shortly.", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"RailRadar API network error: {exc}", status_code=502) from exc

        if live_resp.status_code == 404:
            raise TrainNotFoundError(cleaned)
        if live_resp.status_code in {401, 403}:
            raise ProviderError("RailRadar rejected RAILRADAR_API_KEY (401/403).", status_code=502)
        if live_resp.status_code == 429:
            raise ProviderError("RailRadar rate limit reached. Try again shortly.", status_code=429)
        if live_resp.status_code >= 400:
            raise ProviderError(f"RailRadar returned HTTP {live_resp.status_code}.", status_code=502)

        try:
            live_payload = live_resp.json()
        except ValueError as exc:
            raise ProviderError("Invalid JSON response from RailRadar API.", status_code=502) from exc

        if isinstance(live_payload, dict) and live_payload.get("success") is False:
            err_msg = str(live_payload.get("error") or live_payload.get("message") or "Upstream error")
            raise ProviderError(f"RailRadar error: {err_msg}", status_code=502)

        ldata = live_payload.get("data") if isinstance(live_payload.get("data"), dict) else live_payload
        has_inline_route = bool(ldata.get("route") or ldata.get("stops") or ldata.get("stations"))
        schedule_payload = None if has_inline_route else await self._fetch_schedule(cleaned)

        return self.normalize_payload(
            train_number=cleaned,
            journey_date=params.get("date")
            or str(ldata.get("startDate") or ldata.get("journeyDate") or datetime.now(IST).date().isoformat()),
            live_payload=live_payload,
            schedule_payload=schedule_payload,
        )

    def normalize_payload(
        self,
        train_number: str,
        journey_date: str,
        live_payload: dict[str, Any],
        schedule_payload: dict[str, Any] | None = None,
    ) -> TrainLiveStatus:
        data = live_payload.get("data") if isinstance(live_payload.get("data"), dict) else live_payload
        meta = live_payload.get("meta") if isinstance(live_payload.get("meta"), dict) else {}

        sched_data: dict[str, Any] = {}
        if isinstance(schedule_payload, dict):
            sched_data = schedule_payload.get("data") if isinstance(schedule_payload.get("data"), dict) else schedule_payload
        train_info = (
            data.get("train")
            if isinstance(data.get("train"), dict)
            else sched_data.get("train")
            if isinstance(sched_data.get("train"), dict)
            else sched_data
        )

        catalog_meta = TRAIN_BY_NUMBER.get(train_number)
        train_name = str(
            data.get("trainName")
            or train_info.get("name")
            or train_info.get("trainName")
            or (catalog_meta.train_name if catalog_meta else f"Train {train_number}")
        )
        train_type = str(
            train_info.get("type")
            or data.get("trainType")
            or (catalog_meta.train_type if catalog_meta else "Express")
        )

        loc = data.get("currentLocation") if isinstance(data.get("currentLocation"), dict) else {}
        prev_halt = data.get("previousHalt") if isinstance(data.get("previousHalt"), dict) else {}
        next_halt = data.get("nextHalt") if isinstance(data.get("nextHalt"), dict) else {}

        delay_min = max(
            0,
            _to_int(
                data.get("delayMinutes")
                if "delayMinutes" in data
                else data.get("overallDelayMinutes", loc.get("delayMinutes", 0)),
                0,
            ),
        )

        cur_code = str(loc.get("stationCode") or loc.get("code") or prev_halt.get("stationCode") or "").strip() or None
        cur_name = str(loc.get("stationName") or loc.get("name") or prev_halt.get("stationName") or cur_code or "").strip() or None
        loc_status = str(loc.get("status") or "").lower()
        top_status = str(data.get("status") or "").lower()
        speed_kmph = round(max(0.0, _to_float(loc.get("speedKmh") or loc.get("speedKmph") or train_info.get("avgSpeed"), 0.0)), 1)

        exceptions = data.get("exceptions") if isinstance(data.get("exceptions"), list) else []
        exc_blob = " ".join(str(e).lower() for e in exceptions)

        if "cancel" in exc_blob or "cancel" in top_status:
            run_state = TrainRunState.CANCELLED
        elif any(k in top_status for k in ("not_started", "not started", "scheduled", "yet")):
            run_state = TrainRunState.NOT_STARTED
        elif any(k in top_status for k in ("completed", "arrived", "terminated")):
            run_state = TrainRunState.ARRIVED
        else:
            run_state = TrainRunState.IN_TRANSIT

        raw_stops = (
            data.get("route")
            or data.get("stops")
            or data.get("stations")
            or sched_data.get("route")
            or sched_data.get("stops")
            or sched_data.get("stations")
            or []
        )

        # Keep the timeline crisp: show scheduled halts (isHalt=True) plus origin & destination
        # (Live RailRadar responses include 150-250 non-halt passing cabins!).
        filtered_raw: list[dict[str, Any]] = []
        if isinstance(raw_stops, list) and raw_stops:
            has_halt_flags = any(isinstance(s, dict) and "isHalt" in s for s in raw_stops)
            if has_halt_flags:
                last_idx = len(raw_stops) - 1
                for idx, st in enumerate(raw_stops):
                    if not isinstance(st, dict):
                        continue
                    if idx == 0 or idx == last_idx or st.get("isHalt"):
                        filtered_raw.append(st)
            else:
                filtered_raw = [s for s in raw_stops if isinstance(s, dict)]

        stops: list[StationStop] = []
        next_halt_code = str(next_halt.get("stationCode") or "").strip() or None
        prev_halt_code = str(prev_halt.get("stationCode") or "").strip() or None

        if filtered_raw:
            for idx, st in enumerate(filtered_raw):
                code = str(st.get("stationCode") or st.get("code") or f"ST{idx}").strip()
                name = str(st.get("stationName") or st.get("name") or code).strip()
                dist = _to_float(st.get("distance") if "distance" in st else st.get("distanceKm"), 0.0)
                st_raw_status = str(st.get("status") or "").lower()

                if "depart" in st_raw_status:
                    st_status = StationStatus.DEPARTED
                elif "arriv" in st_raw_status or "halt" in st_raw_status or "at_station" in st_raw_status:
                    st_status = StationStatus.AT_STATION
                elif "upcoming" in st_raw_status:
                    st_status = StationStatus.UPCOMING
                elif run_state == TrainRunState.ARRIVED:
                    st_status = StationStatus.DEPARTED
                elif cur_code and code == cur_code:
                    st_status = StationStatus.AT_STATION if ("arriv" in loc_status or "halt" in loc_status) else StationStatus.DEPARTED
                else:
                    st_status = StationStatus.UPCOMING

                st_delay = max(
                    0,
                    _to_int(
                        st.get("delayArrival")
                        if st.get("delayArrival") is not None
                        else st.get("delayDeparture")
                        if st.get("delayDeparture") is not None
                        else st.get("delayMinutes", delay_min),
                        delay_min,
                    ),
                )

                lat = _to_float(st.get("lat") or st.get("latitude"), 0.0) or None
                lng = _to_float(st.get("lng") or st.get("lon") or st.get("longitude"), 0.0) or None
                if lat is None or lng is None:
                    lat, lng = get_station_coords(code)

                stops.append(
                    StationStop(
                        sequence=idx + 1,
                        station_code=code,
                        station_name=name,
                        state=str(st.get("state") or ""),
                        distance_km=dist,
                        day=max(1, _to_int(st.get("arrivalDay") or st.get("departureDay") or st.get("day"), 1)),
                        scheduled_arrival=_format_time(st.get("scheduledArrival") or st.get("arrivalTime") or st.get("arrival")),
                        scheduled_departure=_format_time(st.get("scheduledDeparture") or st.get("departureTime") or st.get("departure")),
                        expected_arrival=_format_time(
                            st.get("actualArrival") or st.get("expectedArrival") or st.get("eta") or st.get("scheduledArrival") or st.get("arrival")
                        ),
                        expected_departure=_format_time(
                            st.get("actualDeparture") or st.get("expectedDeparture") or st.get("etd") or st.get("scheduledDeparture") or st.get("departure")
                        ),
                        halt_minutes=_compute_halt_minutes(st),
                        delay_minutes=st_delay,
                        platform=str(st.get("platform")).strip() if st.get("platform") else None,
                        status=st_status,
                        latitude=lat,
                        longitude=lng,
                    )
                )
        elif catalog_meta:
            for idx, st in enumerate(catalog_meta.stops):
                stops.append(
                    StationStop(
                        sequence=idx + 1,
                        station_code=st.station_code,
                        station_name=st.station_name,
                        state=st.state,
                        distance_km=st.distance_km,
                        day=st.day,
                        scheduled_arrival=st.arrival,
                        scheduled_departure=st.departure,
                        expected_arrival=st.arrival,
                        expected_departure=st.departure,
                        halt_minutes=st.halt_minutes,
                        delay_minutes=delay_min,
                        platform=st.platform,
                        status=StationStatus.UPCOMING,
                    )
                )

        next_stop: StationStop | None = None
        if next_halt_code:
            next_stop = next((s for s in stops if s.station_code == next_halt_code), None)
        if next_stop is None:
            next_stop = next((s for s in stops if s.status == StationStatus.UPCOMING), None)

        src_obj = train_info.get("source") if isinstance(train_info.get("source"), dict) else {}
        dst_obj = train_info.get("destination") if isinstance(train_info.get("destination"), dict) else {}
        total_dist = _to_float(
            train_info.get("distance"),
            stops[-1].distance_km if stops else (catalog_meta.total_distance_km if catalog_meta else 0.0),
        )

        if run_state == TrainRunState.ARRIVED:
            covered_dist = total_dist
        elif loc.get("distanceFromOriginKm") is not None:
            covered_dist = round(min(total_dist, max(0.0, _to_float(loc.get("distanceFromOriginKm"), 0.0))), 1)
        elif prev_halt.get("distance") is not None:
            covered_dist = round(_to_float(prev_halt.get("distance"), 0.0), 1)
        else:
            covered_dist = 0.0

        progress_pct = round(min(100.0, max(0.0, (covered_dist / max(1.0, total_dist)) * 100.0)), 1) if total_dist > 0 else 0.0

        source_code = str(src_obj.get("code") or (stops[0].station_code if stops else (cur_code or "")))
        source_name = str(src_obj.get("name") or (stops[0].station_name if stops else (cur_name or "")))
        dest_code = str(dst_obj.get("code") or (stops[-1].station_code if stops else ""))
        dest_name = str(dst_obj.get("name") or (stops[-1].station_name if stops else ""))

        parts = []
        if cur_name and cur_code:
            action = loc_status.replace("_", " ").capitalize() if loc_status else "Last seen near"
            pass_tag = " (passing through)" if loc.get("isHalt") is False else ""
            parts.append(f"{action} {cur_name} ({cur_code}){pass_tag}.")
        if prev_halt_code and next_halt_code and cur_code not in {prev_halt_code, next_halt_code}:
            parts.append(f"Between {prev_halt.get('stationName') or prev_halt_code} and {next_halt.get('stationName') or next_halt_code}.")
        if next_stop:
            eta_txt = f" ETA {next_stop.expected_arrival} IST" if next_stop.expected_arrival else ""
            pf_txt = f", PF {next_stop.platform}" if next_stop.platform else ""
            parts.append(f"Next halt: {next_stop.station_name} ({next_stop.station_code}){eta_txt}{pf_txt}.")
        if exceptions:
            parts.append(f"Notice: {len(exceptions)} service exception(s) reported.")
        status_message = " ".join(parts) or "Live running status fetched from RailRadar."

        tracking_mode = str(data.get("trackingMode") or meta.get("source") or "live").strip()
        updated_dt = _parse_iso_dt(data.get("lastUpdatedAt")) or datetime.now(IST)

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
            delay_severity=classify_delay(delay_min),
            current_delay_minutes=delay_min,
            average_speed_kmph=speed_kmph,
            current_station_code=cur_code,
            current_station_name=cur_name,
            next_station_code=next_stop.station_code if next_stop else None,
            next_station_name=next_stop.station_name if next_stop else None,
            next_station_eta=next_stop.expected_arrival if next_stop else None,
            next_station_platform=next_stop.platform if next_stop else None,
            status_message=status_message,
            distance_covered_km=covered_dist,
            total_distance_km=total_dist,
            progress_pct=progress_pct,
            coach_position=str(train_info.get("coachPosition") or data.get("coachPosition") or "").strip() or None,
            last_updated_ist=updated_dt.strftime("%Y-%m-%d %H:%M:%S IST"),
            data_source=f"railradar:{tracking_mode}",
            is_demo=False,
            stops=stops,
        )
