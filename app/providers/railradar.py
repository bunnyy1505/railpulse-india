"""RailRadar API provider (https://api.railradar.in — free developer tier).

Fetches live running status via:
    GET {base_url}/v1/trains/{train_number}/live
and caches static train schedule/route for 24 hours via:
    GET {base_url}/v1/trains/{train_number}
using `Authorization: Bearer <RAILRADAR_API_KEY>` (keys prefixed with `rg_`).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx

from app.config import IST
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


def _format_time(raw: Any) -> str | None:
    if not raw:
        return None
    text = str(raw).strip()
    if "T" in text:
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(IST)
            return dt.strftime("%H:%M")
        except ValueError:
            pass
    return text[:5] if len(text) >= 5 and text[2] == ":" else text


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
        # Static train schedules rarely change — caching for 24h cuts live API calls by 50%.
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
                train_info = sdata.get("train") if isinstance(sdata.get("train"), dict) else sdata
                raw_stops = sdata.get("route") or sdata.get("stops") or sdata.get("stations") or []
                src = raw_stops[0] if raw_stops else {}
                dst = raw_stops[-1] if raw_stops else {}
                summaries.insert(
                    0,
                    TrainSummary(
                        train_number=cleaned,
                        train_name=str(train_info.get("trainName") or train_info.get("name") or f"Train {cleaned}"),
                        train_type=str(train_info.get("type") or train_info.get("trainType") or "Express"),
                        source_code=str(src.get("stationCode") or src.get("code") or train_info.get("sourceStationCode") or ""),
                        source_name=str(src.get("stationName") or src.get("name") or ""),
                        destination_code=str(dst.get("stationCode") or dst.get("code") or train_info.get("destinationStationCode") or ""),
                        destination_name=str(dst.get("stationName") or dst.get("name") or ""),
                        total_distance_km=_to_float(dst.get("distance") or dst.get("distanceKm"), 0.0),
                        runs_on=[],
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

        # Fetch schedule only if live payload doesn't already contain full route stops (and it's 24h cached).
        ldata = live_payload.get("data") if isinstance(live_payload.get("data"), dict) else live_payload
        has_inline_route = bool(ldata.get("route") or ldata.get("stops") or ldata.get("stations"))
        schedule_payload = None if has_inline_route else await self._fetch_schedule(cleaned)

        return self.normalize_payload(
            train_number=cleaned,
            journey_date=params.get("date") or str(ldata.get("journeyDate") or datetime.now(IST).date().isoformat()),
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
        train_info = sched_data.get("train") if isinstance(sched_data.get("train"), dict) else sched_data

        catalog_meta = TRAIN_BY_NUMBER.get(train_number)
        train_name = str(
            data.get("trainName")
            or data.get("name")
            or train_info.get("trainName")
            or train_info.get("name")
            or (catalog_meta.train_name if catalog_meta else f"Train {train_number}")
        )
        train_type = str(
            data.get("trainType")
            or train_info.get("type")
            or train_info.get("trainType")
            or (catalog_meta.train_type if catalog_meta else "Express")
        )

        delay_min = max(
            0,
            _to_int(
                data.get("overallDelayMinutes")
                if "overallDelayMinutes" in data
                else data.get("delayMinutes", data.get("delay", 0)),
                0,
            ),
        )

        loc = data.get("currentLocation") if isinstance(data.get("currentLocation"), dict) else {}
        cur_code = str(loc.get("stationCode") or loc.get("code") or data.get("currentStationCode") or "").strip() or None
        cur_name = str(loc.get("stationName") or loc.get("name") or "").strip() or None
        loc_status = str(loc.get("status") or data.get("status") or "").lower()
        seg_progress = min(1.0, max(0.0, _to_float(loc.get("segmentProgress"), 0.0)))
        speed_kmph = round(max(0.0, _to_float(loc.get("speedKmh") or loc.get("speedKmph") or data.get("speedKmh"), 0.0)), 1)

        exceptions = data.get("exceptions") if isinstance(data.get("exceptions"), list) else []
        exc_blob = " ".join(str(e).lower() for e in exceptions)

        if "cancel" in exc_blob or "cancel" in loc_status:
            run_state = TrainRunState.CANCELLED
        elif "not_started" in loc_status or "not started" in loc_status or "scheduled" in loc_status or "yet" in loc_status:
            run_state = TrainRunState.NOT_STARTED
        elif "completed" in loc_status or "terminated" in loc_status or "reached destination" in loc_status:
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

        stops: list[StationStop] = []
        passed_current = False
        cur_idx: int | None = None

        if isinstance(raw_stops, list) and raw_stops:
            for idx, st in enumerate(raw_stops):
                if not isinstance(st, dict):
                    continue
                code = str(st.get("stationCode") or st.get("code") or f"ST{idx}").strip()
                name = str(st.get("stationName") or st.get("name") or code).strip()
                dist = _to_float(st.get("distance") if "distance" in st else st.get("distanceKm"), 0.0)
                st_delay = max(
                    0,
                    _to_int(
                        st.get("delayMinutes")
                        if "delayMinutes" in st
                        else st.get("arrivalDelayMinutes", st.get("delay", delay_min)),
                        delay_min,
                    ),
                )
                is_cur = bool(cur_code and code == cur_code)
                if is_cur:
                    cur_idx = len(stops)
                    cur_name = cur_name or name
                    st_status = StationStatus.AT_STATION if ("arriv" in loc_status or "halt" in loc_status) else StationStatus.DEPARTED
                    passed_current = True
                elif cur_code and not passed_current:
                    st_status = StationStatus.DEPARTED
                elif run_state == TrainRunState.ARRIVED:
                    st_status = StationStatus.DEPARTED
                else:
                    st_status = StationStatus.UPCOMING

                stops.append(
                    StationStop(
                        sequence=idx + 1,
                        station_code=code,
                        station_name=name,
                        state=str(st.get("state") or ""),
                        distance_km=dist,
                        day=max(1, _to_int(st.get("day"), 1)),
                        scheduled_arrival=_format_time(st.get("scheduledArrival") or st.get("arrivalTime") or st.get("arrival")),
                        scheduled_departure=_format_time(st.get("scheduledDeparture") or st.get("departureTime") or st.get("departure")),
                        expected_arrival=_format_time(
                            st.get("expectedArrival") or st.get("actualArrival") or st.get("eta") or st.get("scheduledArrival") or st.get("arrival")
                        ),
                        expected_departure=_format_time(
                            st.get("expectedDeparture") or st.get("actualDeparture") or st.get("etd") or st.get("scheduledDeparture") or st.get("departure")
                        ),
                        halt_minutes=max(0, _to_int(st.get("haltMinutes") or st.get("halt"), 0)),
                        delay_minutes=st_delay if st_status != StationStatus.DEPARTED or is_cur else st_delay,
                        platform=str(st.get("platform")).strip() if st.get("platform") else None,
                        status=st_status,
                    )
                )
        elif catalog_meta:
            for idx, st in enumerate(catalog_meta.stops):
                is_cur = bool(cur_code and st.station_code == cur_code)
                if is_cur:
                    cur_idx = len(stops)
                    cur_name = cur_name or st.station_name
                    st_status = StationStatus.AT_STATION if ("arriv" in loc_status or "halt" in loc_status) else StationStatus.DEPARTED
                    passed_current = True
                elif cur_code and not passed_current:
                    st_status = StationStatus.DEPARTED
                else:
                    st_status = StationStatus.UPCOMING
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
                        delay_minutes=delay_min if not passed_current or is_cur else 0,
                        platform=st.platform,
                        status=st_status,
                    )
                )

        # Next stop & interpolated distance covered from segmentProgress
        next_stop: StationStop | None = None
        if cur_idx is not None and cur_idx + 1 < len(stops):
            next_stop = stops[cur_idx + 1]
        elif not cur_idx:
            next_stop = next((s for s in stops if s.status == StationStatus.UPCOMING), None)

        total_dist = stops[-1].distance_km if stops else (catalog_meta.total_distance_km if catalog_meta else 0.0)
        if run_state == TrainRunState.ARRIVED:
            covered_dist = total_dist
        elif cur_idx is not None:
            base_km = stops[cur_idx].distance_km
            if next_stop and next_stop.distance_km > base_km:
                covered_dist = round(base_km + (next_stop.distance_km - base_km) * seg_progress, 1)
            else:
                covered_dist = base_km
        else:
            covered_dist = 0.0

        progress_pct = round(min(100.0, max(0.0, (covered_dist / max(1.0, total_dist)) * 100.0)), 1) if total_dist > 0 else 0.0

        source_code = stops[0].station_code if stops else (catalog_meta.stops[0].station_code if catalog_meta else (cur_code or ""))
        source_name = stops[0].station_name if stops else (catalog_meta.stops[0].station_name if catalog_meta else (cur_name or ""))
        dest_code = stops[-1].station_code if stops else (catalog_meta.stops[-1].station_code if catalog_meta else "")
        dest_name = stops[-1].station_name if stops else (catalog_meta.stops[-1].station_name if catalog_meta else "")

        parts = []
        if cur_name or cur_code:
            action = loc_status.replace("_", " ").capitalize() if loc_status else "Last reported at"
            parts.append(f"{action} {cur_name or cur_code} ({cur_code or ''}).".replace(" ()", ""))
        if next_stop:
            eta_txt = f" ETA {next_stop.expected_arrival} IST" if next_stop.expected_arrival else ""
            parts.append(f"Next: {next_stop.station_name} ({next_stop.station_code}){eta_txt}.")
        if exceptions:
            parts.append(f"Notice: {len(exceptions)} service exception(s) reported.")
        status_message = " ".join(parts) or "Live running status fetched from RailRadar."

        source_detail = str(meta.get("source") or "live").strip()
        updated_at = str(data.get("lastUpdatedAt") or "")
        if updated_at:
            try:
                updated_ist = datetime.fromisoformat(updated_at.replace("Z", "+00:00")).astimezone(IST).strftime("%Y-%m-%d %H:%M:%S IST")
            except ValueError:
                updated_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        else:
            updated_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")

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
            current_station_name=cur_name or cur_code,
            next_station_code=next_stop.station_code if next_stop else None,
            next_station_name=next_stop.station_name if next_stop else None,
            next_station_eta=next_stop.expected_arrival if next_stop else None,
            next_station_platform=next_stop.platform if next_stop else None,
            status_message=status_message,
            distance_covered_km=covered_dist,
            total_distance_km=total_dist,
            progress_pct=progress_pct,
            last_updated_ist=updated_ist,
            data_source=f"railradar:{source_detail}",
            is_demo=False,
            stops=stops,
        )
