from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import TrainLiveStatus, TrainRunState
from app.services.connections import assess


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setenv("RAIL_PROVIDER", "demo")
    monkeypatch.setenv("ENABLE_TELEMETRY", "true")
    monkeypatch.setenv("TELEMETRY_DATABASE_URL", "")
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "history.db"))
    with TestClient(create_app()) as client:
        yield client


def test_overnight_transfer_and_chat(api):
    args = dict(day="2030-01-02", station="RTM", departure="2030-01-03T00:40", walk=20)
    response = api.get("/api/trains/12952/connection", params=args)
    data = response.json()
    assert data["simulated"] and data["risk"] == "unlikely"
    assert data["arrival"].startswith("2030-01-03") and data["margin_minutes"] < 0
    assert api.get("/api/trains/12952/connection", params=args | {"walk": -1}).status_code == 422
    assert api.get("/api/trains/12952/connection", params=args | {"station": "ABCD"}).status_code == 422
    result = api.post("/api/ask", json={"question": "Connection 12952 on 2030-01-02 at RTM leaving 2030-01-03 00:40"}).json()
    assert result["intent"] == "connection" and "Simulated" in result["answer"]


def test_pick_onward_train_by_its_origin_day(api):
    rail = api.app.state.rail_service
    train = SimpleNamespace(train_number="90001", train_name="Overnight", from_code="RTM",
                            to_code="BRC", departure_time="05:00", from_day=2, runs_on=["Wed"])
    rail.find_trains_between = AsyncMock(return_value=SimpleNamespace(trains=[train], is_demo=True))
    data = api.get("/api/trains/12952/connection", params=dict(
        day="2030-01-02", station="RTM", departure="2030-01-03T00:40", onward="BRC")).json()
    assert data["alternatives"][0]["service_date"] == "2030-01-02"


def test_history_excludes_simulation_and_counts_completed_dates_once(api):
    path = "/api/trains/12952"
    trip = TrainLiveStatus(**api.get(path + "/status?date=2030-01-02").json())
    assert api.get(path + "/history").json()["trips"] == []
    store = api.app.state.rail_service.telemetry
    trip.is_demo, trip.data_source = False, "test:live"
    trip.run_state = TrainRunState.IN_TRANSIT
    assert store.record(trip)
    trip.run_state = TrainRunState.ARRIVED
    for delay in [3, 12]:
        trip.current_delay_minutes = delay
        assert store.record(trip)
    history = api.get(path + "/history").json()
    assert history["mean_delay"] == 12 and history["on_time_pct"] == 0
    assert len(history["trips"]) == 1
    records = api.get(path + "/history?day=2030-01-02").json()["observations"]
    assert len(records) == 3 and records[-1]["delay_minutes"] == 12
    trip.run_state = TrainRunState.CANCELLED
    with pytest.raises(ValueError):
        assess(trip, "RTM", datetime(2030, 1, 3), 20)
