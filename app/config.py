"""Application configuration loaded from environment variables (with optional .env support)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv_fallback(env_path: Path) -> None:
    """Minimal .env loader so local development works with or without python-dotenv."""
    if not env_path.is_file():
        return
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(env_path, override=False)
        return
    except ImportError:
        pass

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv_fallback(BASE_DIR / ".env")


def _delay_model_path() -> Path:
    override = os.getenv("DELAY_MODEL_PATH")
    if override and Path(override) != Path("models/delay_model.json"):
        return Path(override)
    local = BASE_DIR / "models" / "delay_model.json"
    bundled = BASE_DIR / "bootstrap" / "delay_model.json"
    return local if local.is_file() or not bundled.is_file() else bundled


def get_ist_timezone() -> tzinfo:
    """Return Asia/Kolkata tzinfo with fixed-offset fallback (useful on Windows without tzdata)."""
    try:
        return ZoneInfo("Asia/Kolkata")
    except (ZoneInfoNotFoundError, KeyError):
        return timezone(timedelta(hours=5, minutes=30), name="IST")


IST = get_ist_timezone()


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def _parse_csv(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return list(default)
    items = [part.strip() for part in value.split(",") if part.strip()]
    return items or list(default)


@dataclass(frozen=True)
class Settings:
    app_name: str = field(default_factory=lambda: os.getenv("APP_NAME", "RailPulse India"))
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    host: str = field(default_factory=lambda: os.getenv("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: _parse_int(os.getenv("PORT"), 8000))

    # Data provider: "auto" (railradar -> railway_engine -> rapidapi -> demo)
    rail_provider: str = field(default_factory=lambda: os.getenv("RAIL_PROVIDER", "auto").lower())
    railradar_api_key: str = field(default_factory=lambda: os.getenv("RAILRADAR_API_KEY", "").strip())
    railradar_base_url: str = field(
        default_factory=lambda: os.getenv("RAILRADAR_BASE_URL", "https://api.railradar.in").rstrip("/")
    )
    railradar_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("RAILRADAR_TIMEOUT_SECONDS", "12.0"))
    )
    railway_engine_api_key: str = field(default_factory=lambda: os.getenv("RAILWAY_ENGINE_API_KEY", "").strip())
    railway_engine_base_url: str = field(
        default_factory=lambda: os.getenv(
            "RAILWAY_ENGINE_BASE_URL", "https://railway-engine.apkscope.workers.dev"
        ).rstrip("/")
    )
    railway_engine_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("RAILWAY_ENGINE_TIMEOUT_SECONDS", "12.0"))
    )
    rapidapi_key: str = field(default_factory=lambda: os.getenv("RAPIDAPI_KEY", "").strip())
    rapidapi_host: str = field(
        default_factory=lambda: os.getenv("RAPIDAPI_HOST", "indian-railway-irctc.p.rapidapi.com").strip()
    )
    rapidapi_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("RAPIDAPI_TIMEOUT_SECONDS", "12.0"))
    )
    allow_demo_fallback: bool = field(
        default_factory=lambda: _parse_bool(os.getenv("ALLOW_DEMO_FALLBACK"), True)
    )

    # Adaptive caching (fresh 2-min live tracking while protecting free-tier API quotas)
    cache_ttl_seconds: int = field(default_factory=lambda: _parse_int(os.getenv("CACHE_TTL_SECONDS"), 120))
    cache_not_started_ttl_seconds: int = field(
        default_factory=lambda: _parse_int(os.getenv("CACHE_NOT_STARTED_TTL_SECONDS"), 600)
    )
    cache_arrived_ttl_seconds: int = field(
        default_factory=lambda: _parse_int(os.getenv("CACHE_ARRIVED_TTL_SECONDS"), 3600)
    )
    route_cache_ttl_seconds: int = field(
        default_factory=lambda: _parse_int(os.getenv("ROUTE_CACHE_TTL_SECONDS"), 86400)
    )
    stale_if_error_ttl_seconds: int = field(
        default_factory=lambda: _parse_int(os.getenv("STALE_IF_ERROR_TTL_SECONDS"), 600)
    )
    min_refresh_cooldown_seconds: int = field(
        default_factory=lambda: _parse_int(os.getenv("MIN_REFRESH_COOLDOWN_SECONDS"), 30)
    )

    # Optional PostgreSQL store. Do not include connection credentials in diagnostics.
    telemetry_database_url: str = field(
        default_factory=lambda: os.getenv("TELEMETRY_DATABASE_URL", "").strip(), repr=False
    )
    enable_telemetry: bool = field(default_factory=lambda: _parse_bool(os.getenv("ENABLE_TELEMETRY"), True))
    telemetry_db_path: Path = field(
        default_factory=lambda: Path(os.getenv("TELEMETRY_DB_PATH", str(BASE_DIR / "data" / "telemetry.db")))
    )

    # Delay prediction model artifact (JSON produced by scripts/train_delay_model.py)
    delay_model_path: Path = field(
        default_factory=_delay_model_path
    )

    # Optional LLM enhancement for natural-language queries (/api/ask)
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "auto").lower())
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip())
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip())
    openai_base_url: str = field(
        default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    )
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip())
    llm_timeout_seconds: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SECONDS", "12.0")))

    # CORS
    cors_origins: list[str] = field(default_factory=lambda: _parse_csv(os.getenv("CORS_ORIGINS"), ["*"]))

    @property
    def active_provider_name(self) -> str:
        if self.rail_provider == "demo":
            return "demo"
        if self.rail_provider == "railradar":
            return (
                "railradar"
                if self.railradar_api_key
                else ("demo" if self.allow_demo_fallback else "railradar")
            )
        if self.rail_provider == "railway_engine":
            return (
                "railway_engine"
                if self.railway_engine_api_key
                else ("demo" if self.allow_demo_fallback else "railway_engine")
            )
        if self.rail_provider == "rapidapi":
            return "rapidapi" if self.rapidapi_key else ("demo" if self.allow_demo_fallback else "rapidapi")
        if self.railradar_api_key:
            return "railradar"
        if self.railway_engine_api_key:
            return "railway_engine"
        if self.rapidapi_key:
            return "rapidapi"
        return "demo"

    @property
    def active_llm_name(self) -> str:
        if self.llm_provider == "none":
            return "none"
        if self.llm_provider == "gemini" and self.gemini_api_key:
            return "gemini"
        if self.llm_provider == "openai" and self.openai_api_key:
            return "openai"
        if self.llm_provider == "auto":
            if self.gemini_api_key:
                return "gemini"
            if self.openai_api_key:
                return "openai"
        return "none"


def get_settings() -> Settings:
    """Create a fresh Settings object from current environment variables."""
    return Settings()
