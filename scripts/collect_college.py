#!/usr/bin/env python3
"""
collect_college.py  —  Fetch college player stats from barttorvik.com and
build the two committed parquet files used by /api/college/*.

Usage:
    python scripts/collect_college.py --season 2026

Outputs (both committed to backend/data/):
    college_<season>_players.parquet   – deduped player-seasons (anchors + comps)
    college_<season>_comps.parquet     – anchor → top-10 comp edges

Data source: barttorvik.com/getadvstats.php  (JSON endpoint, ungated with browser UA).
The player-comp page (playerstat.php?trid=...) is JS-gated; comps are therefore
computed in-house via nearest-neighbor in standardized advanced-stat space.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

# ── Paths ─────────────────────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).parent
REPO_ROOT = SCRIPT_DIR.parent
DATA_DIR = REPO_ROOT / "backend" / "data"
CACHE_DIR = SCRIPT_DIR / ".cache"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ── Barttorvik column map (verified 2026-06-21 against Cameron Boozer trid=134971) ──
# getadvstats.php returns a JSON array-of-arrays; each row has 67 elements.
#
# Confirmed indices:
COL = {
    "player":          0,
    "team":            1,
    "conf":            2,
    "games":           3,
    "min_pct":         4,   # % of team minutes played
    "ortg":            5,   # Offensive Rating (pts per 100 poss)
    "usg_pct":         6,   # Usage %
    "efg_pct":         7,   # Effective FG %
    "ts_pct":          8,   # True Shooting %
    "orb_pct":         9,   # Offensive Rebound %
    "drb_pct":         10,  # Defensive Rebound %
    "ast_pct":         11,  # Assist %
    "tov_pct":         12,  # Turnover %
    "ftm":             13,  # Free Throws Made (season total)
    "fta":             14,  # Free Throw Attempts
    "ft_pct":          15,  # FT%
    "fg2m":            16,  # 2-Point FGM (total)
    "fg2a":            17,  # 2-Point FGA (total)
    "fg2_pct":         18,  # 2P%
    "fg3m":            19,  # 3-Point FGM (total)
    "fg3a":            20,  # 3-Point FGA (total)
    "fg3_pct":         21,  # 3P%
    "blk_pct":         22,  # Block %
    "stl_pct":         23,  # Steal %
    "ft_rate":         24,  # FT Rate (FTA per FGA)
    "player_class":    25,  # Fr / So / Jr / Sr / Grad
    "height":          26,  # e.g. "6-9"
    "recruiting_rank": 27,  # 247 composite rank (0 = unranked → stored as NaN)
    "prpg":            28,  # PRPG! — Barttorvik's composite production rating per game
    # 29: raw production total (prpg * something); 30: unverified integer flag
    "season":          31,  # e.g. 2026 (the season year)
    "trid":            32,  # Barttorvik player id
    "hometown":        33,
    "pctile_rank":     34,  # Barttorvik national percentile rank (~0-100)
    # 35: unverified rate stat
    # 36-44: shot-location breakdown (at-rim and short-mid verified; see below)
    "rim_fgm":         36,  # At-rim FGM  (36+38 == fg2m ✓)
    "rim_fga":         37,  # At-rim FGA  (37+39 == fg2a ✓)
    "rim_fg_pct":      40,  # At-rim FG%  = rim_fgm/rim_fga ✓
    "smid_fgm":        38,  # Short-mid FGM
    "smid_fga":        39,  # Short-mid FGA
    "smid_fg_pct":     41,  # Short-mid FG%
    # 42-44: unknown third shot zone (values inconsistent with standard 3P totals)
    # 45: always None in 2026 data
    "adj_drtg_raw":    46,  # ~adjusted D-Rtg (raw value, not same as drtg below)
    "drtg":            47,  # Defensive Rating
    # 48-52: unverified composite/intermediate metrics (48 was mistakenly labeled bpm)
    "bpm":             53,  # Box Plus/Minus (verified: OBPM+DBPM == BPM ✓, matches barttorvik.com)
    "mpg":             54,  # Minutes per game (verified: 83.6% * 40 ≈ 33.4 for Boozer ✓)
    "obpm":            55,  # Offensive BPM (verified: 12.05 for Boozer ✓)
    "dbpm":            56,  # Defensive BPM (verified: 5.09 for Boozer ✓)
    "orb_pg":          57,  # Offensive rebounds per game (orb_pg+drb_pg==trb_pg ✓)
    "drb_pg":          58,  # Defensive rebounds per game
    "trb_pg":          59,  # Total rebounds per game ✓
    "ast_pg":          60,  # Assists per game ✓
    "stl_pg":          61,  # Steals per game ✓
    "blk_pg":          62,  # Blocks per game ✓
    "pts_pg":          63,  # Points per game (verified == ftm+2*fg2m+3*fg3m)/games ✓)
    "position_label":  64,  # e.g. "Stretch 4", "Wing F", "Pure PG"
    # 65: unverified float (value rank?)
    "birthdate":       66,  # ISO date string "YYYY-MM-DD"
}

# Reverse map: index → name (for building DataFrames from raw arrays)
IDX_TO_COL = {v: k for k, v in COL.items()}

# ── PCA / Comp feature set ─────────────────────────────────────────────────────
# These are the stats used both for nearest-neighbor comp calculation and for
# the /api/college/analyze PCA. All are per-possession or rate stats so they're
# scale-invariant and comparable across eras.
COMP_FEATURES = [
    "ortg", "drtg", "usg_pct", "efg_pct", "ts_pct",
    "orb_pct", "drb_pct", "ast_pct", "tov_pct",
    "blk_pct", "stl_pct", "ft_pct", "fg3_pct", "ft_rate",
    "bpm", "obpm", "dbpm",
]

# ── HTTP helpers ───────────────────────────────────────────────────────────────
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/html, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://barttorvik.com/",
}

BASE_URL = "https://barttorvik.com/getadvstats.php"


def fetch_raw(url: str, cache_path: Path, force: bool = False) -> list:
    """Fetch JSON array from barttorvik, using a local cache to avoid re-downloads."""
    if cache_path.exists() and not force:
        print(f"  [cache] {cache_path.name}")
        return json.loads(cache_path.read_text())

    print(f"  [fetch] {url}")
    with httpx.Client(headers=HEADERS, timeout=120, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        data = resp.json()

    cache_path.write_text(json.dumps(data))
    print(f"  [saved] {cache_path.name} ({len(data)} rows)")
    return data


def raw_to_df(rows: list) -> pd.DataFrame:
    """Convert raw array-of-arrays into a named DataFrame."""
    records = []
    for row in rows:
        rec = {name: row[idx] for idx, name in IDX_TO_COL.items() if idx < len(row)}
        records.append(rec)
    df = pd.DataFrame(records)

    # Coerce numeric columns
    num_cols = [
        c for c in df.columns
        if c not in ("player", "team", "conf", "player_class", "height",
                     "position_label", "hometown", "birthdate")
    ]
    for c in num_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    # recruiting_rank: 0 usually means unranked → NaN
    if "recruiting_rank" in df.columns:
        df["recruiting_rank"] = df["recruiting_rank"].replace(0, np.nan)

    # Derive tov_pg from tov_pct formula: tov_pct = 100*TOV / (FGA + 0.44*FTA + TOV)
    # → TOV = tov_pct*(FGA+0.44*FTA) / (100-tov_pct), then /games
    if {"tov_pct", "fg2a", "fg3a", "fta", "games"}.issubset(df.columns):
        fga = df["fg2a"] + df["fg3a"]
        denominator = (100 - df["tov_pct"]).replace(0, np.nan)
        tov_total = df["tov_pct"] * (fga + 0.44 * df["fta"]) / denominator
        df["tov_pg"] = tov_total / df["games"].replace(0, np.nan)

    return df


# ── Data fetching ──────────────────────────────────────────────────────────────
SEASON_WINDOWS = {
    # season_year: (start_YYYYMMDD, end_YYYYMMDD)
    2026: ("20251101", "20260501"),
    2025: ("20241101", "20250501"),
    2024: ("20231101", "20240501"),
}


def season_window(year: int) -> tuple[str, str]:
    if year in SEASON_WINDOWS:
        return SEASON_WINDOWS[year]
    # Generic fallback
    return (f"{year-1}1101", f"{year}0501")


def fetch_season(year: int, force: bool = False) -> pd.DataFrame:
    start, end = season_window(year)
    url = f"{BASE_URL}?year={year}&start={start}&end={end}"
    cache_path = CACHE_DIR / f"raw_{year}.json"
    rows = fetch_raw(url, cache_path, force=force)
    df = raw_to_df(rows)
    df = df[df["season"] == year].copy()
    print(f"  Season {year}: {len(df)} players")
    return df


def fetch_all_years(force: bool = False) -> pd.DataFrame:
    """Fetch every historical player-season (~35 MB). Used as the comp pool."""
    # Use current season dates as a proxy; barttorvik's year=all ignores dates
    # but requires them syntactically.
    url = f"{BASE_URL}?year=all&start=20001101&end=20260601"
    cache_path = CACHE_DIR / "raw_all.json"
    rows = fetch_raw(url, cache_path, force=force)
    df = raw_to_df(rows)
    print(f"  Historical pool: {len(df)} player-seasons, {df['season'].nunique()} unique seasons")
    return df


# ── Top-N anchor selection ─────────────────────────────────────────────────────
TOP_N = 50
MIN_GAMES_ANCHOR = 20   # must have played this many games to be an anchor
MIN_MIN_PCT = 15.0      # must play ≥15% of team minutes to be an anchor
MIN_BPM_ANCHOR = 3.0    # BPM floor using the true BPM (col 53, ~3× the old wrong col 48).
                         # Filters out low-production players whose pctile_rank is
                         # inflated by recruiting hype alone.

# Players to always include as anchors regardless of pctile_rank ranking.
# Useful for notable players penalized by pctile (e.g. Karaban's pctile=81
# despite BPM=4.63, or Wagler's pctile=52 despite BPM=4.23).
PINNED_ANCHORS: dict[int, list[str]] = {
    2026: [
        "Otega Oweh",
        "Morez Johnson Jr.",
        "Alex Karaban",
        "Allen Graves",
        "Keaton Wagler",
        "Yaxel Lendeborg",
        "Dailyn Swain",
        "Ebuka Okorie",
        "Labaron Philon",
    ],
}


def select_anchors(df: pd.DataFrame, n: int = TOP_N, season: int = None) -> pd.DataFrame:
    """Return the top-N players ranked by Barttorvik's pctile_rank (their own
    composite rating), plus any season-specific pinned anchors.  A minimum BPM
    floor filters out players whose pctile is driven purely by draft hype rather
    than on-court production."""
    eligible = df[
        (df["games"] >= MIN_GAMES_ANCHOR) &
        (df["min_pct"] >= MIN_MIN_PCT) &
        df["pctile_rank"].notna() &
        (df["bpm"] >= MIN_BPM_ANCHOR)
    ].copy()
    anchors = eligible.nlargest(n, "pctile_rank").copy()

    # Add pinned players not already in the top-N
    pinned_names = PINNED_ANCHORS.get(season, [])
    if pinned_names:
        already = set(anchors["player"])
        extras = df[df["player"].isin(pinned_names) & ~df["player"].isin(already)].copy()
        if not extras.empty:
            anchors = pd.concat([anchors, extras], ignore_index=True)
            print(f"  Pinned additions: {list(extras['player'])}")

    anchors["is_anchor"] = True
    print(f"  Anchors selected: {len(anchors)} (top-{n} pctile + {len(anchors)-min(n,len(eligible))} pinned)")
    return anchors


# ── Nearest-neighbor comps ─────────────────────────────────────────────────────
TOP_COMPS = 10
MIN_GAMES_COMP = 15       # minimum games to be eligible as a comp
MIN_MIN_PCT_COMP = 15.0   # minimum min% for comp eligibility


def compute_comps(
    anchors: pd.DataFrame,
    pool: pd.DataFrame,
    cohort_season: int,
    n_comps: int = TOP_COMPS,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    For each anchor, find the top-N most similar players in the historical pool.

    Returns:
        players_df  – deduped union of anchors + comp player-seasons
        comps_df    – anchor → comp edge table
    """
    # Filter pool: exclude sparse rows and require all COMP_FEATURES present
    feat_present = [f for f in COMP_FEATURES if f in pool.columns]
    eligible_pool = pool[
        (pool["games"] >= MIN_GAMES_COMP) &
        (pool["min_pct"] >= MIN_MIN_PCT_COMP) &
        pool[feat_present].notna().all(axis=1)
    ].copy()
    print(f"  Comp pool eligible: {len(eligible_pool)} player-seasons")

    # Ensure anchors are also in feat_present
    anchor_feat = anchors[feat_present].fillna(0)

    # Fit scaler on the full eligible pool (cross-era calibration)
    pool_feat = eligible_pool[feat_present].fillna(0)
    scaler = StandardScaler()
    pool_scaled = scaler.fit_transform(pool_feat)
    anchor_scaled = scaler.transform(anchor_feat)

    comp_rows = []
    comp_player_trids = set()

    for i, (_, anchor) in enumerate(anchors.iterrows()):
        a_vec = anchor_scaled[i]
        anchor_trid = int(anchor["trid"])
        anchor_name = anchor["player"]

        # Euclidean distance to all pool rows
        dists = np.linalg.norm(pool_scaled - a_vec, axis=1)

        # Index into eligible_pool
        eligible_pool_reset = eligible_pool.reset_index(drop=True)
        dist_series = pd.Series(dists, index=eligible_pool_reset.index)

        # Exclude the anchor's own row(s) — same trid, any season
        same_player_mask = eligible_pool_reset["trid"] == anchor_trid
        dist_series = dist_series[~same_player_mask]

        nearest_idx = dist_series.nsmallest(n_comps).index
        nearest_rows = eligible_pool_reset.loc[nearest_idx]
        distances = dist_series.loc[nearest_idx].values

        # Convert distance → similarity score (0-100)
        # Use percentile-based: 0th distance (identical) = 100, larger = lower
        max_ref_dist = dist_series.quantile(0.99)
        similarities = np.clip(100 * (1 - distances / (max_ref_dist + 1e-9)), 0, 100)

        for rank, (comp_idx, comp_row) in enumerate(nearest_rows.iterrows(), start=1):
            comp_rows.append({
                "cohort_season": cohort_season,
                "anchor_trid": anchor_trid,
                "anchor_name": anchor_name,
                "neighbor_trid": int(comp_row["trid"]),
                "neighbor_name": comp_row["player"],
                "neighbor_season": int(comp_row["season"]) if pd.notna(comp_row["season"]) else None,
                "neighbor_team": comp_row.get("team", ""),
                "rank": rank,
                "similarity": round(float(similarities[rank - 1]), 1),
            })
            comp_player_trids.add((int(comp_row["trid"]), int(comp_row["season"]) if pd.notna(comp_row["season"]) else 0))

    comps_df = pd.DataFrame(comp_rows)

    # Build the players table: anchors union unique comp player-seasons
    anchor_keys = set(zip(anchors["trid"].astype(int), anchors["season"].astype(int)))
    comp_rows_pool = eligible_pool_reset if 'eligible_pool_reset' in dir() else eligible_pool.reset_index(drop=True)

    comp_players = eligible_pool.reset_index(drop=True)
    comp_players_filtered = comp_players[
        comp_players.apply(
            lambda r: (int(r["trid"]), int(r["season"]) if pd.notna(r["season"]) else 0)
                      in comp_player_trids,
            axis=1
        )
    ].copy()
    comp_players_filtered["is_anchor"] = False

    # Union
    anchors_copy = anchors.copy()
    all_players = pd.concat([anchors_copy, comp_players_filtered], ignore_index=True)
    # Deduplicate: if a comp player also happens to be an anchor, keep is_anchor=True
    all_players = all_players.sort_values("is_anchor", ascending=False).drop_duplicates(
        subset=["trid", "season"]
    )

    print(f"  Total unique player-seasons: {len(all_players)} "
          f"({len(anchors)} anchors + {len(all_players)-len(anchors)} comp-only)")

    return all_players, comps_df


# ── Output schema ──────────────────────────────────────────────────────────────
PLAYERS_KEEP_COLS = [
    "player", "trid", "season", "team", "conf", "player_class", "height",
    "position_label", "birthdate", "hometown", "recruiting_rank",
    "is_anchor", "games", "min_pct",
    # Per-game counting stats (verified against raw totals)
    "pts_pg", "trb_pg", "orb_pg", "drb_pg", "ast_pg",
    "stl_pg", "blk_pg", "tov_pg", "mpg",
    # Advanced / rate stats
    "ortg", "drtg", "usg_pct", "efg_pct", "ts_pct",
    "orb_pct", "drb_pct", "ast_pct", "tov_pct",
    "blk_pct", "stl_pct", "ft_pct", "fg2_pct", "fg3_pct", "ft_rate",
    "bpm", "obpm", "dbpm", "prpg",
    # Raw shooting counts (kept for any future derived stats)
    "ftm", "fta", "fg2m", "fg2a", "fg3m", "fg3a",
    "rim_fgm", "rim_fga", "rim_fg_pct",
    "smid_fgm", "smid_fga", "smid_fg_pct",
    "pctile_rank",
]


def write_outputs(season: int, players: pd.DataFrame, comps: pd.DataFrame):
    # Keep only defined columns that actually exist
    p_cols = [c for c in PLAYERS_KEEP_COLS if c in players.columns]
    players_out = players[p_cols].copy()

    players_path = DATA_DIR / f"college_{season}_players.parquet"
    comps_path = DATA_DIR / f"college_{season}_comps.parquet"

    players_out.to_parquet(players_path, index=False)
    comps.to_parquet(comps_path, index=False)

    print(f"\n  Wrote {players_path}  ({len(players_out)} rows)")
    print(f"  Wrote {comps_path}  ({len(comps)} rows)")

    # Quick sanity summary
    n_anchors = players_out["is_anchor"].sum()
    print(f"\n  Summary:")
    print(f"    Anchors      : {n_anchors}")
    print(f"    Comp-only    : {len(players_out) - n_anchors}")
    print(f"    Comp edges   : {len(comps)}")
    print(f"\n  Top 5 anchors by BPM:")
    top5 = players_out[players_out["is_anchor"]].nlargest(5, "bpm")[
        ["player", "team", "games", "bpm", "ortg", "usg_pct"]
    ]
    print(top5.to_string(index=False))


# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Collect college player data from barttorvik.com")
    parser.add_argument("--season", type=int, default=2026, help="Season year (e.g. 2026)")
    parser.add_argument("--force", action="store_true", help="Ignore cached JSON files and re-fetch")
    parser.add_argument("--top-n", type=int, default=TOP_N, help="Number of top players to use as anchors")
    parser.add_argument("--comps", type=int, default=TOP_COMPS, help="Number of similar players per anchor")
    args = parser.parse_args()

    print(f"\n=== College Data Collector: season={args.season} top-N={args.top_n} comps={args.comps} ===\n")

    print(f"[1/4] Fetching {args.season} season leaderboard...")
    season_df = fetch_season(args.season, force=args.force)

    print(f"\n[2/4] Selecting top {args.top_n} anchors...")
    anchors = select_anchors(season_df, n=args.top_n, season=args.season)

    print(f"\n[3/4] Fetching historical pool (all years)...")
    pool_df = fetch_all_years(force=args.force)

    print(f"\n[4/4] Computing nearest-neighbor comps ({args.comps} per anchor)...")
    players_df, comps_df = compute_comps(anchors, pool_df, args.season, n_comps=args.comps)

    print(f"\n[5/5] Writing parquet outputs to backend/data/...")
    write_outputs(args.season, players_df, comps_df)

    print("\nDone.")


if __name__ == "__main__":
    main()
