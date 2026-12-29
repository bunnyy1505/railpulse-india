"""Map coverage, position provenance and fallbacks across rail providers."""

import unittest

from app.data.station_coords import STATION_COORDS, get_station_coords, read_coords
from app.models import RoutePoint, StationStop, TrainLiveStatus, TrainRunState
from app.providers.railradar import RailRadarProvider
from app.providers.railway_engine import RailwayEngineProvider
from app.providers.rapidapi import RapidApiIRCTCProvider
from app.services.train_map import prepare_map, provider_position


def trip(**fields):
    status = TrainLiveStatus(
        train_number="99999", train_name="Test", journey_date="2026-12-28",
        source_code="X1", source_name="First", destination_code="X2", destination_name="Last",
        last_updated_ist="2026-12-28 18:00 IST", data_source="test",
        run_state=fields.pop("run_state", TrainRunState.IN_TRANSIT),
        stops=[
            StationStop(sequence=1, station_code="X1", station_name="First", latitude=19, longitude=75),
            StationStop(sequence=2, station_code="X2", station_name="Last", latitude=21, longitude=79, distance_km=400),
        ], **fields,
    )
    prepare_map(status)
    return status


class TestTrainMap(unittest.TestCase):
    def test_lookup_and_invalid_coordinates(self):
        self.assertGreater(len(STATION_COORDS), 8000)
        self.assertEqual(get_station_coords(" sbc "), (12.9782, 77.5696))
        self.assertEqual(get_station_coords("AAA000"), (None, None))
        for item in [None, {}, {"lat": 20}, {"lat": 0, "lon": 0},
                     {"lat": 77, "lng": 28}, {"lat": "NaN", "lng": 80}]:
            self.assertIsNone(read_coords(item))
        for lat, lng in STATION_COORDS.values():
            self.assertEqual(read_coords({"lat": lat, "lng": lng}), (lat, lng))

    def test_progress_estimate_and_station_fallback(self):
        pin = trip(distance_covered_km=100, current_station_code="X1").map_position
        self.assertEqual((pin.kind, pin.latitude, pin.longitude), ("estimate", 19.5, 76))
        self.assertEqual(trip(current_station_code="X1").map_position.kind, "station")
        self.assertIsNone(trip().map_position)
        self.assertIsNone(trip(distance_covered_km=401).map_position)
        partial = trip(distance_covered_km=100)
        partial.map_path = []
        partial.map_position = None
        partial.stops[0].latitude = None
        prepare_map(partial)
        self.assertIsNone(partial.map_position)
        self.assertEqual(len(partial.map_path), 1)

    def test_passing_station_spike_does_not_divert_estimate(self):
        before = RoutePoint(latitude=23.1, longitude=75.1, distance_km=100)
        after = RoutePoint(latitude=23.2, longitude=75.2, distance_km=120)
        spike = RoutePoint(latitude=28.6, longitude=77.2, distance_km=110)
        status = trip(map_path=[before, spike, after], distance_covered_km=110)
        self.assertEqual(status.map_path, [before, after])
        self.assertAlmostEqual(status.map_position.latitude, 23.15)
        self.assertAlmostEqual(status.map_position.longitude, 75.15)
        # Keep a bend within the stated route mileage, even on a winding line.
        bend = RoutePoint(latitude=23.19, longitude=75.11, distance_km=110)
        self.assertEqual(len(trip(map_path=[before, bend, after]).map_path), 3)
        after.distance_km = None
        self.assertEqual(trip(map_path=[before, spike, after]).map_path, [before, after])

    def test_terminal_states_override_coordinates(self):
        location = provider_position({"lat": 20, "longitude": 76})
        for state, kind in [("NOT_STARTED", "origin"), ("ARRIVED", "destination")]:
            self.assertEqual(trip(run_state=state, map_position=location).map_position.kind, kind)
        self.assertIsNone(trip(run_state="CANCELLED", map_position=location).map_position)

    def test_railradar_preserves_passing_points_and_prefers_location(self):
        data = {
            "status": "running", "currentLocation": {"lat": "23.45", "lng": 75.29},
            "route": [
                {"stationCode": "NAD", "isHalt": True, "distance": 0},
                {"stationCode": "KUH", "isHalt": False, "distance": 14},
                {"stationCode": "RTM", "isHalt": True, "distance": 41},
            ],
        }
        provider = RailRadarProvider(api_key="test")
        for live, kind in [(True, "provider"), (False, "estimate")]:
            status = provider.normalize_payload("99999", "2026-12-28", {**data, "isLive": live})
            prepare_map(status)
            self.assertEqual(len(status.stops), 2)
            self.assertEqual(len(status.map_path), 3)
            self.assertEqual(status.map_path[1].distance_km, 14)
            self.assertEqual(status.map_position.kind, kind)
            self.assertEqual(status.map_position.latitude, 23.45)

    def test_railway_engine_coordinates_and_station_only_status(self):
        status = RailwayEngineProvider(api_key="test").normalize_payload(
            "99999", "2026-12-28", {"state": "RUNNING", "currentStation": {"code": "X1"}},
            {"data": [{"code": "X1", "latitude": 22, "longitude": 78}, {"code": "SBC"}]},
        )
        prepare_map(status)
        self.assertEqual(status.map_position.kind, "station")
        self.assertEqual(status.map_position.latitude, 22)
        self.assertEqual(len(status.map_path), 2)

    def test_rapidapi_split_route_does_not_end_at_previous_station(self):
        status = RapidApiIRCTCProvider(api_key="test")._normalize_payload("99999", "2026-12-28", {
            "previous_stations": [{"station_code": "NDLS"}],
            "current_station": {"station_code": "X1", "distance": 190, "lat": 27, "lon": 77},
            "upcoming_stations": [{"station_code": "KOTA", "distance": 470}],
        })
        prepare_map(status)
        self.assertEqual(status.run_state, TrainRunState.IN_TRANSIT)
        self.assertEqual(status.next_station_code, "KOTA")
        self.assertEqual(len(status.map_path), 3)
        self.assertEqual(status.map_position.kind, "station")
        self.assertEqual(status.map_position.longitude, 77)
