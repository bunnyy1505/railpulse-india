"""Map the selected service using provider data and known station locations."""

import json
import os
import re
from bisect import bisect_left
from math import cos, hypot, isfinite, radians
from pathlib import Path

from app.data.station_coords import get_station_coords, read_coords
from app.models import MapPosition, RoutePoint, StationStatus, TrainLiveStatus, TrainRunState


def provider_position(location: object) -> MapPosition | None:
    pair = read_coords(location)
    if pair:
        return MapPosition(latitude=pair[0], longitude=pair[1], kind="provider")
    return None


def _separation(a: RoutePoint, b: RoutePoint) -> float:
    """Approximate distance in km for a local plausibility check."""
    scale = cos(radians((a.latitude + b.latitude) / 2))
    return 111 * hypot(a.latitude - b.latitude, (a.longitude - b.longitude) * scale)


def _clean_path(points: list[RoutePoint], stops: list[RoutePoint]) -> list[RoutePoint]:
    """Ignore isolated passing-station code mismatches, preserving scheduled stops."""
    if len(points) < 3:
        return points
    halts = {(s.latitude, s.longitude) for s in stops}
    kept = [points[0]]
    for i, point in enumerate(points[1:-1], start=1):
        if (point.latitude, point.longitude) not in halts:
            before, after = kept[-1], points[i + 1]
            a, b = before.distance_km, after.distance_km
            # Allow for rounding and station offsets. With no mileage, only
            # reject large excursions that return close to the previous point.
            if a is not None and b is not None and b > a:
                limit = 1.25 * (b - a) + 10
            else:
                limit = 4 * _separation(before, after) + 50
            if min(_separation(before, point), _separation(point, after)) > limit:
                continue
        kept.append(point)
    kept.append(points[-1])
    return kept


def _track_shape(status: TrainLiveStatus) -> tuple[list[RoutePoint], str] | None:
    """Read a service-specific directed GeoJSON line with surveyed route mileages."""
    directory = os.getenv("RAIL_TRACK_DIR")
    if not directory or not re.fullmatch("[0-9]{5}", status.train_number):
        return None
    path = Path(directory) / (status.train_number + ".geojson")
    try:
        if path.stat().st_size > 2_000_000:
            return None
        feature = json.loads(path.read_text(encoding="utf-8"))
        props, geom = feature["properties"], feature["geometry"]
        if (feature["type"] != "Feature" or geom["type"] != "LineString" or
                props["from"] != status.source_code or props["to"] != status.destination_code):
            return None
        source = props["attribution"]
        if not isinstance(source, str) or not 0 < len(source.strip()) <= 200:
            return None
        coords, km = geom["coordinates"], props["distance_km"]
        if not 2 <= len(coords) <= 20000 or len(coords) != len(km):
            return None
        points = []
        for (lon, lat), distance in zip(coords, km):
            if not read_coords({"lat": lat, "lng": lon}) or not isfinite(distance) or distance < 0:
                return None
            point = RoutePoint(latitude=lat, longitude=lon, distance_km=distance)
            if points:
                step = distance - points[-1].distance_km
                if step <= 0 or _separation(point, points[-1]) > step * 1.25 + 1:
                    return None
            points.append(point)
        total = status.total_distance_km or (status.stops[-1].distance_km if status.stops else 0)
        if km[0] != 0 or not total or abs(km[-1] - total) > max(2, total * .01):
            return None
        # A reroute or stale survey must not silently replace the provider route.
        for stop in status.stops:
            if stop.latitude is None or stop.longitude is None:
                continue
            i = min(max(1, bisect_left(km, stop.distance_km)), len(points) - 1)
            a, b = points[i - 1], points[i]
            t = (stop.distance_km - km[i - 1]) / (km[i] - km[i - 1])
            projected = RoutePoint(latitude=a.latitude + t * (b.latitude - a.latitude),
                                   longitude=a.longitude + t * (b.longitude - a.longitude))
            if _separation(projected, stop) > 3:
                return None
        return points, source.strip()
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
        return None


def prepare_map(status: TrainLiveStatus) -> None:
    """Enrich each fresh status once, before caching it for dashboard and AI queries."""
    path = []
    for stop in status.stops:
        pair = read_coords({"lat": stop.latitude, "lng": stop.longitude})
        stop.latitude, stop.longitude = pair or get_station_coords(stop.station_code)
        if stop.latitude is not None and stop.longitude is not None:
            path.append(RoutePoint(latitude=stop.latitude, longitude=stop.longitude,
                                   distance_km=stop.distance_km))
    # Some providers include intermediate passing points outside the stop list.
    track = _track_shape(status)
    if track:
        status.map_path, status.track_source = track
    else:
        status.track_source = None
        status.map_path = _clean_path(status.map_path, path) if status.map_path else path
    status.map_position = _resolve_position(status)


def _resolve_position(status: TrainLiveStatus) -> MapPosition | None:
    if status.run_state == TrainRunState.CANCELLED:
        return None

    def station(code, kind="station"):
        stop = next((s for s in status.stops if s.station_code == code), None)
        lat, lng = (stop.latitude, stop.longitude) if stop else get_station_coords(code)
        if lat is None or lng is None:
            return None
        return MapPosition(latitude=lat, longitude=lng, kind=kind,
                           distance_km=stop.distance_km if stop else None)

    if status.run_state == TrainRunState.NOT_STARTED:
        return station(status.source_code, "origin")
    if status.run_state == TrainRunState.ARRIVED:
        return station(status.destination_code, "destination")
    if status.map_position:
        return status.map_position

    current = status.current_station_code
    if not current:
        current = next((s.station_code for s in status.stops if s.status == StationStatus.AT_STATION), None)
    if not current:
        current = next((s.station_code for s in reversed(status.stops) if s.status == StationStatus.DEPARTED), None)
    last = station(current)
    if status.run_state != TrainRunState.IN_TRANSIT:
        return last

    # Only interpolate within a segment with two usable distance readings.
    # A zero default or missing endpoint must never snap a train to the origin.
    distance = status.distance_covered_km
    if last and last.distance_km is None:
        return last
    if distance > 0 and (not last or distance > last.distance_km):
        for start, end in zip(status.map_path, status.map_path[1:]):
            a, b = start.distance_km, end.distance_km
            if a is None or b is None or not a <= distance <= b or b <= a:
                continue
            fraction = (distance - a) / (b - a)
            return MapPosition(
                latitude=start.latitude + fraction * (end.latitude - start.latitude),
                longitude=start.longitude + fraction * (end.longitude - start.longitude),
                distance_km=distance, kind="estimate",
            )
    return last
