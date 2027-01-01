"""Exercise the in-process FastAPI status route. No provider credentials or network calls."""

import asyncio
import json
import math
import os
import sys
from pathlib import Path
from time import perf_counter

import httpx


async def scenario(app, distinct: int, count: int = 100):
    rail = app.state.rail_service
    original = rail.primary_provider.get_live_status

    async def simulated(number, journey_date=None):
        await asyncio.sleep(.08)
        trip = await original("12952", journey_date=journey_date)
        return trip.model_copy(update={"train_number": number})

    rail.primary_provider.get_live_status = simulated
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://rail.test") as client:
        async def one(i):
            number = str(12000 + i % distinct)
            start = perf_counter()
            res = await client.get(f"/api/trains/{number}/status?date=2026-12-29")
            res.raise_for_status()
            if res.json()["train_number"] != number:
                raise RuntimeError("Wrong train returned")
            return (perf_counter() - start) * 1000

        times = sorted(await asyncio.gather(*(one(i) for i in range(count))))
    if rail.upstream_calls != distinct:
        raise RuntimeError("Unexpected number of provider calls")
    return dict(requests=count, distinct_trains=distinct, simulated_calls=rail.upstream_calls,
                coalesced=rail.coalesced_requests, p95_ms=round(times[math.ceil(.95 * count) - 1], 1))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    os.environ.update(RAIL_PROVIDER="demo", ENABLE_TELEMETRY="false", LLM_PROVIDER="none")
    from app.main import create_app

    for distinct in (1, 10, 100):
        print(json.dumps(asyncio.run(scenario(create_app(), distinct))))
