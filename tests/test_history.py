"""The same observation contract runs against SQLite and a disposable PostgreSQL schema."""

import asyncio
import os
from unittest.mock import AsyncMock
from uuid import uuid4

import psycopg
import pytest

from app.models import TrainLiveStatus
from app.services.telemetry import TelemetryStore
from scripts.collect_history import collect
from scripts.train_delay_model import load_dataset_from_db


@pytest.fixture(params=["sqlite", "postgresql"])
def database(request, tmp_path):
    path = tmp_path / "journeys.db"
    if request.param == "sqlite":
        yield path, ""
        return
    dsn = os.getenv("RAIL_TEST_POSTGRES_URL")
    if not dsn:
        pytest.skip("Set RAIL_TEST_POSTGRES_URL to use a disposable PostgreSQL schema")
    schema = "railtest_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
        try:
            yield path, psycopg.conninfo.make_conninfo(dsn, options=f"-c search_path={schema}")
        finally:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")


def reading(state="IN_TRANSIT", delay=12, **changes):
    payload = dict(train_number="12952", train_name="Test", journey_date="2026-12-29",
                   source_code="NDLS", source_name="Delhi", destination_code="MMCT",
                   destination_name="Mumbai", last_updated_ist="12:00", run_state=state,
                   current_delay_minutes=delay, data_source="railradar:live")
    return TrainLiveStatus(**(payload | changes))


def test_pairing_and_reopen(database):
    path, url = database
    store = TelemetryStore(path, database_url=url)
    assert not store.record(reading(cached=True))
    for status in [reading(is_demo=True), reading(data_source="demo_fallback"),
                   reading(data_source="railradar:estimated"), reading(),
                   reading(journey_date="2026-12-30"), reading("ARRIVED", 14),
                   reading("ARRIVED", 16), reading(delay=100)]:
        assert store.record(status)
    reopened = TelemetryStore(path, database_url=url)
    stats = reopened.get_stats()
    assert stats["snapshots"] == 8 and stats["observed_snapshots"] == 5
    X, y, days = load_dataset_from_db(path, url)
    assert [row[0] for row in X] == [12]
    assert y == [16] and days == ["2026-12-29"]
    if url:
        assert not path.exists() and url not in str(stats)


def test_collector_skips_unverified_and_duplicate_requests(database):
    path, url = database
    store = TelemetryStore(path, database_url=url)
    service = AsyncMock()
    service.get_live_status.side_effect = [reading(), reading(train_number="12002", is_demo=True),
                                            reading(train_number="12951", journey_date="2026-12-28")]
    result = asyncio.run(collect(service, store, ["12952", "12952", "12002", "12951"], "2026-12-29"))
    assert result == 1
    assert service.get_live_status.await_count == 3
    assert store.get_stats()["snapshots"] == 1


def test_failed_postgres_does_not_fall_back_or_leak_credentials(tmp_path, caplog):
    path = tmp_path / "test.db"
    store = TelemetryStore(path, database_url="invalid-dsn=secretvalue")
    assert not store.record(reading())
    assert store.get_stats()["error"] == "unavailable"
    assert not path.exists()
    assert "secretvalue" not in caplog.text + str(store.get_stats())


def test_history_queries_with_bound_parameters(database, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app

    path, url = database
    monkeypatch.setenv("TELEMETRY_DATABASE_URL", url)
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(path))
    monkeypatch.setenv("ENABLE_TELEMETRY", "true")
    monkeypatch.setenv("RAIL_PROVIDER", "demo")
    with TestClient(create_app()) as client:
        store = client.app.state.rail_service.telemetry
        assert store.record(reading())
        assert store.record(reading("ARRIVED", 20))
        summary = client.get("/api/trains/12952/history")
        assert summary.status_code == 200
        assert summary.json()["mean_delay"] == 20
        timeline = client.get("/api/trains/12952/history?day=2026-12-29")
        assert len(timeline.json()["observations"]) == 2
