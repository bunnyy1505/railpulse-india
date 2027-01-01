from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from app.models import TrainRunState
from app.routers import follow


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("RAIL_PROVIDER", "demo")
    monkeypatch.setenv("ENABLE_TELEMETRY", "false")
    with TestClient(create_app()) as client:
        yield client


def test_coalesced_follow_and_close(api, monkeypatch):
    rail = api.app.state.rail_service
    trip = api.get("/api/trains/12952/status?date=2026-12-29").json()
    with api.websocket_connect("/api/trains/12952/follow?day=2026-12-29") as ws:
        assert ws.receive_json()["journey_date"] == trip["journey_date"]
        assert rail.upstream_calls == 1
    monkeypatch.setattr(follow, "INTERVAL_SECONDS", 0.02)
    trip = rail.cache.get_with_meta("12952:2026-12-29")[0]
    rail.get_live_status = AsyncMock(side_effect=[
        trip.model_copy(update={"run_state": state})
        for state in (TrainRunState.IN_TRANSIT, TrainRunState.ARRIVED)
    ])
    with api.websocket_connect("/api/trains/12952/follow?day=2026-12-29") as ws:
        assert ws.receive_json()["run_state"] == "IN_TRANSIT"
        assert ws.receive_json()["run_state"] == "ARRIVED"
        assert ws.receive()["type"] == "websocket.close"
    assert rail.get_live_status.await_count == 2


@pytest.mark.parametrize("query", ["bad/follow?day=2026-01-01", "12952/follow?day=invalid"])
def test_invalid_subscription_makes_no_provider_request(api, query):
    with pytest.raises(WebSocketDisconnect):
        with api.websocket_connect("/api/trains/" + query):
            pass
    assert api.app.state.rail_service.upstream_calls == 0
