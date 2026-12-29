"""Railway Engine API provider (https://railengine.vercel.app — free tier, 60 req/min).

Fetches live running status via:
    GET {base_url}/v1/train/{train_number}/status?date=YYYY-MM-DD
and enriches the timeline via:
    GET {base_url}/v1/train/{train_number}/route
using the `x-api-key` header (keys prefixed with `rwe1_`).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx

from app.config import IST
from app.data.station_coords import read_coords
from app.data.trains_catalog import TRAIN_BY_NUMBER, search_catalog
from app.models import StationStatus, StationStop, TrainLiveStatus, TrainRunState, TrainSummary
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


def _map_state(raw_state: str) -> TrainRunState:
    st = (raw_state or "").upper()
    if "CANCEL" in st:
        return TrainRunState.CANCELLED
    if "NOT_STARTED" in st or "YET_TO_START" in st or "SCHEDULED" in st:
        return TrainRunState.NOT_STARTED
    if "ARRIV" in st or "COMPLET" in st or "TERMINAT" in st:
        return TrainRunState.ARRIVED
    if "RUN" in st or "DELAY" in st or "TRANSIT" in st or "HALT" in st:
        return TrainRunState.IN_TRANSIT
    return TrainRunState.UNKNOWN


class RailwayEngineProvider(LiveRailProvider):
    """Pluggable provider for the Railway Engine REST API."""

    name = "railway_engine"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://railway-engine.apkscope.workers.dev",
        timeout: float = 12.0,
        route_cache_ttl_seconds: int = 86400,
    ) -> None:
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # Static train routes rarely change — caching for 24h cuts upstream API calls by 50%!
        self.route_cache: TTLCache[dict[str, Any]] = TTLCache(
            ttl_seconds=route_cache_ttl_seconds,
            stale_ttl_seconds=route_cache_ttl_seconds,
            max_size=512,
        )

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self.api_key}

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

        # Attempt Railway Engine search if available; fail softly back to catalog matches
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(
                    f"{self.base_url}/v1/train/search",
                    params={"q": cleaned},
                    headers=self._headers(),
                )
                if resp.status_code != 200:
                    return summaries[:limit]
                payload = resp.json()
        except (httpx.HTTPError, ValueError):
            return summaries[:limit]

        items = payload.get("data") or []
        if isinstance(items, dict):
            items = items.get("trains") or items.get("results") or [items]

        seen = {s.train_number for s in summaries}
        for item in items:
            if not isinstance(item, dict):
                continue
            num = str(item.get("trainNumber") or item.get("train_number") or "").strip()
            if not num or num in seen:
                continue
            seen.add(num)
            summaries.append(
                TrainSummary(
                    train_number=num,
                    train_name=str(item.get("trainName") or item.get("train_name") or f"Train {num}"),
                    train_type=str(item.get("trainType") or item.get("type") or "Express"),
                    source_code=str(item.get("sourceCode") or item.get("fromCode") or ""),
                    source_name=str(item.get("sourceName") or item.get("fromName") or ""),
                    destination_code=str(item.get("destinationCode") or item.get("toCode") or ""),
                    destination_name=str(item.get("destinationName") or item.get("toName") or ""),
                    total_distance_km=_to_float(item.get("distanceKm") or item.get("distance"), 0.0),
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
            raise ProviderError(
                "RAILWAY_ENGINE_API_KEY is not configured. Get a free rwe1_* key at https://railengine.vercel.app.",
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
                status_resp = await client.get(
                    f"{self.base_url}/v1/train/{cleaned}/status",
                    params=params,
                    headers=self._headers(),
                )
                route_payload: dict[str, Any] | None = None
                if status_resp.status_code == 200:
                    route_payload = self.route_cache.get(cleaned)
                    if route_payload is None:
                        try:
                            route_resp = await client.get(
                                f"{self.base_url}/v1/train/{cleaned}/route",
                                headers=self._headers(),
                            )
                            if route_resp.status_code == 200:
                                parsed_route = route_resp.json()
                                if isinstance(parsed_route, dict):
                                    route_payload = parsed_route
                                    self.route_cache.set(cleaned, parsed_route)
                        except (httpx.HTTPError, ValueError):
                            route_payload = self.route_cache.get_stale(cleaned)
        except httpx.TimeoutException as exc:
            raise ProviderError("Railway Engine API timed out. Please retry shortly.", status_code=504) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Railway Engine API network error: {exc}", status_code=502) from exc

        if status_resp.status_code == 404:
            raise TrainNotFoundError(cleaned)
        if status_resp.status_code in {401, 403}:
            raise ProviderError("Railway Engine rejected RAILWAY_ENGINE_API_KEY (401/403).", status_code=502)
        if status_resp.status_code == 429:
            raise ProviderError("Railway Engine free-tier rate limit reached (60 req/min). Try again soon.", status_code=429)
        if status_resp.status_code >= 400:
            raise ProviderError(f"Railway Engine returned HTTP {status_resp.status_code}.", status_code=502)

        try:
            status_payload = status_resp.json()
        except ValueError as exc:
            raise ProviderError("Invalid JSON response from Railway Engine API.", status_code=502) from exc

        return self.normalize_payload(
            train_number=cleaned,
            journey_date=params.get("date") or datetime.now(IST).date().isoformat(),
            status_payload=status_payload,
            route_payload=route_payload,
        )

    def normalize_payload(
        self,
        train_number: str,
        journey_date: str,
        status_payload: dict[str, Any],
        route_payload: dict[str, Any] | None = None,
    ) -> TrainLiveStatus:
        data = status_payload.get("data") if isinstance(status_payload.get("data"), dict) else status_payload
        meta = status_payload.get("meta") if isinstance(status_payload.get("meta"), dict) else {}

        catalog_meta = TRAIN_BY_NUMBER.get(train_number)
        train_name = str(
            data.get("trainName")
            or data.get("train_name")
            or (catalog_meta.train_name if catalog_meta else f"Train {train_number}")
        )
        train_type = str(
            data.get("trainType")
            or (catalog_meta.train_type if catalog_meta else "Express")
        )

        delay_min = max(0, _to_int(data.get("delayMinutes") if "delayMinutes" in data else data.get("delay_minutes"), 0))
        speed_kmph = max(0.0, _to_float(data.get("speedKmph") if "speedKmph" in data else data.get("speed_kmph"), 0.0))
        run_state = _map_state(str(data.get("state") or ""))

        cur = data.get("currentStation") if isinstance(data.get("currentStation"), dict) else {}
        nxt = data.get("nextStation") if isinstance(data.get("nextStation"), dict) else {}
        prog = data.get("routeProgress") if isinstance(data.get("routeProgress"), dict) else {}

        cur_code = str(cur.get("code") or cur.get("stationCode") or "").strip() or None
        cur_name = str(cur.get("name") or cur.get("stationName") or cur_code or "").strip() or None
        nxt_code = str(nxt.get("code") or nxt.get("stationCode") or "").strip() or None
        nxt_name = str(nxt.get("name") or nxt.get("stationName") or nxt_code or "").strip() or None
        nxt_eta = str(nxt.get("eta") or nxt.get("expectedArrival") or "").strip() or None
        nxt_platform = str(nxt.get("platform") or "").strip() or None

        progress_pct = round(min(100.0, max(0.0, _to_float(prog.get("percent"), 0.0))), 1)

        stops = self._build_stops(
            route_payload=route_payload,
            catalog_meta=catalog_meta,
            cur_code=cur_code,
            cur_name=cur_name,
            nxt_code=nxt_code,
            nxt_name=nxt_name,
            nxt_eta=nxt_eta,
            nxt_platform=nxt_platform,
            delay_min=delay_min,
            cur_dep=str(cur.get("departureActual") or "").strip() or None,
        )

        total_dist = stops[-1].distance_km if stops else (catalog_meta.total_distance_km if catalog_meta else 0.0)
        covered_dist = round((total_dist * progress_pct) / 100.0, 1) if total_dist > 0 else 0.0

        freshness = str(data.get("freshness") or "").strip()
        confidence = str(data.get("confidence") or "").strip()
        source_detail = str(meta.get("source") or "railway-engine").strip()

        status_parts = []
        if cur_name:
            dep_info = f" (departed {cur.get('departureActual')} IST)" if cur.get("departureActual") else ""
            status_parts.append(f"Last reported at {cur_name}{dep_info}.")
        if nxt_name and nxt_eta:
            status_parts.append(f"Next: {nxt_name} ETA {nxt_eta} IST.")
        if freshness or confidence:
            meta_bits = " · ".join(bit for bit in (freshness, f"{confidence} confidence" if confidence else "") if bit)
            status_parts.append(f"[{meta_bits}]")
        status_message = " ".join(status_parts) or f"Live status retrieved from Railway Engine ({source_detail})."

        source_code = stops[0].station_code if stops else (catalog_meta.stops[0].station_code if catalog_meta else (cur_code or ""))
        source_name = stops[0].station_name if stops else (catalog_meta.stops[0].station_name if catalog_meta else (cur_name or ""))
        dest_code = stops[-1].station_code if stops else (catalog_meta.stops[-1].station_code if catalog_meta else (nxt_code or ""))
        dest_name = stops[-1].station_name if stops else (catalog_meta.stops[-1].station_name if catalog_meta else (nxt_name or ""))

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
            next_station_code=nxt_code,
            next_station_name=nxt_name,
            next_station_eta=nxt_eta,
            next_station_platform=nxt_platform,
            status_message=status_message,
            map_position=provider_position(data.get("currentLocation")),
            distance_covered_km=covered_dist,
            total_distance_km=total_dist,
            progress_pct=progress_pct,
            last_updated_ist=datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            data_source=f"railway_engine:{source_detail}",
            is_demo=False,
            cached=bool(meta.get("cached", False)),
            stops=stops,
        )

    def _build_stops(
        self,
        *,
        route_payload: dict[str, Any] | None,
        catalog_meta: Any,
        cur_code: str | None,
        cur_name: str | None,
        nxt_code: str | None,
        nxt_name: str | None,
        nxt_eta: str | None,
        nxt_platform: str | None,
        delay_min: int,
        cur_dep: str | None,
    ) -> list[StationStop]:
        raw_stops: list[dict[str, Any]] = []
        if isinstance(route_payload, dict):
            rdata = route_payload.get("data")
            if isinstance(rdata, dict):
                raw_stops = list(rdata.get("stops") or rdata.get("stations") or [])
            elif isinstance(rdata, list):
                raw_stops = list(rdata)

        stops: list[StationStop] = []
        passed_current = False

        if raw_stops:
            for idx, st in enumerate(raw_stops):
                if not isinstance(st, dict):
                    continue
                code = str(st.get("code") or st.get("stationCode") or f"ST{idx}").strip()
                name = str(st.get("name") or st.get("stationName") or code).strip()
                if cur_code and code == cur_code:
                    status = StationStatus.AT_STATION
                    passed_current = True
                elif cur_code and not passed_current:
                    status = StationStatus.DEPARTED
                else:
                    status = StationStatus.UPCOMING
                lat, lng = read_coords(st) or (None, None)
                stops.append(
                    StationStop(
                        latitude=lat,
                        longitude=lng,
                        sequence=idx + 1,
                        station_code=code,
                        station_name=name,
                        state=str(st.get("state") or ""),
                        distance_km=_to_float(st.get("distanceKm") or st.get("distance"), 0.0),
                        day=max(1, _to_int(st.get("day"), 1)),
                        scheduled_arrival=st.get("scheduledArrival") or st.get("arrival"),
                        scheduled_departure=st.get("scheduledDeparture") or st.get("departure"),
                        expected_arrival=(
                            nxt_eta if (nxt_code and code == nxt_code and nxt_eta) else st.get("expectedArrival") or st.get("arrival")
                        ),
                        expected_departure=(
                            cur_dep if (cur_code and code == cur_code and cur_dep) else st.get("expectedDeparture") or st.get("departure")
                        ),
                        halt_minutes=max(0, _to_int(st.get("haltMinutes") or st.get("halt"), 0)),
                        delay_minutes=delay_min if status != StationStatus.DEPARTED else 0,
                        platform=(
                            nxt_platform
                            if (nxt_code and code == nxt_code and nxt_platform)
                            else (str(st.get("platform")).strip() if st.get("platform") else None)
                        ),
                        status=status,
                    )
                )
            return stops

        # Fall back to curated catalog stops if /route wasn't returned
        if catalog_meta:
            for idx, st in enumerate(catalog_meta.stops):
                if cur_code and st.station_code == cur_code:
                    status = StationStatus.AT_STATION
                    passed_current = True
                elif cur_code and not passed_current:
                    status = StationStatus.DEPARTED
                else:
                    status = StationStatus.UPCOMING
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
                        expected_arrival=nxt_eta if (nxt_code and st.station_code == nxt_code and nxt_eta) else st.arrival,
                        expected_departure=cur_dep if (cur_code and st.station_code == cur_code and cur_dep) else st.departure,
                        halt_minutes=st.halt_minutes,
                        delay_minutes=delay_min if status != StationStatus.DEPARTED else 0,
                        platform=nxt_platform if (nxt_code and st.station_code == nxt_code and nxt_platform) else st.platform,
                        status=status,
                    )
                )
            return stops

        # Minimal 2-stop view when only current & next stations are reported
        if cur_code:
            stops.append(
                StationStop(
                    sequence=1,
                    station_code=cur_code,
                    station_name=cur_name or cur_code,
                    expected_departure=cur_dep,
                    delay_minutes=delay_min,
                    status=StationStatus.AT_STATION,
                )
            )
        if nxt_code and nxt_code != cur_code:
            stops.append(
                StationStop(
                    sequence=len(stops) + 1,
                    station_code=nxt_code,
                    station_name=nxt_name or nxt_code,
                    expected_arrival=nxt_eta,
                    delay_minutes=delay_min,
                    platform=nxt_platform,
                    status=StationStatus.UPCOMING,
                )
            )
        return stops
