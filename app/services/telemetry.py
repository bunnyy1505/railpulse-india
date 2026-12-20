"""SQLite telemetry logger that captures live snapshots for future ML delay-model training."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import IST
from app.models import TrainLiveStatus


class TelemetryStore:
    def __init__(self, db_path: Path, enabled: bool = True) -> None:
        self.db_path = db_path
        self.enabled = enabled
        self._lock = threading.Lock()
        if self.enabled:
            self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, closing(self._connect()) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS status_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    captured_at_ist TEXT NOT NULL,
                    train_number TEXT NOT NULL,
                    train_type TEXT NOT NULL,
                    journey_date TEXT NOT NULL,
                    run_state TEXT NOT NULL,
                    current_station_code TEXT,
                    delay_minutes INTEGER NOT NULL,
                    predicted_final_delay INTEGER,
                    progress_pct REAL NOT NULL,
                    distance_covered_km REAL NOT NULL,
                    total_distance_km REAL NOT NULL,
                    data_source TEXT NOT NULL,
                    hour_of_day INTEGER NOT NULL,
                    month INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_snapshots_train ON status_snapshots (train_number, journey_date)"
            )
            conn.commit()

    def record(self, status: TrainLiveStatus) -> None:
        if not self.enabled:
            return
        now = datetime.now(IST)
        pred_final = status.prediction.predicted_final_delay_minutes if status.prediction else None
        try:
            with self._lock, closing(self._connect()) as conn:
                conn.execute(
                    """
                    INSERT INTO status_snapshots (
                        captured_at_ist, train_number, train_type, journey_date, run_state,
                        current_station_code, delay_minutes, predicted_final_delay,
                        progress_pct, distance_covered_km, total_distance_km,
                        data_source, hour_of_day, month
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        now.isoformat(),
                        status.train_number,
                        status.train_type,
                        status.journey_date,
                        status.run_state.value,
                        status.current_station_code,
                        status.current_delay_minutes,
                        pred_final,
                        status.progress_pct,
                        status.distance_covered_km,
                        status.total_distance_km,
                        status.data_source,
                        now.hour,
                        now.month,
                    ),
                )
                conn.commit()
        except sqlite3.Error:
            # Telemetry should never break user requests
            return

    def get_stats(self) -> dict[str, Any]:
        if not self.enabled or not self.db_path.is_file():
            return {"enabled": self.enabled, "snapshots": 0, "unique_trains": 0}
        try:
            with self._lock, closing(self._connect()) as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS total, COUNT(DISTINCT train_number) AS trains FROM status_snapshots"
                ).fetchone()
                return {
                    "enabled": self.enabled,
                    "snapshots": int(row["total"]) if row else 0,
                    "unique_trains": int(row["trains"]) if row else 0,
                    "db_path": self.db_path.name,
                }
        except sqlite3.Error:
            return {"enabled": self.enabled, "snapshots": 0, "unique_trains": 0, "error": "unavailable"}
