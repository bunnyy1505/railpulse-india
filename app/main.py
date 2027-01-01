"""FastAPI entrypoint for RailPulse India — public live Indian train tracker & AI forecast API."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import IST, get_settings
from app.data.stations import search_stations
from app.models import (
    AskRequest,
    AskResponse,
    BetweenStationsResponse,
    DelayPrediction,
    HealthResponse,
    SearchResponse,
    StationOption,
    StationSearchResponse,
    TrainLiveStatus,
)
from app.providers.base import ProviderError, TrainNotFoundError
from app.routers.journey import router as journey_router
from app.routers.follow import router as follow_router
from app.routers.tickets import router as tickets_router
from app.services.nl_query import NaturalLanguageQueryService
from app.services.rail_service import RailService


STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> FastAPI:
    settings = get_settings()
    rail_service = RailService(settings)
    nl_service = NaturalLanguageQueryService(rail_service, settings)

    app = FastAPI(
        title=settings.app_name,
        description=(
            "Public web app and REST API for checking live running status of Indian Railways trains, "
            "complete with an ML-ready delay forecasting engine and natural-language query assistant."
        ),
        version=__version__,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    app.state.settings = settings
    app.state.rail_service = rail_service
    app.state.nl_service = nl_service
    app.include_router(tickets_router)
    app.include_router(follow_router)
    app.include_router(journey_router)

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health", response_model=HealthResponse, tags=["System"])
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            version=__version__,
            provider=rail_service.primary_provider.name,
            is_demo_default=rail_service.primary_provider.name == "demo",
            llm_provider=settings.active_llm_name,
            delay_model_version=rail_service.predictor.version,
            cache_entries=rail_service.cache.size(),
            cache_stats=rail_service.get_cache_stats(),
            telemetry=rail_service.telemetry.get_stats(),
            server_time_ist=datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
        )

    @app.get("/metrics", tags=["System"], response_class=Response)
    def metrics() -> Response:
        """Process-local counters. No train IDs, request text or provider credentials."""
        stats = rail_service.get_cache_stats()
        lines = []
        for name, kind, value in [
            ("status_provider_calls_total", "counter", stats["upstream_calls"]),
            ("status_coalesced_total", "counter", stats["coalesced"]),
            ("status_cache_hits_total", "counter", stats["hits"]),
            ("status_stale_hits_total", "counter", stats["stale_hits"]),
            ("status_cache_entries", "gauge", stats["entries"]),
        ]:
            lines.extend([f"# TYPE railpulse_{name} {kind}", f"railpulse_{name} {value}"])
        return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    @app.get("/api/trains/search", response_model=SearchResponse, tags=["Trains"])
    async def search_trains(
        q: str = Query(default="", max_length=80, description="Train number, name, type, or station"),
        limit: int = Query(default=8, ge=1, le=20),
    ) -> SearchResponse:
        results = await rail_service.search_trains(q, limit=limit)
        return SearchResponse(query=q, count=len(results), results=results)

    @app.get("/api/stations/search", response_model=StationSearchResponse, tags=["Stations"])
    async def search_station_options(
        q: str = Query(default="", max_length=60, description="Station code, name, or city"),
        limit: int = Query(default=8, ge=1, le=20),
    ) -> StationSearchResponse:
        options = await rail_service.search_stations(q, limit=limit)
        return StationSearchResponse(query=q, count=len(options), results=options)

    @app.get("/api/trains/between", response_model=BetweenStationsResponse, tags=["Trains"])
    async def trains_between_stations(
        from_station: str = Query(..., alias="from", min_length=2, max_length=50, description="Boarding station code or city"),
        to_station: str = Query(..., alias="to", min_length=2, max_length=50, description="Destination station code or city"),
        date: str | None = Query(default=None, description="Journey date (YYYY-MM-DD) to filter trains running that day"),
    ) -> BetweenStationsResponse:
        try:
            return await rail_service.find_trains_between(from_station, to_station, journey_date=date)
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    @app.get("/api/trains/{train_number}/status", response_model=TrainLiveStatus, tags=["Trains"])
    async def train_live_status(
        train_number: str,
        date: str | None = Query(default=None, description="Journey start date (YYYY-MM-DD)"),
        refresh: bool = Query(default=False, description="Bypass in-memory cache"),
    ) -> TrainLiveStatus:
        cleaned = train_number.strip()
        if not cleaned.isdigit() or len(cleaned) != 5:
            raise HTTPException(
                status_code=400,
                detail="Please enter a valid 5-digit Indian Railways train number (e.g. 12952).",
            )
        try:
            return await rail_service.get_live_status(cleaned, journey_date=date, bypass_cache=refresh)
        except TrainNotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    @app.get("/api/trains/{train_number}/predict", response_model=DelayPrediction, tags=["AI Forecasting"])
    async def train_delay_prediction(
        train_number: str,
        date: str | None = Query(default=None, description="Journey start date (YYYY-MM-DD)"),
    ) -> DelayPrediction:
        status = await train_live_status(train_number=train_number, date=date, refresh=False)
        if not status.prediction:
            raise HTTPException(status_code=500, detail="Delay prediction unavailable for this train.")
        return status.prediction

    @app.post("/api/ask", response_model=AskResponse, tags=["AI Assistant"])
    async def ask_train_assistant(payload: AskRequest) -> AskResponse:
        return await nl_service.answer(
            payload.question,
            journey_date=payload.journey_date,
            train_number=payload.train_number,
            history=payload.history,
            language=payload.language,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": f"Unexpected server error: {type(exc).__name__}"},
        )

    return app


app = create_app()
