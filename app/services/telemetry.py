"""Journey observations shared by status requests, the collector and offline training."""

from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from app.config import IST
from app.models import TrainLiveStatus

log = logging.getLogger(__name__)
STORE_ERRORS = (sqlite3.Error, psycopg.Error, OSError, ValueError)
# Older databases have only the provider label. Keep this filter identical
# for reporting and fitting, including fallback and estimated feeds.
OBSERVED = """lower(data_source) NOT LIKE 'demo%'
              AND lower(data_source) NOT LIKE '%estimat%'
              AND lower(data_source) NOT LIKE '%simulat%'
              AND trim(data_source) <> ''"""

# A later arrival labels earlier observations only. Repeated arrival reports
# must not multiply training rows.
PAIRS = f"""
    WITH observed AS (
        SELECT * FROM status_snapshots WHERE {OBSERVED}
    ), arrivals AS (
        SELECT train_number, journey_date, MIN(id) AS first_id, MAX(id) AS last_id
        FROM observed WHERE run_state = 'ARRIVED' GROUP BY train_number, journey_date
    )
    SELECT s.*, a.delay_minutes AS final_delay
    FROM observed s JOIN arrivals t USING (train_number, journey_date)
    JOIN observed a ON a.id = t.last_id
    WHERE s.run_state = 'IN_TRANSIT' AND s.id < t.first_id
"""


class TelemetryStore:
    def __init__(self, db_path: Path, enabled: bool = True, database_url: str = "") -> None:
        self.db_path = db_path
        self.enabled = enabled
        self._url = database_url
        self.backend = "postgresql" if database_url else "sqlite"
        self._lock = threading.Lock()
        self._ready = False
        if enabled:
            try:
                with self.connection():
                    pass
            except STORE_ERRORS:
                log.warning("Telemetry storage unavailable at startup. Will retry on use.")

    @contextmanager
    def connection(self):
        """Lazily retry schema creation after outages. Never switch stores on failure."""
        if not self.enabled:
            raise ValueError("Telemetry disabled")
        if self._url:
            conn = psycopg.connect(self._url, row_factory=dict_row, connect_timeout=3)
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.db_path), timeout=5)
            conn.row_factory = sqlite3.Row
        with closing(conn):
            if self._url:
                conn.execute("SET LOCAL statement_timeout = 15000")
            if not self._ready:
                with self._lock:
                    if not self._ready:
                        self._init_db(conn)
                        self._ready = True
            yield conn

    def _init_db(self, conn) -> None:
        if self._url:
            # Multiple API workers and collection jobs can start together.
            conn.execute("SELECT pg_advisory_xact_lock(72153210)")
            key = "BIGSERIAL PRIMARY KEY"
        else:
            conn.execute("PRAGMA journal_mode=WAL")
            key = "INTEGER PRIMARY KEY AUTOINCREMENT"
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS status_snapshots (
                id {key},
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
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_train ON status_snapshots (train_number, journey_date)")
        conn.commit()

    def record(self, status: TrainLiveStatus) -> bool:
        if not self.enabled or status.cached:
            return False
        now = datetime.now(IST)
        source = status.data_source
        if status.is_demo and not source.lower().startswith("demo"):
            source = "demo:" + source
        values = (
            now.isoformat(), status.train_number, status.train_type, status.journey_date,
            status.run_state.value, status.current_station_code, status.current_delay_minutes,
            status.prediction.predicted_final_delay_minutes if status.prediction else None,
            status.progress_pct, status.distance_covered_km, status.total_distance_km,
            source, now.hour, now.month,
        )
        markers = ", ".join(["%s" if self._url else "?"] * len(values))
        try:
            with self.connection() as conn:
                conn.execute(f"""
                    INSERT INTO status_snapshots (
                        captured_at_ist, train_number, train_type, journey_date, run_state,
                        current_station_code, delay_minutes, predicted_final_delay,
                        progress_pct, distance_covered_km, total_distance_km,
                        data_source, hour_of_day, month
                    ) VALUES ({markers})
                """, values)
                conn.commit()
            return True
        except STORE_ERRORS:
            log.warning("Could not save journey observation")
            return False

    def training_rows(self) -> list:
        with self.connection() as conn:
            return conn.execute(PAIRS + " ORDER BY s.journey_date, s.id").fetchall()

    def get_stats(self) -> dict[str, Any]:
        stats = {"enabled": self.enabled, "backend": self.backend, "snapshots": 0,
                 "unique_trains": 0, "observed_snapshots": 0}
        if not self.enabled:
            return stats
        try:
            with self.connection() as conn:
                row = conn.execute(f"""
                    SELECT COUNT(*) AS total, COUNT(DISTINCT train_number) AS trains,
                           COUNT(CASE WHEN {OBSERVED} THEN 1 END) AS observed
                    FROM status_snapshots
                """).fetchone()
                stats.update(snapshots=row["total"], unique_trains=row["trains"],
                             observed_snapshots=row["observed"])
                if not self._url:
                    stats["db_path"] = self.db_path.name
        except STORE_ERRORS:
            stats["error"] = "unavailable"
        return stats
