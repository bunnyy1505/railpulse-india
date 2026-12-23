# RailPulse India

Live Indian Railways status tracker with an interactive corridor map, coach formation view, `From → To` search, delay forecasting, multilingual voice assistant (`EN` / `हिन्दी`), and IRCTC booking redirects.

**Live demo:** https://railpulse-india.onrender.com

## Key Features

- **Live Train Status (`GET /api/trains/{number}/status`)**
  - On-demand fetching (no idle polling by default), shareable URLs (`/?train=12952`)
  - Real-time delay, speed gauge, progress ring, scheduled vs. expected IST timings, platform, and halt duration
  - Clean halt filtering (strips non-halt passing cabins returned by upstream feeds)
- **Interactive Corridor Map (`app/static/corridor-map.js`)**
  - Leaflet map with automatic Day (`CartoDB Voyager`) / Night (`Dark Matter`) tile switching
  - Animated route line, bearing-rotated pulsing train beacon, clickable station popups, `Center` and `Fit` controls, and SVG fallback
- **Coach Position Strip**
  - Color-coded formation parsed directly from live `coachPosition` data (engine, 1AC/Exec, 2AC, 3AC/CC, Pantry, Sleeper, General/Luggage)
- **Find Trains Between Stations (`From → To`)**
  - Live all-India station autocomplete (`GET /api/stations/search`), station swap, and date/weekday filtering (`GET /api/trains/between`)
  - Click any result row to open that train's status card
- **Delay Forecast Engine (`app/services/delay_predictor.py`)**
  - Pure-Python runtime predicting final delay, recovery vs. risk shift, congestion risk, and P10–P90 uncertainty band
  - Retrainable via `scripts/train_delay_model.py` (`--bootstrap` or `--from-db data/telemetry.db`)
- **Multilingual Voice AI Assistant (`POST /api/ask`)**
  - Recognizes train numbers, full/partial train names across India, Hindi/Devanagari names, and Hinglish filler phrases
  - Multi-turn follow-up context via active train and recent history (`app/data/manual_follow_ups.json` for optional manual preset chips)
  - Optional Gemini or OpenAI synthesis strictly grounded in live JSON, with deterministic English & Hindi fallbacks
  - Browser-native Web Speech API (`en-IN` / `hi-IN`) with neural voice ranking, voice picker, and railway pronunciation cleanup
- **Tickets & IRCTC Module (`app/services/tickets.py`, `app/routers/tickets.py`, `app/static/tickets.js`)**
  - Decoupled availability checker (5-min cache) with live-synced trip summary, `Book on IRCTC`, `Check Seats on ConfirmTkt`, and `Copy Trip Details`
  - Shows an honest notice when the configured RailRadar plan does not include `/seats` (`403 PLAN_UPGRADE_REQUIRED`)

## Caching & Quota Optimization

| Layer | TTL | Notes |
| --- | --- | --- |
| Live status (`IN_TRANSIT`) | `120s` | Fresh tracking while coalescing concurrent requests |
| Live status (`NOT_STARTED`) | `600s` | Train has not departed origin yet |
| Live status (`ARRIVED` / `CANCELLED`) | `3600s` | Final state |
| Refresh cooldown | `30s` | Prevents `?refresh=true` quota bursts |
| Stale-while-error | `600s` | Serves last real position on `429` or timeout |
| Routes, train & station search | `86400s` | Static metadata cached 24 hours |
| Between-stations results | `3600s` | Weekday filtering runs locally |
| Seat availability | `300s` | Isolated ticket cache |

Concurrent cache misses for the same train share a single upstream request via `asyncio.Future` singleflight coalescing.

## Local Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

Open http://localhost:8000 (API docs at http://localhost:8000/docs).

## Environment Variables

See `.env.example` for the full list:

- **Live provider priority (`RAIL_PROVIDER=auto`):** `railradar` → `railway_engine` → `rapidapi` → `demo`
  - `RAILRADAR_API_KEY`: `rg_*` key from https://railradar.in (free tier covers live status, schedules, search, and between-stations)
  - `RAILWAY_ENGINE_API_KEY`: optional `rwe1_*` key from https://railengine.vercel.app
  - `RAPIDAPI_KEY`: optional key for `indian-railway-irctc.p.rapidapi.com` or `irctc1.p.rapidapi.com`
- **Optional LLM synthesis:**
  - `GEMINI_API_KEY` (and optional `GEMINI_MODEL`, default `gemini-2.0-flash`)
  - or `OPENAI_API_KEY` (+ optional `OPENAI_BASE_URL`, `OPENAI_MODEL`)
- **Caching & telemetry:** `CACHE_TTL_SECONDS=120`, `MIN_REFRESH_COOLDOWN_SECONDS=30`, `ENABLE_TELEMETRY=true`

## API Reference

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Provider, LLM, delay model version, cache savings & telemetry stats |
| `GET` | `/api/trains/search?q=...` | Search Indian trains by number, name, or city |
| `GET` | `/api/stations/search?q=...` | All-India station autocomplete |
| `GET` | `/api/trains/between?from=NDLS&to=MMCT&date=YYYY-MM-DD` | Trains between stations filtered by running day |
| `GET` | `/api/trains/{number}/status` | Live status, stops, coordinates, coach formation, and delay prediction |
| `GET` | `/api/trains/{number}/predict` | Delay forecast JSON only |
| `POST` | `/api/ask` | Grounded natural-language query (`question`, optional `train_number`, `history`, `language`) |
| `GET` | `/api/tickets/availability` | Seat availability check + booking links |
| `GET` | `/api/tickets/booking-link` | IRCTC / ConfirmTkt links and trip summary |

## Tests & Model Training

```powershell
# Run full suite (37 tests)
.\.venv\Scripts\pytest.exe -v

# Bootstrap Ridge delay model (pure Python, no numpy/sklearn required)
python scripts/train_delay_model.py --bootstrap

# Retrain from collected live SQLite snapshots
python scripts/train_delay_model.py --from-db data/telemetry.db
```

## Deployment

- **Render:** Connect the repo as a Blueprint; `render.yaml` configures Docker build, health check (`/api/health`), and env vars.
- **Docker:** `docker compose up --build -d`

## Project Layout

```text
app/
├── main.py                    # FastAPI routes and router mounting
├── config.py                  # Env settings and IST timezone helper
├── models.py                  # Pydantic schemas
├── data/
│   ├── trains_catalog.py      # Curated flagship trains
│   ├── stations.py            # Local stations and metro hub mapping
│   ├── station_coords.py      # Coordinate lookup fallback
│   └── manual_follow_ups.json # Optional manual preset prompts
├── providers/
│   ├── base.py                # LiveRailProvider interface
│   ├── railradar.py           # RailRadar live feed, search & between-stations
│   ├── railway_engine.py      # Railway Engine adapter
│   ├── rapidapi.py            # RapidAPI IRCTC adapter
│   └── demo.py                # IST-synced offline demo provider
├── routers/
│   └── tickets.py             # /api/tickets/* router
├── services/
│   ├── cache.py               # Thread-safe TTLCache with stale support
│   ├── rail_service.py        # Adaptive TTL, singleflight & telemetry orchestrator
│   ├── delay_features.py      # Shared ML features
│   ├── delay_predictor.py     # Heuristic / trained Ridge forecaster
│   ├── telemetry.py           # SQLite snapshot logger
│   ├── nl_query.py            # Train extraction, Hindi/English AI & follow-ups
│   └── tickets.py             # Seat availability & IRCTC link builder
└── static/
    ├── index.html
    ├── styles.css
    ├── app.js
    ├── corridor-map.js        # Leaflet interactive map
    ├── voice.js               # EN/HI Web Speech voice module
    └── tickets.js             # Ticket & booking modal
scripts/train_delay_model.py   # Pure-Python Ridge regression trainer
tests/                         # 37 unit and API tests
```

## Disclaimer

RailPulse India is an independent open-source project and is not affiliated with Indian Railways or IRCTC. When no live API key is configured, train status is simulated for demonstration and labeled clearly in the UI and API responses.
