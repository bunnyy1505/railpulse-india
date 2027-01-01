from fastapi.testclient import TestClient

from app.main import create_app


def test_metrics_are_aggregate_and_cache_aware(monkeypatch):
    monkeypatch.setenv("RAIL_PROVIDER", "demo")
    monkeypatch.setenv("ENABLE_TELEMETRY", "false")
    with TestClient(create_app()) as client:
        for _ in range(2):
            assert client.get("/api/trains/12952/status?date=2026-12-29").is_success
        res = client.get("/metrics")
        assert "text/plain" in res.headers["content-type"]
        assert "railpulse_status_provider_calls_total 1\n" in res.text
        assert "railpulse_status_cache_hits_total 1\n" in res.text
        assert "12952" not in res.text
