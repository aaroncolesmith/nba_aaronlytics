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

## Architecture

### Overview
Full-stack NBA analytics platform. The React SPA is served by Vite in development; in production the FastAPI backend serves the pre-built `frontend/dist/` directory as static files on the same port.

### Data pipeline
- Source: Two remote Parquet files on GitHub (`nba_games.parquet`, `nba_box_scores.parquet`) fetched via `httpx`.
- Disk cache: Files are cached in the OS temp directory (`/tmp/nba_cache/`) and refreshed every 12 hours.
- In-memory cache: `_BOX_SCORES_CACHE` holds the processed DataFrame and refreshes every 6 hours. The processing step (joins, derived stats, impact share, etc.) is expensive (~seconds).
- All computed stats (DARKO Lite, stocks, net rating, impact share, etc.) are derived during load in `load_box_scores_df()`.

### Backend (`backend/main.py`)
FastAPI application with four groups of endpoints:
- **`/api/games`** — game listing by date.
- **`/api/analyze`** — aggregates box score data for a single game or date range, runs PCA + KMeans clustering, returns player coordinates and PCA loadings.
- **`/api/compare`** — compares a player's first N games against all historical players using PCA distance.
- **`/api/ai/*`** — AI assistant pipeline: `/ai/interpret` → plan, `/ai/analyze` → full pipeline, `/ai/insights` → narrative generation.

### AI module (`backend/ai/`)
- `client.py`: `AIClient` supports three backends — **Ollama** (local, OpenAI-compatible), **Gemini** (Google), **NVIDIA NIM** (OpenAI-compatible cloud).
- `settings.py` + `ai_settings.json`: stores active backend/model and API keys. Keys can also be set via `GOOGLE_API_KEY` / `NVIDIA_API_KEY` environment variables.
- `prompts.py`: All LLM system prompts. The interpreter converts free-text queries into a structured JSON analysis plan with fields like `analysis_type`, `metrics`, `start_date`, `end_date`, and `dispatch_mode`.
- `query_log.py`: Writes per-query timing and ratings to `backend/query_log.jsonl` for model benchmarking.

### Frontend (`frontend/src/`)
Single `App.jsx` (~1700 lines) containing all views and a shared `AnalysisResults` component. Views are controlled by the `view` state: `game`, `custom`, `compare`, `ask`, `perf`.

**URL state sync**: The entire analysis state (view, dates, selected stats, aggregation mode, selected players, etc.) is serialized into URL query params on every state change, enabling shareable deep links.

**Visualization components:**
- `PCAPlot.jsx` — D3-driven interactive scatter plot; supports zoom, player selection, tooltip pinning.
- `RadarStats.jsx` — Radar/spider chart for multi-player stat comparison.
- `HeatmapStats.jsx` — Heatmap alternative to the radar chart.
- `BarChart.jsx` — Per-stat distribution chart ranked by PCA importance.
- `AskAI.jsx` — Natural language query interface; calls `/api/ai/analyze` and renders inline results or dispatches to the existing analysis views.
- `AIPerformanceLog.jsx` — Reads `query_log.jsonl` summary for model benchmarking.

### Stat naming conventions
- Raw totals: `pts`, `ast`, `trb`, etc.
- Per-game: `pts_pg`, `ast_pg`, etc. (computed in backend from totals / games played)
- Per-36-minute: `pts_per_36`, etc.
- Rate/advanced: `ts_pct`, `usg_pct`, `darko_lite`, `impact_share`, etc.
- `MASTER_STATS_LIST` in `main.py` is the authoritative list of stats fed into PCA.
