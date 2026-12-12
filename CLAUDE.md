# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Running the app (both services)
```bash
./start.sh
```
- Backend: http://localhost:8008 (FastAPI + Swagger at `/docs`)
- Frontend: http://localhost:5173 (Vite dev server)

### Running services individually
```bash
# Backend
source venv/bin/activate && cd backend && uvicorn main:app --host 0.0.0.0 --port 8008

# Frontend
cd frontend && npm run dev
```

### Frontend build
```bash
cd frontend && npm run build   # outputs to frontend/dist/
```

### Deploying to Google Cloud Run
```bash
./deploy.sh   # requires gcloud CLI configured with a project
```

### College data collection (run offline, outputs committed to backend/data/)
```bash
source venv/bin/activate
python scripts/collect_college.py --season 2026
# Options: --force (re-fetch raw JSON), --top-n N, --comps N
```
Outputs: `backend/data/college_2026_players.parquet` and `backend/data/college_2026_comps.parquet`.
Raw JSON downloads are cached in `scripts/.cache/` (git-ignored). To add a new season, run the
command with `--season <year>` and commit the new parquet files.

### NBA game/box-score collection (runs daily via GitHub Actions; can also be run manually)
```bash
source venv/bin/activate
python scripts/collect_nba.py --data-dir data_branch            # default: --source bbref
python scripts/collect_nba.py --source scrape --data-dir data_branch   # legacy direct scrape
```
By default (`--source bbref`) this downloads the raw BBRef-native `nba_games.parquet` /
`nba_box_scores.parquet` from the `aaroncolesmith/bbref` repo (which does the actual
basketball-reference scraping daily and also feeds other tools), computes the per-game derived
stat columns (DARKO Lite, on/off net rating, home/away & rest & opponent-strength splits, impact
share, Win Shares, etc.) over the full dataset, and writes both files to `--data-dir`.
`--source scrape` keeps the older in-house scraper (incremental, per `--season`) as a fallback.
See "Data pipeline" below for where these files live and how the app consumes them.
`.github/workflows/collect_nba.yml` runs this hourly (picking up bbref's update whenever it lands) and pushes
the result to the
`data` branch — see that workflow's comments for the squash-commit mechanics.

## Architecture

### Overview
Full-stack NBA analytics platform. The React SPA is served by Vite in development; in production the FastAPI backend serves the pre-built `frontend/dist/` directory as static files on the same port.

### Data pipeline
- Source: Two Parquet files (`nba_games.parquet`, `nba_box_scores.parquet`) fetched via `httpx`
  from this repo's own `data` branch (raw.githubusercontent.com), not a remote/third-party repo.
  That branch holds nothing else — it's a dedicated, orphaned branch that gets force-pushed as a
  single fresh commit on every update (see `.github/workflows/collect_nba.yml`), so it never
  accumulates git history; `main`'s own commit history is unaffected.
- The files themselves are produced by `scripts/collect_nba.py` (raw data from the bbref repo;
  see "NBA game/box-score collection" above), which bakes in all per-game derived stats (DARKO
  Lite, stocks, net rating, on/off net rating components, home/away & rest & opponent-strength
  splits, impact share, etc.) additively, alongside the original BBRef-native columns — nothing is
  renamed, mutated, or filtered, since other tools consume these same files directly.
- Disk cache: Files are cached in the OS temp directory (`<tempdir>/nba_cache/`). At most every
  15 minutes (`DATA_FRESHNESS_CHECK_SECONDS`) `download_file()` asks GitHub whether the `data`
  branch file changed, via a conditional GET on its ETag (stored next to it as `*.etag`), and only
  re-downloads when it has. If GitHub is unreachable, the cached copy is used.
- In-memory cache: `_GAMES_CACHE` and `_BOX_SCORES_CACHE` hold the processed DataFrames and are
  rebuilt (in a worker thread) only when a cached parquet on disk has been replaced by a newer
  download. `load_box_scores_df()` filters to `mp > 0`, renames a few BBRef column variants,
  applies `TEAM_MAPPING`, attaches `season` (from games, deduped by `game_id`), `year` and
  `decade`, and sorts by player then date; `_BOX_SCORES_CACHE['players']` is the career table
  behind `/api/players`. The derived-stat computation itself lives in `collect_nba.py`.
  These frames are shared across requests and threads: never modify them in place.
- Heavy endpoints (`/api/analyze`, `/api/compare`, the `/api/ai/analyze` compute step, LLM calls)
  run their CPU-bound or blocking work via `asyncio.to_thread`; routes with no awaits are plain
  `def` so FastAPI runs them in its threadpool. Keep new pandas/sklearn work off the event loop.
- `/api/analyze`, `/api/compare`, etc. still do their own request-time *aggregation* over these
  per-game columns (summing/averaging across whatever games/date-range was requested) — only the
  per-game precomputation moved out of the request path.

### Backend (`backend/main.py`)
FastAPI application with five groups of endpoints:
- **`/api/games`** — game listing by date.
- **`/api/analyze`** — aggregates box score data for a single game or date range, runs PCA + KMeans clustering, returns player coordinates and PCA loadings.
- **`/api/compare`** — compares a player's first N games against all historical players using PCA distance.
- **`/api/college/*`** — College stats: `/college/seasons` lists available seasons; `/college/analyze?season=2026` loads the committed parquet files and runs the same PCA pipeline over college anchors + their nearest-neighbor comps. Response shape is identical to `/api/analyze` so the frontend reuses `<AnalysisResults/>` unchanged.
- **`/api/ai/*`** — AI assistant pipeline: `/ai/interpret` → plan, `/ai/analyze` → full pipeline, `/ai/insights` → narrative generation.

The PCA code is shared: `_run_pca_pipeline` (PCA + KMeans + loadings + tooltips, in the `/api/analyze` response shape) serves `/api/analyze` and `/api/college/analyze`; `/api/compare` builds on the same pieces (`_pca_project`, `_pca_loadings`, `_player_records`) but colours by distance to the target instead of KMeans. `_pca_project` clips each stat to its mean ± 10σ before scaling. Change PCA behaviour there, not per route.

#### College data schema (`backend/data/`)
- `college_<year>_players.parquet` — one row per player-season; anchors flagged `is_anchor=True`; includes `player_class`, `position_label`, `season`, all rate/advanced stats.
- `college_<year>_comps.parquet` — anchor→comp edge table: `anchor_trid`, `neighbor_name`, `neighbor_season`, `rank` (1–10), `similarity` (0–100).
- Stats source: `barttorvik.com/getadvstats.php` (JSON, no auth required with browser UA). Comps are computed in-house via nearest-neighbor in standardized stat space (Barttorvik's comps page is JS-gated).

### AI module (`backend/ai/`)
- `client.py`: `AIClient` supports three backends — **Ollama** (local, OpenAI-compatible), **Gemini** (Google), **NVIDIA NIM** (OpenAI-compatible cloud).
- `store.py`: where the non-secret AI state lives, chosen by `AI_STORAGE`: `file` (default; `backend/ai_settings.json` + `backend/query_log.jsonl`) or `firestore` (production, set by `deploy.sh`: document `ai_config/settings` and collection `ai_query_log`). Store calls block, so use them from plain `def` routes or `asyncio.to_thread`.
- `settings.py`: active backend/model via the store, cached 30s. API keys come only from `GOOGLE_API_KEY` / `NVIDIA_API_KEY` env vars (Secret Manager on Cloud Run); locally the settings route may also write them to `backend/.env`, but on Cloud Run it refuses new keys with a 400.
- `prompts.py`: All LLM system prompts. The interpreter converts free-text queries into a structured JSON analysis plan with fields like `analysis_type`, `metrics`, `start_date`, `end_date`, and `dispatch_mode`.
- `query_log.py`: Writes per-query timing and ratings through the store for model benchmarking. The public log-write routes are rate-limited (`rate_limit_log_writes` in `security.py`) and size-capped, since entries are kept durably.

### Frontend (`frontend/src/`)
Single `App.jsx` (~1800 lines) containing all views and a shared `AnalysisResults` component. Views are controlled by the `view` state: `game`, `custom`, `compare`, `ask`, `perf`, `college`.

**URL state sync**: The entire analysis state (view, dates, selected stats, aggregation mode, selected players, etc.) is serialized into URL query params on every state change, enabling shareable deep links.

**Visualization components:**
- `PCAPlot.jsx` — D3-driven interactive scatter plot; supports zoom, player selection, tooltip pinning.
- `RadarStats.jsx` — Radar/spider chart for multi-player stat comparison.
- `HeatmapStats.jsx` — Heatmap alternative to the radar chart.
- `BarChart.jsx` — Per-stat distribution chart ranked by PCA importance.
- `AskAI.jsx` — Natural language query interface; calls `/api/ai/analyze` and renders inline results or dispatches to the existing analysis views.
- `AIPerformanceLog.jsx` — Reads the query-log summary (`/api/ai/log/summary`) for model benchmarking.

### Stat naming conventions
- Raw totals: `pts`, `ast`, `trb`, etc.
- Per-game: `pts_pg`, `ast_pg`, etc. (computed in backend from totals / games played)
- Per-36-minute: `pts_per_36`, etc.
- Rate/advanced: `ts_pct`, `usg_pct`, `darko_lite`, `impact_share`, etc.
- `MASTER_STATS_LIST` in `main.py` is the authoritative list of stats fed into PCA.
