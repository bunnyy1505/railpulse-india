"""Map the selected service using provider data and known station locations."""

from app.data.station_coords import get_station_coords, read_coords
from app.models import MapPosition, RoutePoint, StationStatus, TrainLiveStatus, TrainRunState


def provider_position(location: object) -> MapPosition | None:
    pair = read_coords(location)
    if pair:
        return MapPosition(latitude=pair[0], longitude=pair[1], kind="provider")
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
    if not status.map_path:
        status.map_path = path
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
