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
from app.data.station_coords import get_station_coords, read_coords
from app.data.trains_catalog import TRAIN_BY_NUMBER, search_catalog
from app.models import (
    BetweenStationsResponse,
    BetweenTrainItem,
    RoutePoint,
    StationOption,
    StationStatus,
    StationStop,
    TrainLiveStatus,
    TrainRunState,
    TrainSummary,
)
from app.providers.base import LiveRailProvider, ProviderError, TrainNotFoundError, classify_delay
from app.services.cache import TTLCache
from app.services.train_map import provider_position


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
        # Cache trains-between-stations results for 1 hour to save API quota.
        self.between_cache: TTLCache[BetweenStationsResponse] = TTLCache(
            ttl_seconds=3600,
            stale_ttl_seconds=86400,
            max_size=256,
        )
        # Cache all-India station autocomplete queries for 24 hours.
        self.station_cache: TTLCache[list[StationOption]] = TTLCache(
            ttl_seconds=86400,
            stale_ttl_seconds=86400,
            max_size=512,
        )
        # Cache all-India train name/number search queries for 24 hours.
        self.train_search_cache: TTLCache[list[TrainSummary]] = TTLCache(
            ttl_seconds=86400,
            stale_ttl_seconds=86400,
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
        if not cleaned or not self.api_key:
            return summaries[:limit]

        # Query RailRadar's live all-India train search (24h cached) for any train name or number.
        remote: list[TrainSummary] = []
        if len(cleaned) >= 2:
            cache_key = cleaned.lower()
            cached = self.train_search_cache.get(cache_key)
            if cached is not None:
                remote = cached
            else:
                try:
                    async with httpx.AsyncClient(timeout=self.timeout) as client:
                        resp = await client.get(
                            f"{self.base_url}/v1/trains/search",
                            params={"q": cleaned},
                            headers=self._headers(),
                        )
                        if resp.status_code == 200:
                            payload = resp.json()
                            raw_list = payload.get("data") if isinstance(payload, dict) else []
                            if isinstance(raw_list, list):
                                for item in raw_list:
                                    if not isinstance(item, dict):
                                        continue
                                    num = str(item.get("number") or item.get("trainNumber") or "").strip()
                                    if not num:
                                        continue
                                    run_days = [str(d).capitalize()[:3] for d in (item.get("runDays") or []) if d]
                                    remote.append(
                                        TrainSummary(
                                            train_number=num,
                                            train_name=str(item.get("name") or item.get("trainName") or f"Train {num}"),
                                            train_type=str(item.get("type") or item.get("trainType") or "Express"),
                                            source_code=str(item.get("source") or item.get("sourceCode") or ""),
                                            source_name=str(item.get("sourceName") or ""),
                                            destination_code=str(item.get("dest") or item.get("destinationCode") or ""),
                                            destination_name=str(item.get("destName") or item.get("destination") or ""),
                                            total_distance_km=_to_float(item.get("distance"), 0.0),
                                            runs_on=run_days,
                                            is_featured=False,
                                        )
                                    )
                                if remote:
                                    self.train_search_cache.set(cache_key, remote)
                except (httpx.HTTPError, ValueError):
                    remote = self.train_search_cache.get_stale(cache_key) or []

        # Merge unique results (keep exact live RailRadar popularity matches right alongside local featured hits)
        merged: list[TrainSummary] = []
        seen: set[str] = set()
        for item in (*summaries, *remote):
            if item.train_number not in seen:
                seen.add(item.train_number)
                merged.append(item)
            if len(merged) >= limit:
                break
        return merged[:limit]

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
        raw_speed = loc.get("speedKmh")
        if raw_speed is None:
            raw_speed = loc.get("speedKmph")
        measured = _to_float(raw_speed, -1.0)
        reported_speed = round(measured, 1) if 0 <= measured <= 600 else None
        speed_kmph = reported_speed if reported_speed is not None else round(max(0.0, _to_float(train_info.get("avgSpeed"), 0.0)), 1)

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
        map_path: list[RoutePoint] = []
        if isinstance(raw_stops, list) and raw_stops:
            has_halt_flags = any(isinstance(s, dict) and "isHalt" in s for s in raw_stops)
            if has_halt_flags:
                last_idx = len(raw_stops) - 1
                for idx, st in enumerate(raw_stops):
                    if not isinstance(st, dict):
                        continue
                    # Preserve passing points for the map without crowding the timeline.
                    code = str(st.get("stationCode") or st.get("code") or "").strip()
                    lat, lng = read_coords(st) or get_station_coords(code)
                    if lat is not None and lng is not None:
                        km = _to_float(st.get("distance", st.get("distanceKm")), -1)
                        map_path.append(RoutePoint(latitude=lat, longitude=lng,
                                                   distance_km=km if km >= 0 else None))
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

                lat, lng = read_coords(st) or get_station_coords(code)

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
        position = provider_position(loc)
        if data.get("isLive") is False and "estimat" not in tracking_mode.lower():
            tracking_mode = "estimated:" + tracking_mode
        if position and "estimat" in tracking_mode.lower():
            position.kind = "estimate"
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
            reported_speed_kmph=reported_speed,
            current_station_code=cur_code,
            current_station_name=cur_name,
            next_station_code=next_stop.station_code if next_stop else None,
            next_station_name=next_stop.station_name if next_stop else None,
            next_station_eta=next_stop.expected_arrival if next_stop else None,
            next_station_platform=next_stop.platform if next_stop else None,
            status_message=status_message,
            map_position=position,
            map_path=map_path,
            distance_covered_km=covered_dist,
            total_distance_km=total_dist,
            progress_pct=progress_pct,
            coach_position=str(train_info.get("coachPosition") or data.get("coachPosition") or "").strip() or None,
            last_updated_ist=updated_dt.strftime("%Y-%m-%d %H:%M:%S IST"),
            data_source=f"railradar:{tracking_mode}",
            is_demo=False,
            stops=stops,
        )

    async def search_stations(self, query: str, limit: int = 8) -> list[StationOption]:
        cleaned = query.strip()
        if len(cleaned) < 2 or not self.api_key:
            return []
        cache_key = cleaned.lower()
        cached = self.station_cache.get(cache_key)
        if cached is not None:
            return cached[:limit]
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(
                    f"{self.base_url}/v1/stations/search",
                    params={"q": cleaned},
                    headers=self._headers(),
                )
                if resp.status_code != 200:
                    return []
                payload = resp.json()
        except (httpx.HTTPError, ValueError):
            return []

        raw = payload.get("data") if isinstance(payload, dict) else []
        if not isinstance(raw, list):
            return []
        options: list[StationOption] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            code = str(item.get("code") or "").strip().upper()
            name = str(item.get("name") or code).strip()
            if not code:
                continue
            options.append(StationOption(code=code, name=name, state=str(item.get("city") or "")))
        if options:
            self.station_cache.set(cache_key, options)
        return options[:limit]

    async def find_trains_between(
        self,
        from_code: str,
        to_code: str,
        journey_date: str | None = None,
    ) -> BetweenStationsResponse:
        src = from_code.strip().upper()
        dst = to_code.strip().upper()
        if not self.api_key:
            raise ProviderError("RAILRADAR_API_KEY is not configured.", status_code=503)

        norm_date: str | None = None
        weekday_filter: str | None = None
        if journey_date:
            try:
                d_obj = date.fromisoformat(journey_date)
                norm_date = d_obj.isoformat()
                weekday_filter = d_obj.strftime("%a").lower()
            except ValueError:
                norm_date = None

        base_key = f"{src}:{dst}"
        cached = self.between_cache.get(base_key)
        if cached is not None:
            return self._filter_between_by_date(cached, norm_date, weekday_filter, cached=True)

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(
                    f"{self.base_url}/v1/trains/between/{src}/{dst}",
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            stale = self.between_cache.get_stale(base_key)
            if stale is not None:
                return self._filter_between_by_date(stale, norm_date, weekday_filter, cached=True)
            raise ProviderError("RailRadar between-stations API timed out.", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"RailRadar network error: {exc}", status_code=502) from exc

        if resp.status_code == 404:
            return BetweenStationsResponse(
                from_code=src, from_name=src, to_code=dst, to_name=dst,
                journey_date=norm_date, count=0, data_source="railradar:database", is_demo=False, trains=[],
            )
        if resp.status_code in {401, 403}:
            raise ProviderError("RailRadar rejected RAILRADAR_API_KEY (401/403).", status_code=502)
        if resp.status_code == 429:
            stale = self.between_cache.get_stale(base_key)
            if stale is not None:
                return self._filter_between_by_date(stale, norm_date, weekday_filter, cached=True)
            raise ProviderError("RailRadar rate limit reached.", status_code=429)
        if resp.status_code >= 400:
            raise ProviderError(f"RailRadar returned HTTP {resp.status_code}.", status_code=502)

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderError("Invalid JSON from RailRadar between-stations API.", status_code=502) from exc

        parsed = self.normalize_between_payload(src, dst, payload)
        self.between_cache.set(base_key, parsed)
        return self._filter_between_by_date(parsed, norm_date, weekday_filter, cached=False)

    def normalize_between_payload(
        self,
        from_code: str,
        to_code: str,
        payload: dict[str, Any],
    ) -> BetweenStationsResponse:
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
        src_obj = data.get("from") if isinstance(data.get("from"), dict) else {}
        dst_obj = data.get("to") if isinstance(data.get("to"), dict) else {}
        raw_trains = data.get("trains") if isinstance(data.get("trains"), list) else []

        items: list[BetweenTrainItem] = []
        for entry in raw_trains:
            if not isinstance(entry, dict):
                continue
            tinfo = entry.get("train") if isinstance(entry.get("train"), dict) else entry
            efrom = entry.get("from") if isinstance(entry.get("from"), dict) else {}
            eto = entry.get("to") if isinstance(entry.get("to"), dict) else {}
            num = str(tinfo.get("number") or tinfo.get("trainNumber") or "").strip()
            if not num:
                continue
            run_days_raw = tinfo.get("runDays") or []
            runs_on = [str(d).capitalize()[:3] for d in run_days_raw if d]
            items.append(
                BetweenTrainItem(
                    train_number=num,
                    train_name=str(tinfo.get("name") or tinfo.get("trainName") or f"Train {num}"),
                    train_type=str(tinfo.get("type") or tinfo.get("trainType") or "Express"),
                    from_code=str(efrom.get("code") or src_obj.get("code") or from_code),
                    from_name=str(efrom.get("name") or src_obj.get("name") or from_code),
                    departure_time=_format_time(efrom.get("departure")) or "--",
                    from_day=max(1, _to_int(efrom.get("day"), 1)),
                    to_code=str(eto.get("code") or dst_obj.get("code") or to_code),
                    to_name=str(eto.get("name") or dst_obj.get("name") or to_code),
                    arrival_time=_format_time(eto.get("arrival")) or "--",
                    to_day=max(1, _to_int(eto.get("day"), 1)),
                    distance_km=round(_to_float(entry.get("distance"), 0.0), 1),
                    duration_minutes=max(0, _to_int(entry.get("duration"), 0)),
                    halts_between=max(0, _to_int(entry.get("totalHaltsBetween"), 0)),
                    runs_on=runs_on,
                )
            )

        items.sort(key=lambda item: item.departure_time)
        source_detail = str(meta.get("source") or "database").strip()
        return BetweenStationsResponse(
            from_code=str(src_obj.get("code") or from_code),
            from_name=str(src_obj.get("name") or from_code),
            to_code=str(dst_obj.get("code") or to_code),
            to_name=str(dst_obj.get("name") or to_code),
            count=len(items),
            data_source=f"railradar:{source_detail}",
            is_demo=False,
            trains=items,
        )

    def _filter_between_by_date(
        self,
        response: BetweenStationsResponse,
        norm_date: str | None,
        weekday_filter: str | None,
        *,
        cached: bool,
    ) -> BetweenStationsResponse:
        if not weekday_filter:
            return response.model_copy(update={"journey_date": norm_date, "cached": cached})
        filtered = [
            t for t in response.trains
            if not t.runs_on or weekday_filter in [d.lower()[:3] for d in t.runs_on]
        ]
        return response.model_copy(
            update={
                "journey_date": norm_date,
                "count": len(filtered),
                "cached": cached,
                "trains": filtered,
            }
        )
