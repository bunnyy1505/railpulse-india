"""Capture one observation per train and service day. Run on an external schedule."""

import argparse
import asyncio
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.models import TrainRunState
from app.providers.base import ProviderError
from app.services.rail_service import RailService
from app.services.telemetry import TelemetryStore


async def collect(rail: RailService, store: TelemetryStore, trains: list[str], day: str) -> int:
    failures = 0
    for train in dict.fromkeys(trains):
        try:
            status = await rail.get_live_status(train, day)
        except ProviderError as exc:
            print(train, "provider error", exc.status_code)
            failures += 1
            if exc.status_code == 429:
                return 1
            continue
        if (status.is_demo or status.cached or status.journey_date != day or status.train_number != train
                or any(word in status.data_source.lower() for word in ("demo", "estimat", "simulat"))):
            print(train, "skipped unverified observation")
            failures += 1
        elif status.run_state not in (TrainRunState.IN_TRANSIT, TrainRunState.ARRIVED):
            print(train, status.run_state.value, "no training observation")
        elif await asyncio.to_thread(store.record, status):
            print(train, day, status.run_state.value, "saved")
        else:
            print(train, "storage error")
            failures += 1
    return int(failures > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, required=True, help="Origin service date (IST)")
    parser.add_argument("trains", nargs="+", help="Train numbers from the provider")
    args = parser.parse_args()
    settings = Settings()
    if not settings.enable_telemetry or settings.active_provider_name == "demo":
        parser.error("Enable telemetry and configure a live rail provider first.")
    if not all(t.isascii() and t.isdigit() and len(t) == 5 for t in args.trains):
        parser.error("Use five-digit train numbers.")
    store = TelemetryStore(settings.telemetry_db_path, database_url=settings.telemetry_database_url)
    if store.get_stats().get("error"):
        parser.error("Telemetry unavailable. No provider calls made.")
    # Only this collector writes, after checking identity, date and source.
    rail = RailService(replace(settings, enable_telemetry=False, allow_demo_fallback=False))
    return asyncio.run(collect(rail, store, args.trains, args.date.isoformat()))


if __name__ == "__main__":
    sys.exit(main())
