import json

from app.models import MapPosition
from test_train_map import trip


def test_directed_track_interpolation_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("RAIL_TRACK_DIR", str(tmp_path))
    file = tmp_path / "99999.geojson"
    shape = {
        "type": "Feature",
        "properties": {"from": "X1", "to": "X2", "attribution": "Test survey",
                       "distance_km": [0, 200, 400]},
        "geometry": {"type": "LineString", "coordinates": [[75, 19], [77, 19.8], [79, 21]]},
    }
    file.write_text(json.dumps(shape))
    result = trip(distance_covered_km=100)
    assert result.track_source == "Test survey"
    assert len(result.map_path) == 3
    assert result.map_position.latitude == 19.4
    assert result.map_position.kind == "estimate"
    fix = MapPosition(latitude=19.4, longitude=76.1, kind="provider")
    assert trip(distance_covered_km=100, map_position=fix).map_position == fix
    for update in [{"to": "WRONG"}, {"distance_km": [0, 0, 400]}, {"distance_km": [0, 200, 500]}]:
        file.write_text(json.dumps(dict(shape, properties=shape["properties"] | update)))
        assert trip().track_source is None
    file.write_text("bad json")
    assert len(trip().map_path) == 2
