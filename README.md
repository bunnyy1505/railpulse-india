# RailPulse India

Track an Indian Railways train, compare direct services and estimate arrival delays. The app runs locally with a simulated feed. Connect a supported rail data provider for live status.

[Open the demo](https://railpulse-india.onrender.com) · [API docs](https://railpulse-india.onrender.com/docs) · [Check the active feed and model](https://railpulse-india.onrender.com/api/health)

![RailPulse with a 3D train crossing a mountain bridge](docs/express.jpg)

## Ride along or watch from the bridge

The WebGL train moves through a Himalayan sunrise. Select the **camera** icon to stand beside the track and watch the coaches pass. Select it again to follow the cab. Switch to night mode for moonlight, working headlights and illuminated windows.

| Control | Action |
| --- | --- |
| Play or pause, or Space with the scene focused | Start or stop the train |
| Drag or arrow keys | Rotate the camera |
| + and − | Zoom in or out |
| Home | Reset the camera and restart the journey |
| Expand and Escape | Enter and leave the full-screen view |

After tracking a train, select **3D** in the header to reopen the scene. It pauses when offscreen and starts paused if your device requests reduced motion. A still image loads if WebGL is unavailable.

The train, wheels, rails and bridge use procedural 3D geometry. The scenery uses generated mountain and deodar textures. The scene is illustrative. Check the dashboard for the selected train’s reported or simulated position.

## Try it

- **Track Train** — enter `12952` to see the route, next halt, coach positions when available, and projected delay. Share a result with `/?train=12952`.
- **Between stations** — search by station or city, then filter scheduled trains by date.
- **Ask AI** — type or speak “Trains from Delhi to Mumbai tomorrow” or “NDLS से MMCT तक कल”. Select a train to open its status for that service date. Ask “Where is 12952?” for a single train.
- **Tickets** — open an external booking page. Seat availability depends on the provider plan.

<details>
<summary>See the journey planner and tracking dashboard</summary>

![A demo journey search showing departure, overnight arrival and a clickable train](docs/planner.jpg)

![RailPulse showing a simulated journey from New Delhi to Mumbai Central](docs/dashboard.jpg)

</details>

## Ask about ticket rules

Try “Can I change my boarding point?” or “How do I cancel an e-ticket?” in Ask AI. English and Hindi questions matching a small set of reviewed topics retrieve a local summary with the official [boarding](https://contents.irctc.co.in/en/boardingPointChange.html) or [refund](https://contents.irctc.co.in/en/RefundCancellationRules.pdf) link. This guide does not retrieve changes automatically. Confirm current rules on IRCTC before acting.

## Check a connection

After tracking a train, open **Journey tools** below the map. Pick an upcoming halt, enter the onward departure and allow time for changing trains. Enter the final station code to look for later departures. Save up to 12 trips in your current browser. Select a saved trip again and press **Saved** to remove it.

**Trip alerts** enables follow mode and reports a change in run state or next halt, delays changing by at least five minutes in one update, and the approach within 10 km of the next station. Alerts appear inside the open page. The browser does not receive background push messages.

**Arrival history** shows the latest 30 service dates with recorded arrivals, one arrival per date. On time means no more than five minutes late. Select a date and play or scrub through its latest 250 recorded observations. The sample depends on what was tracked. Demo activity never fills this report.

Try asking **Connection 12952 on 2030-01-02 at RTM leaving 2030-01-03 00:40 to BRC**. This structured English query uses a 20-minute transfer allowance. The first date identifies the incoming service at its origin. The second date and time are the scheduled departure at the transfer station in IST.

The checker compares a forecast window with the departure minus transfer time. A negative margin means the expected arrival leaves too little time. “Tight” means the range crosses the deadline, and “unlikely” means even the earliest estimate misses it. These are scenario estimates, not measured probabilities. Verify platforms, running status and seats before travelling. Suggestions use timetable days and cover the next 24 hours when available.

## Track a train on the map

Open [train 12952 in 3D](https://railpulse-india.onrender.com/?train=12952&view=3d) or choose **3D satellite** on a train dashboard or **Between stations** result. A missing position opens the regular map with available station details.

- Drag to orbit and tilt. Use **+** and **−** to zoom, **2D** for overhead view, or the compass to reset. **Street map** returns to station times and the full route. Escape closes the viewer.
- The 3D train is enlarged for visibility. Coaches follow lines between mapped points, which may differ from the tracks. **Estimated motion** uses reported speed for up to two minutes from the update time and stops at the next mapped point or halt (on a supplied track, follows bends up to the next halt). Speed labeled **avg** does not drive live motion. The demo can animate using its simulated average.
- **Show pin** returns to the last mapped position. **Preview** plays an illustrative pass when motion is unavailable. The Google Maps link opens the last pin. The viewer checks for updates every two minutes while visible. **Auto 2 min** toggles these checks. Closing the view restores the dashboard setting.
- The satellite background is a 2024 mosaic. Train updates come from the rail feed. [Sentinel-2 cloudless](https://s2maps.eu) by [EOX IT Services GmbH](https://eox.at) contains modified Copernicus Sentinel data 2024. Imagery is [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), displayed in perspective. This demo uses the [non-commercial service](https://cloudless.eox.at/license-non-commercial). For commercial deployments, obtain a suitable imagery license or change the tile source and attribution.

On the street map, **Center** zooms to the pin. **Full route** shows the journey. Select a station to see its timings and open it in Google Maps.

- **Follow every 2 min** subscribes to the selected train and service date while the tab is visible. The dashboard and satellite viewer share a WebSocket with HTTP polling as a fallback. Following stops at arrival or cancellation. The socket reads the ordinary cache, so provider updates can be less frequent than the two-minute checks. **Refresh** requests an update subject to the server cooldown.
- Check the source and IST timestamp. A provider location may itself be approximate. Without coordinates for the train, RailPulse uses a station report or estimates progress between mapped points. Lines connect known points and can differ from the actual track. The demo feed simulates travel.
- **Google Maps** opens a snapshot of the displayed pin. If no position is available, the link searches for a station instead. Keep RailPulse open to follow subsequent updates.
- The status API includes `map_path` and nullable `map_position`. Its `kind` is `provider`, `station`, `estimate`, `origin` or `destination`. Check `is_demo`, `cached` and `warning` alongside the pin.

The interactive map uses Leaflet with OpenStreetMap tiles. Follow the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) and use a dedicated tile service for high traffic. The [station coordinate extract](app/data/india_stations.csv) is © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). It comes from [@railroute-ts/india 2026.9.0](https://www.npmjs.com/package/@railroute-ts/india/v/2026.9.0), filtered to India using Natural Earth country boundaries and exported as station code, latitude and longitude. Provider coordinates take priority, followed by the curated list and the extract.

### Optional track geometry

Set `RAIL_TRACK_DIR` to a directory containing licensed, directed train routes. For train 12952 use `12952.geojson` containing one GeoJSON Feature with a LineString in travel order. Each coordinate is a longitude and latitude pair. Include these properties.

| Property | Contents |
| --- | --- |
| `from`, `to` | Exact origin and destination station codes |
| `distance_km` | Array of cumulative timetable kilometres, one per vertex, starting at zero |
| `attribution` | Source credit to display below the map |

The loader checks direction, mileage, stop alignment and implausible jumps. Missing or incompatible files fall back to known points. A track line changes route interpolation and animation, never a reported location. No licensed track dataset is bundled.

## Run locally

Use Python 3.12. In PowerShell, run the following from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts/train_delay_model.py --bootstrap
python -m uvicorn app.main:app --reload
```

Open [RailPulse](http://localhost:8000) or [Swagger](http://localhost:8000/docs). No keys are needed for the demo. Run the tests with `python -m pytest -q`.

For Docker, run `docker compose up --build -d`. The image builds its own synthetic model in `bootstrap/`, outside the mounted `models/` directory. Render uses the Dockerfile and [render.yaml](render.yaml).

## How it works

```mermaid
flowchart TD
    UI["Browser and voice input"] --> API["FastAPI"]
    API --> Q["Assistant"]
    Q --> P["LangGraph direct journey planner"]
    P --> R["Rail service and cache"]
    Q --> R
    API --> R
    R --> F["Live provider or demo"]
    R --> M["Delay forecast"]
    R --> D["SQLite or PostgreSQL snapshots"]
    D --> T["Offline training"]
    T --> M
```

The planner checks station names and codes, then calls the timetable tool. It shows up to three direct services, shortest known duration first. City names use a primary station, so try exact codes for other terminals. Dates refer to the train’s origin service day. Times are in IST. A `+1d` marker means arrival the next day.

The planner works without an LLM. For individual train questions, Gemini or OpenAI can optionally phrase an answer using the retrieved status. Browser speech support varies by device.

## How accurate is the forecast?

The bundled Ridge model uses **synthetic data**. These results measure performance on generated examples only. Accuracy on real journeys is still unknown.

| Validation measure | Result |
| --- | ---: |
| Training / held-out examples | 960 / 240 |
| Mean absolute error if the current delay stays unchanged | 12.06 min |
| Ridge mean absolute error | 5.30 min |
| Ridge root mean squared error | 6.76 min |
| Ridge R² | 0.8476 |

Reproduce these figures with `python scripts/train_delay_model.py --bootstrap` (seed 42). The output JSON contains the metrics. Validation and the running app use the same rounded Ridge coefficients and scoring function. The displayed uncertainty range is an estimate, with no measured real-world coverage yet.

### Compare forecast models

Run `python scripts/compare_models.py --bootstrap` for the reproducible baseline. For the full offline comparison install `python -m pip install -r requirements-ml.txt` as well, then run `python scripts/compare_models.py --bootstrap --trees`. The tree libraries are optional and stay out of the web container.

| Mean absolute error on the same 240 synthetic examples | Minutes |
| --- | ---: |
| Keep current delay | 12.061 |
| Ridge | 5.297 |
| LightGBM | 5.663 |
| XGBoost | 5.863 |

For later service dates from actual observations, replace `--bootstrap` with `--from-store`. Use `--output reports/experiment-01.json` to keep a report including tail error and the share of forecasts within ten minutes. The comparison never deploys a winner. These synthetic results do not establish accuracy on real journeys.

### Collect real journey history

Fresh status requests save snapshots when telemetry is enabled. Cached responses do not create observations. The default store is SQLite at `data/telemetry.db`. Use a persistent volume or a managed PostgreSQL database for history that survives redeploys.

- **Hosted** — set `TELEMETRY_DATABASE_URL` to a private PostgreSQL connection string in your deployment secrets. Use your provider’s TLS settings. The database user needs permission to create tables and indexes. Existing SQLite data stays in place. Switching backends does not copy it.
- **Local PostgreSQL** — set a random URL-safe `RAIL_DB_PASSWORD` in your local environment. Run `docker compose -f docker-compose.yml -f compose.postgres.yaml up --build`. The named volume persists across container restarts. The database port is private.
- **Verify** — check `/api/health` for `telemetry.backend`, `observed_snapshots` and any storage error. A database outage leaves train tracking available. Failed observations are not queued.

For a fixed set of trains, run the following command from a scheduler with your configured live provider and database. Replace the example origin date with the service date. Keep that same date across midnight until the train arrives.

```sh
python scripts/collect_history.py --date 2026-12-29 12952 12951
```

Each invocation checks each distinct train once. Configure the interval to fit your provider quota and retention permissions. No background poller runs by default. The collector skips cached, simulated, mismatched and estimated results and stops on rate limiting.

### Evaluate with real trips

1. Capture both in-transit and arrival reports. The trainer excludes demo and estimated sources. A later arrival correction updates the label without duplicating training rows.
2. Collect at least 30 paired in-transit snapshots across two or more service dates. Run `python scripts/train_delay_model.py --from-store --output models/candidate.json` against the configured store. To read a particular SQLite file use `--from-db data/telemetry.db`.
3. Compare the candidate’s `mae` with `baseline_mae` on later dates. All snapshots from one service date stay together. Each snapshot counts once, so frequently tracked trips carry more weight.
4. To use the candidate, set `DELAY_MODEL_PATH=models/candidate.json` and restart. In Docker, mount the file inside the container. Check `delay_model_version` at `/api/health`.

By default the app prefers `models/delay_model.json`, then the Docker bootstrap model. If no valid model loads, the app reports `heuristic-v1`. A live rail feed can still use a synthetic forecast model.

Run `python -m pytest -q` and `node --test tests/*.test.cjs` locally. Set `RAIL_TEST_POSTGRES_URL` to a dedicated test database to exercise the PostgreSQL cases in isolated schemas.

## Environment Variables

For optional integrations, copy `.env.example` to `.env` and fill in the relevant keys. Keep credentials out of Git.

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
| `GET` | `/api/trains/{number}/history` | Last 30 recorded arrivals, or up to 250 observations with `day=YYYY-MM-DD` |
| `GET` | `/api/trains/{number}/connection` | Origin day, station code, onward departure, walking minutes and optional onward station |
| `WS` | `/api/trains/{number}/follow` | One service date supplied as `day` |
| `GET` | `/api/health` | Provider, LLM, delay model version, cache savings & telemetry stats |
| `GET` | `/api/trains/search?q=...` | Search Indian trains by number, name, or city |
| `GET` | `/api/stations/search?q=...` | All-India station autocomplete |
| `GET` | `/api/trains/between?from=NDLS&to=MMCT&date=YYYY-MM-DD` | Trains between stations filtered by running day |
| `GET` | `/api/trains/{number}/status` | Live status, stops, coordinates, coach formation, and delay prediction |
| `GET` | `/api/trains/{number}/predict` | Delay forecast JSON only |
| `POST` | `/api/ask` | Grounded natural-language query (`question`, optional `train_number`, `history`, `language`) |
| `GET` | `/api/tickets/availability` | Seat availability check + booking links |
| `GET` | `/api/tickets/booking-link` | IRCTC / ConfirmTkt links and trip summary |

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

## Reproduce the concurrency check

Run `python scripts/benchmark_follow.py` with the regular project dependencies. The benchmark creates a fresh in-process FastAPI app for each run, uses a simulated 80 ms provider and checks the train number in every response. No external provider calls are made.

| Concurrent requests | Distinct train keys | Simulated provider calls | Requests sharing a call |
| ---: | ---: | ---: | ---: |
| 100 | 1 | 1 | 99 |
| 100 | 10 | 10 | 90 |
| 100 | 100 | 100 | 0 |

The script prints local p95 latency. Results measure request coalescing within one process and exclude network latency. Scrape `/metrics` for Prometheus-format request, cache and coalescing counters. The counters reset on process restart.

## Disclaimer

RailPulse India is an independent open-source project and is not affiliated with Indian Railways or IRCTC. When no live API key is configured, train status is simulated for demonstration and labeled clearly in the UI and API responses.
