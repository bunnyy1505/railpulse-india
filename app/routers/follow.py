"""A read-only subscription to a specific trip, using the ordinary status cache."""

import asyncio
import re
from datetime import date

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.models import TrainRunState
from app.providers.base import ProviderError

router = APIRouter()
INTERVAL_SECONDS = 120


@router.websocket("/api/trains/{number}/follow")
async def follow(socket: WebSocket, number: str, day: date):
    if not re.fullmatch("[0-9]{5}", number):
        await socket.close(code=1008)
        return
    rail = socket.app.state.rail_service
    await socket.accept()
    try:
        while True:
            # Never force an upstream refresh per viewer. The service coalesces misses.
            status = await rail.get_live_status(number, day.isoformat())
            await socket.send_json(status.model_dump(mode="json"))
            if status.run_state in (TrainRunState.ARRIVED, TrainRunState.CANCELLED):
                await socket.close()
                return
            try:
                event = await asyncio.wait_for(socket.receive(), timeout=INTERVAL_SECONDS)
            except asyncio.TimeoutError:
                continue
            # A disconnect ends the subscription. No client message can speed up polling.
            if event["type"] != "websocket.disconnect":
                await socket.close(code=1008)
            return
    except ProviderError:
        await socket.close(code=1013)
    except WebSocketDisconnect:
        return
