# RailPulse India — Live Indian Train Status & AI Delay Forecast

A public-ready Python web app for checking **live running status of Indian Railways trains**, built with an **AI engineer's architecture**: pluggable live data providers, TTL caching, SQLite telemetry logging, an ML-ready delay recovery predictor, and a natural-language query endpoint.

---

## Features

- **Public Live Train Tracker Website** (FastAPI + zero-build responsive HTML/CSS/JS)
  - Instant search by 5-digit train number, name, type, or city with autocomplete
  - Live route progress bar, station-by-station timeline, platform, halt duration, and IST ETAs
  - Shareable URLs (`/?train=12952&date=2026-12-21`), auto-refresh every 30s, dark/light theme
  - Transparent **Demo vs. Live Feed** badge so travelers always know the data source
- **Pluggable Live Data Layer**
  - **Out-of-the-box Demo Provider** (`app/providers/demo.py`): 8 major Indian trains simulated coherently against the real IST clock (works immediately without API keys)
  - **RapidAPI IRCTC Live Provider** (`app/providers/rapidapi.py`): connects to `indian-railway-irctc.p.rapidapi.com` or `irctc1.p.rapidapi.com` when `RAPIDAPI_KEY` is set
  - Optional graceful demo fallback when external quotas/timeouts hit
- **AI Delay Forecast Engine** (`app/services/delay_predictor.py`)
  - Predicts final arrival delay, recovery vs. cascade risk, congestion risk, and 80% uncertainty band across upcoming stops
  - Pure-Python runtime (zero heavy ML imports, instant cold starts)
  - Train your own Ridge Regression weights via `scripts/train_delay_model.py` (`--bootstrap` or `--from-db data/telemetry.db`)
- **Natural-Language Assistant** (`POST /api/ask`)
  - Ask *"Where is Vande Bharat to Varanasi?"* or *"Will 12952 reach Vadodara on time?"*
  - Works offline with deterministic intent/entity routing + grounded tool lookup
  - Automatically upgrades to **Gemini** or **OpenAI-compatible** LLMs when `GEMINI_API_KEY` or `OPENAI_API_KEY` is set
- **Telemetry Logging** (`app/services/telemetry.py`)
  - Captures queried snapshots to SQLite (`data/telemetry.db`) so you can accumulate real delay training data over time
- **OpenAPI / Swagger Docs** at `/docs`

---

## Quick Start (Local)

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # optional — works out of the box in demo mode
uvicorn app.main:app --reload
```

Open **http://localhost:8000** in your browser. Interactive API docs are at **http://localhost:8000/docs**.

---

## Connect Real Live Indian Railways Data

### Option A: Railway Engine API (Free Tier — 60 req/min, Recommended)

1. Sign in with Google at [https://railengine.vercel.app](https://railengine.vercel.app) and generate a free API key (`rwe1_*`).
2. Copy `.env.example` to `.env` and set:
   ```env
   RAIL_PROVIDER=railway_engine
   RAILWAY_ENGINE_API_KEY=rwe1_your_key_here
   ```
3. Restart the server — live requests call `https://railway-engine.apkscope.workers.dev/v1/train/{number}/status` (plus `/route`) with the `x-api-key` header, and the UI badge switches to **LIVE FEED**.

### Option B: RapidAPI IRCTC

1. Subscribe to an Indian Railways API on [RapidAPI](https://rapidapi.com/) (`indian-railway-irctc.p.rapidapi.com` or `irctc1.p.rapidapi.com`).
2. Copy `.env.example` to `.env` and set:
   ```env
   RAIL_PROVIDER=rapidapi
   RAPIDAPI_KEY=your_rapidapi_key_here
   RAPIDAPI_HOST=indian-railway-irctc.p.rapidapi.com
   ```
3. Restart the server — the UI badge switches from **DEMO • SIMULATED** to **LIVE FEED**.

### Optional: Enable LLM Answers for `/api/ask`

Add either key in `.env` (RailPulse grounds every response strictly in the live fetched JSON):

```env
GEMINI_API_KEY=your_gemini_key_here
# or
OPENAI_API_KEY=your_openai_key_here
```

---

## Train the Delay Forecast Model

Bootstrap an initial trained artifact immediately (no extra packages needed):

```bash
python scripts/train_delay_model.py --bootstrap
```

Or retrain on real live snapshots once your public site collects en-route + arrived runs:

```bash
python scripts/train_delay_model.py --from-db data/telemetry.db
```

This writes `models/delay_model.json`, which `DelayPredictor` automatically loads on startup (version switches from `heuristic-v1` to `trained-ridge-v1`).

---

## Deploy Publicly (Anyone Can Check)

### Option 1: Render (One-Click Docker)
Push this repo to GitHub and create a new **Blueprint** on Render using the included `render.yaml`. Add `RAPIDAPI_KEY` (and optional `GEMINI_API_KEY`) in the Render dashboard.

### Option 2: Docker / Docker Compose
```bash
docker compose up --build -d
```

### Option 3: Railway / Fly.io
Both platforms detect the included `Dockerfile` automatically and expose `PORT`.

---

## Project Structure

```text
indian-rail-live/
├── app/
│   ├── main.py                  # FastAPI app, routes, static mount
│   ├── config.py                # Env settings + safe IST timezone helper
│   ├── models.py                # Pydantic request/response schemas
│   ├── data/trains_catalog.py   # Major Indian trains catalog & search
│   ├── providers/
│   │   ├── base.py              # Abstract LiveRailProvider interface
│   │   ├── demo.py              # IST-synced simulated live provider
│   │   └── rapidapi.py          # Real RapidAPI IRCTC adapter
│   ├── services/
│   │   ├── cache.py             # Thread-safe TTL cache
│   │   ├── delay_predictor.py   # Heuristic / trained Ridge delay forecaster
│   │   ├── nl_query.py          # Intent router + optional Gemini/OpenAI LLM
│   │   ├── rail_service.py      # Orchestrator (provider + cache + AI + DB)
│   │   └── telemetry.py         # SQLite snapshot logger for ML training
│   └── static/                  # Zero-build responsive web frontend
├── scripts/train_delay_model.py # Pure-Python Ridge regression trainer
├── tests/                       # Unit + FastAPI endpoint tests
├── Dockerfile
├── docker-compose.yml
├── render.yaml
└── requirements.txt
```

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Provider, LLM, delay model version, cache & telemetry stats |
| `GET` | `/api/trains/search?q=rajdhani` | Search trains by number, name, type, or city |
| `GET` | `/api/trains/12952/status` | Live status + station timeline + AI forecast (`?date=YYYY-MM-DD&refresh=true`) |
| `GET` | `/api/trains/12952/predict` | Delay forecast JSON only |
| `POST` | `/api/ask` | Natural-language query (`{"question": "Will 12952 be late?"}`) |

## Disclaimer

This project is an independent open-source tool and is **not** affiliated with Indian Railways or IRCTC. When `RAPIDAPI_KEY` is not set, all train positions are simulated for demonstration and clearly labeled in the UI and API responses.
