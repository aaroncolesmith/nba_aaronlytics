# College Players PCA Analysis — Implementation Plan

A new analysis mode that pulls the top college players for a season, finds each
one's most-similar historical players, and runs the existing PCA / KMeans pipeline
over that combined set so we can see how the class clusters against each other and
against their comps.

This is a single-season MVP (**2026**) built so additional seasons are a one-line add.

---

## Decisions (locked)

| Decision | Choice | Notes |
|---|---|---|
| Cohort size | **Top 50** players from the season leaderboard | ~50 anchors + up to ~500 comp rows |
| Scrape transport | **httpx + browser-like headers** | No headless browser dependency |
| Storage | **Committed parquet per season** under `backend/data/` | Reproducible; no live scraping in prod |
| Comps source | **Computed in-house via nearest-neighbor** | See "Key finding" below |

### Key finding from data probing (read this first)

- **Leaderboard / stats endpoint is open.** `GET https://barttorvik.com/getadvstats.php?year=2026&start=20251101&end=20260501`
  returns a JSON array-of-arrays — one row per player-season, **67 fields each**, with the
  player id (`trid`) embedded. A plain `User-Agent` header is enough; no JS challenge.
- `getadvstats.php?year=all&...` returns **every historical player-season** (~35 MB) in the
  same shape — this is our pool for finding comparable players.
- **The comps page IS gated.** `playerstat.php?trid=...&compyear=...` (and `?json=1`) returns a
  `"Verifying Browser..."` JS-challenge page. Since we chose httpx-only (no Playwright), we
  **cannot scrape Barttorvik's rendered comp table.**
- **Therefore we replicate the comps ourselves.** Barttorvik's "similar players" is essentially a
  nearest-neighbor search in standardized advanced-stat space. We have the full historical dump,
  so for each top-50 anchor we compute our own top-10 nearest neighbors. This is an *approximation*
  of Barttorvik's proprietary index, fully reproducible, and matches how the rest of this app already
  thinks (standardize → distance/PCA). Flagged in the UI as "similar players (computed)".

### Decoded `getadvstats.php` column map (verified against Cameron Boozer, trid 134971)

Confirmed indices — the collector finalizes the rest:

| idx | field | idx | field |
|----|----|----|----|
| 0 | player name | 19/20/21 | 3PM / 3PA / 3P% |
| 1 | team | 22 | blk% |
| 2 | conference | 23 | stl% |
| 3 | games | 24 | FT rate |
| 4 | min% | 25 | class (Fr/So/Jr/Sr) |
| 5 | O-Rtg | 26 | height |
| 6 | usage% | 31 | **year (season)** |
| 7 | eFG% | 32 | **trid (player id)** |
| 8 | TS% | 33 | hometown |
| 9 | ORB% | 47 | D-Rtg |
| 10 | DRB% | 48 | BPM |
| 11 | AST% | 50/51 | OBPM / DBPM |
| 12 | TO% | 64 | role label ("Stretch 4") |
| 13/14/15 | FTM / FTA / FT% | 66 | birthdate |
| 16/17/18 | 2PM / 2PA / 2P% | | |

> ⚠️ Indices 27–30, 34–46, 49, 52–63, 65 are unverified (recruiting rank, shot-location splits,
> adjusted ratings, etc.). **Task 1.1 nails these down** before they're used.

---

## Architecture

```
                 getadvstats.php (json, ungated)
                          │
        ┌─────────────────┴──────────────────┐
        │ year=2026 (cohort)   year=all (pool)│
        ▼                                     ▼
  scripts/collect_college.py  ── nearest-neighbor comps ──┐
        │                                                 │
        ▼                                                 ▼
  backend/data/college_2026_players.parquet   college_2026_comps.parquet
        │
        ▼
  backend/main.py  /api/college/seasons   /api/college/analyze?season=2026
        │  (reuses StandardScaler → PCA(2) → KMeans → loadings, same response shape)
        ▼
  frontend  "College Stats" tab + season dropdown → reuses <AnalysisResults/>
```

The college data is **already season-aggregated per player**, so it does NOT go through the
box-score load pipeline. We load the committed parquet and feed it straight into a shared PCA
core. The response shape mirrors `/api/analyze` exactly so `<AnalysisResults/>` renders unchanged.

---

## Part 1 — Data Collection

New script: **`scripts/collect_college.py`** (run manually / offline). Output committed to `backend/data/`.

### Task 1.1 — Fetch + decode the season leaderboard
- httpx GET `getadvstats.php?year=2026&start=20251101&end=20260501` with a realistic
  `User-Agent` (Chrome desktop string used in probing works).
- Parse the JSON array-of-arrays into a DataFrame using a `COLLEGE_COLUMNS` index→name map.
- **Finalize the unverified column indices** (27–30, 34–63, 65) by cross-referencing a couple of
  known players against barttorvik.com. Document the final map in the script.
- Acceptance: DataFrame with ~5,000 rows for 2026, named columns, `trid` populated.

### Task 1.2 — Select the Top 50 anchors
- Rank the leaderboard by an overall-value column (BPM idx 48, or the site's default sort) and
  take the top 50 with a sane minimum games/minutes filter.
- Acceptance: 50 anchor `trid`s with full stat rows.

### Task 1.3 — Fetch the historical comp pool
- httpx GET `getadvstats.php?year=all&start=20251101&end=20260501` → ~35 MB. Cache the raw JSON
  locally (`scripts/.cache/`, git-ignored) so re-runs don't re-download.
- Parse into the same column schema.
- Acceptance: multi-season DataFrame; spot-check a known historical player exists.

### Task 1.4 — Compute top-10 similar players per anchor
- Define `COMP_FEATURES` = standardized advanced stats used for similarity (usage%, O-Rtg, TS%,
  eFG%, ORB%, DRB%, AST%, TO%, blk%, stl%, FT-rate, 3P-rate, BPM, OBPM, DBPM). Tune as needed.
- `StandardScaler` over the **full historical pool**, then for each anchor compute Euclidean
  distance to all rows; take the 10 nearest, excluding the anchor's own player-season.
- Convert distance → a 0–100 `similarity` score (e.g. `100 * exp(-dist)` or min-max) for display.
- Decisions to make here (documented inline): exclude same player across years? restrict pool to
  players with a minimum games/minutes? cap how recent a comp can be?
- Acceptance: each anchor has exactly 10 ranked comps with similarity scores.

### Task 1.5 — Write the parquet outputs
Define a stable **stored schema** (NOT the raw 67-field array). Two files:

`backend/data/college_2026_players.parquet` — deduped union of all player-seasons in the analysis
(50 anchors + their unique neighbors), one row per player-season:
```
player, trid, season (the player's own year), team, conf, class, height,
position, birthdate, is_anchor (bool), games, min_pct,
ortg, drtg, usg_pct, efg_pct, ts_pct, orb_pct, drb_pct, ast_pct, tov_pct,
ft_pct, two_pct, three_pct, threep_rate, blk_pct, stl_pct, ft_rate,
bpm, obpm, dbpm
```

`backend/data/college_2026_comps.parquet` — anchor→neighbor edges for the relationship UI:
```
cohort_season (2026), anchor_trid, anchor_name, neighbor_trid, neighbor_name,
neighbor_season, rank (1-10), similarity
```
- Acceptance: both files load with `pd.read_parquet`; row counts sane; no NaN in PCA feature cols
  for anchors.

### Task 1.6 — Make the run reproducible
- `python scripts/collect_college.py --season 2026` regenerates both parquet files.
- Add `httpx` is already in `requirements.txt`; add any new dep there.
- Add `scripts/.cache/` to `.gitignore`. Commit the two parquet files.
- Document the command in `CLAUDE.md` under a new "College data collection" section.

---

## Part 2 — Backend analysis endpoint

### Task 2.1 — Shared PCA core (refactor)
- The PCA block (StandardScaler → PCA(2) → KMeans → loadings → key_features → z-score top stats →
  response dict) is duplicated in `/api/analyze` and `/api/compare`. Extract a helper
  `run_pca_pipeline(df, feature_cols, id_col='player')` returning the standard response dict
  (`players`, `loadings`, `key_features`, `available_stats`, `explained_variance`, ...).
- Refactor `/api/analyze` to call it (behavior-preserving) so College reuses the exact same shape.
- Acceptance: existing `/api/analyze` output unchanged for a sample game/date range.

### Task 2.2 — Define `COLLEGE_STATS_LIST` + definitions
- Mirror `MASTER_STATS_LIST` but for the college stored schema (the advanced columns above).
- Add matching entries to `STAT_DEFINITIONS` (name/formula/description) so tooltips work — reuse
  existing keys where they overlap (`ts_pct`, `efg_pct`, `usg_pct`, `bpm`, `ortg`, `drtg`,
  `ast_pct`, etc.).

### Task 2.3 — `GET /api/college/seasons`
- Scan `backend/data/` for `college_*_players.parquet`, return `[{season: 2026, player_count, anchor_count}]`.
- Drives the frontend dropdown so new seasons appear automatically.

### Task 2.4 — `GET /api/college/analyze?season=2026`
- Load `college_<season>_players.parquet`, select `COLLEGE_STATS_LIST` columns present, call
  `run_pca_pipeline`.
- Augment each returned player with `is_anchor`, `class`, `position`, `season`, `team`.
- Optionally attach comp edges from the comps parquet (so the UI can show "comp of X").
- Acceptance: returns the standard analysis shape; `players` includes 50 anchors flagged
  `is_anchor=true` plus their comps; `explained_variance` present.

### Task 2.5 — Cache loaded college frames
- Small in-memory dict keyed by season (these files are tiny; load once).

---

## Part 3 — Frontend

### Task 3.1 — Add the "College Stats" tab
- In `App.jsx`, add `'college'` to the `view` state options and a nav button next to
  "Player Compare" (line ~701), styled like the others. Clear `selectedPlayers` on switch.

### Task 3.2 — Season dropdown + fetch
- On entering `college`, GET `/api/college/seasons`, default to 2026.
- A `<select>` of seasons; on change, GET `/api/college/analyze?season=<s>` and store in
  `analysisData` (same state the other views use).

### Task 3.3 — Render results
- Add a `view === 'college'` branch in the main content area that renders the existing
  `<AnalysisResults/>` with the college `analysisData` — **no new viz components needed**
  (Scatter / Comparative Profile / Attribute Distribution all work off the shared shape).
- Anchor vs comp visual distinction in `PCAPlot.jsx`: style points where `is_anchor` differently
  (e.g. filled vs hollow, or a ring) and show `class`/`season`/`team` in the tooltip.

### Task 3.4 — URL state sync
- Extend the existing URL-param serialization to include `view=college` and `season=<s>` so
  college analyses are shareable deep links, consistent with the other views.

---

## Part 4 — Verification & wrap-up

- [ ] `python scripts/collect_college.py --season 2026` produces both parquet files.
- [ ] `/api/college/seasons` and `/api/college/analyze?season=2026` return valid payloads (check `/docs`).
- [ ] `/api/analyze` output is byte-for-byte equivalent after the Task 2.1 refactor (regression check).
- [ ] College tab loads, dropdown shows 2026, scatter renders with anchors distinguished from comps.
- [ ] Cameron Boozer (anchor) and his computed comps appear and cluster sensibly.
- [ ] Share link round-trips `view=college&season=2026`.
- [ ] `CLAUDE.md` updated: new endpoints, college data schema, and the collection command.

---

## Open decisions to confirm while implementing

1. **"Top" ranking metric** for the 50 anchors — BPM (idx 48) vs the site's default sort vs PRPG.
2. **Comp pool filters** — minimum games/minutes for a row to be eligible as a comp; whether to
   exclude a player's other seasons; whether to allow other 2026 players as comps.
3. **Similarity → score** transform for display.
4. **Anchors-only vs full set in PCA** — run PCA over (anchors + comps) [planned], or anchors only
   with comps overlaid. Planned approach includes everyone so the class-vs-comps spread is visible.
5. **Multi-season UX** — when 2027+ is added, single-season view only, or allow cross-season compare.
