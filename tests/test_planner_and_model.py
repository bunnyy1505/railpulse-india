import json
import sqlite3
import sys

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import create_app
from app.services.delay_features import FEATURE_NAMES
from app.services.delay_predictor import DelayPredictor
from app.services.telemetry import TelemetryStore
from scripts import train_delay_model as training


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("RAIL_PROVIDER", "demo")
    monkeypatch.setenv("ENABLE_TELEMETRY", "false")
    with TestClient(create_app()) as api:
        yield api


@pytest.mark.parametrize("text,lang", [
    ("Trains from Delhi to Mumbai on 2027-01-06", "en"),
    ("NDLS से MMCT तक 2027-01-06", "hi"),
])
def test_direct_route(client, text, lang):
    body = client.post("/api/ask", json={"question": text, "language": lang, "train_number": "12295"}).json()
    assert body["intent"] == "journey_plan"
    assert body["service_date"] == "2027-01-06"
    assert body["journey_options"][0]["train_number"] == "12952"
    assert "+1d" in body["answer"]
    assert ("डेमो" if lang == "hi" else "demo") in body["answer"]


@pytest.mark.parametrize("text", ["NDLS to NDLS", "Unknownville to Mumbai", "NDLS to MMCT on 2026-02-30"])
def test_invalid_route(client, text):
    body = client.post("/api/ask", json={"question": text}).json()
    assert body["answer_source"] == "planner"
    assert not body["journey_options"]


def test_model_precedence(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.setenv("DELAY_MODEL_PATH", "models/delay_model.json")
    for folder in ("bootstrap", "models"):
        path = tmp_path / folder / "delay_model.json"
        path.parent.mkdir()
        path.touch()
        assert config.Settings().delay_model_path == path
    monkeypatch.setenv("DELAY_MODEL_PATH", "another.json")
    assert config.Settings().delay_model_path.name == "another.json"


def test_deployed_scoring_matches_report(tmp_path, monkeypatch):
    path = tmp_path / "model.json"
    monkeypatch.setattr(sys, "argv", ["train", "--bootstrap", "--output", str(path)])
    training.main()
    model = DelayPredictor(path)
    artifact = json.loads(path.read_text())
    X, y = training.generate_bootstrap_dataset()
    first = artifact["train_samples"]
    assert model.version == "trained-ridge-v2-synthetic"
    errors = [abs(model._score_features(dict(zip(FEATURE_NAMES, row)), 2.2) - target)
              for row, target in zip(X[first:], y[first:])]
    assert round(sum(errors) / len(errors), 3) == artifact["metrics"]["mae"]


def test_real_pairs_only(tmp_path):
    db = tmp_path / "snapshots.db"
    TelemetryStore(db, True)
    with sqlite3.connect(db) as conn:
        for number, source, arrived in [("11111", "railradar:live", True), ("22222", "demo", True),
                                         ("33333", "demo_fallback", True), ("44444", "railradar:live", False)]:
            for state in (["IN_TRANSIT", "ARRIVED"] if arrived else ["IN_TRANSIT"]):
                conn.execute("""INSERT INTO status_snapshots VALUES
                    (NULL,'time',?,'Express','2026-01-01',?,NULL,10,15,99,99,100,?,12,1)""",
                             (number, state, source))
    X, y, dates = training.load_dataset_from_db(db)
    assert len(X) == 1 and y == [10] and dates == ["2026-01-01"]
    assert training.date_split(["2026-01-01"] * 3 + ["2026-01-02"] * 3) == 3
    with pytest.raises(SystemExit):
        training.date_split(dates)
