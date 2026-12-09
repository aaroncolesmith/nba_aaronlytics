import pandas as pd
import pyarrow.parquet as pq
import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
from sklearn.cluster import KMeans
import asyncio
import httpx
import os
import json
import logging
from datetime import datetime, timedelta
import time
import tempfile
from typing import Annotated, List, Optional
from pydantic import BaseModel, Field

# AI Module Imports
from ai.client import AIClient
from ai.settings import load_settings, save_settings, get_ai_client_config, on_cloud_run
from ai.prompts import ANALYSIS_SYSTEM_PROMPT, get_interpretation_prompt
from ai.query_log import append_entry, read_entries, get_summary as get_log_summary
from security import require_admin, rate_limit_llm, rate_limit_log_writes, ADMIN_TOKEN_HEADER

# Global cache for processed data
_BOX_SCORES_CACHE = {
    'df': None,
    'players': None,
    'key': None,
    'timestamp': 0
}

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

app = FastAPI(title="NBA Aaronlytics API")

# CORS: production serves the frontend from this same origin, and the Vite dev server proxies
# /api, so cross-origin access is only needed when hitting the API directly from the dev server.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", ADMIN_TOKEN_HEADER],
)

# API Routes defined below...
# ... (existing API routes)

GAMES_URL = "https://raw.githubusercontent.com/aaroncolesmith/nba_aaronlytics/data/nba_games.parquet"
BOX_SCORES_URL = "https://raw.githubusercontent.com/aaroncolesmith/nba_aaronlytics/data/nba_box_scores.parquet"

# Use system temp directory for caching (compatible with Cloud Run / Serverless)
CACHE_DIR = os.path.join(tempfile.gettempdir(), "nba_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

# Master list of available numeric stats for the configuration UI
MASTER_STATS_LIST = [
    'pts', 'ast', 'trb', 'stl', 'blk', 'tov', 'pf', 'gmsc', 'plus_minus', 'bpm',
    'ts_pct', 'usg_pct', 'fg_pct', 'fg3_pct', 'ft_pct', 'darko_lite',
    'ortg', 'drtg', 'ast_pct', 'trb_pct', 'stl_pct', 'blk_pct', 'tov_pct',
    'all_stat', 'missed_shots', 'ast_to_tov',
    # New advanced stats
    'stocks', 'net_rtg', 'pts_per_shot', 'ft_rate', 'fg3a_rate', 'efg_pct', 'floor_pct',
    # Wins & Value stats
    'wins', 'win_pct', 'impact_share',
    # On/Off impact
    'on_net_rtg', 'off_net_rtg', 'on_off_diff', 'pm_games_tracked',
    # Consistency
    'pts_cv',
    # Home/Away split
    'pts_home', 'pts_away', 'home_away_diff',
    # Rest / back-to-back split
    'pts_b2b', 'pts_rest', 'b2b_dropoff',
    # Opponent-strength split
    'pts_vs_strong_def', 'pts_vs_weak_def', 'opp_strength_diff',
    # Win Shares
    'off_win_shares', 'def_win_shares', 'win_shares'
]

# Comprehensive stat definitions with formulas (sourced from Basketball Reference)
STAT_DEFINITIONS = {
    # Counting Stats
    'pts': {'name': 'Points', 'formula': 'Total points scored', 'description': 'Points scored by the player'},
    'ast': {'name': 'Assists', 'formula': 'Total assists', 'description': 'Passes that directly lead to a made basket'},
    'trb': {'name': 'Total Rebounds', 'formula': 'ORB + DRB', 'description': 'Offensive and defensive rebounds combined'},
    'stl': {'name': 'Steals', 'formula': 'Total steals', 'description': 'Taking the ball from an opponent'},
    'blk': {'name': 'Blocks', 'formula': 'Total blocks', 'description': 'Deflecting an opponent\'s shot attempt'},
    'tov': {'name': 'Turnovers', 'formula': 'Total turnovers', 'description': 'Losing possession of the ball to the other team'},
    'pf': {'name': 'Personal Fouls', 'formula': 'Total personal fouls', 'description': 'Fouls committed by the player'},
    'plus_minus': {'name': 'Plus/Minus', 'formula': 'Team PTS - Opp PTS while on floor', 'description': 'Point differential when player is on the court'},
    'mp': {'name': 'Minutes Played', 'formula': 'Total minutes', 'description': 'Time spent on the court'},
    'all_stat': {'name': 'All-Around Stat', 'formula': 'PTS + TRB + AST', 'description': 'Combined points, rebounds, and assists'},
    'missed_shots': {'name': 'Missed Shots', 'formula': '(FGA - FG) + (FTA - FT)', 'description': 'Combined missed field goals and free throws'},
    
    # Shooting Percentages
    'fg_pct': {'name': 'Field Goal %', 'formula': 'FG / FGA', 'description': 'Percentage of field goal attempts made'},
    'fg3_pct': {'name': '3-Point %', 'formula': '3P / 3PA', 'description': 'Percentage of 3-point attempts made'},
    'ft_pct': {'name': 'Free Throw %', 'formula': 'FT / FTA', 'description': 'Percentage of free throw attempts made'},
    'ts_pct': {'name': 'True Shooting %', 'formula': 'PTS / (2 × TSA) where TSA = FGA + 0.44 × FTA', 'description': 'Shooting efficiency accounting for FGs, 3PTs, and FTs. League avg ~57%'},
    'efg_pct': {'name': 'Effective FG %', 'formula': '(FG + 0.5 × 3P) / FGA', 'description': 'Field goal % adjusted for 3-pointers being worth more'},
    
    # Usage & Rate Stats
    'usg_pct': {'name': 'Usage %', 'formula': '100 × ((FGA + 0.44 × FTA + TOV) × (Tm MP / 5)) / (MP × (Tm FGA + 0.44 × Tm FTA + Tm TOV))', 'description': 'Estimate of % of team plays used by player while on floor. 20% is average'},
    'ast_pct': {'name': 'Assist %', 'formula': '100 × AST / (((MP / (Tm MP / 5)) × Tm FG) - FG)', 'description': 'Estimate of % of teammate FGs assisted by player while on floor'},
    'trb_pct': {'name': 'Rebound %', 'formula': '100 × (TRB × (Tm MP / 5)) / (MP × (Tm TRB + Opp TRB))', 'description': 'Estimate of % of available rebounds grabbed while on floor'},
    'stl_pct': {'name': 'Steal %', 'formula': '100 × (STL × (Tm MP / 5)) / (MP × Opp Poss)', 'description': 'Estimate of % of opponent possessions ending in a steal by player'},
    'blk_pct': {'name': 'Block %', 'formula': '100 × (BLK × (Tm MP / 5)) / (MP × (Opp FGA - Opp 3PA))', 'description': 'Estimate of % of opponent 2PT attempts blocked while on floor'},
    'tov_pct': {'name': 'Turnover %', 'formula': '100 × TOV / (FGA + 0.44 × FTA + TOV)', 'description': 'Estimate of turnovers per 100 plays. Lower is better'},
    
    # Advanced Metrics
    'gmsc': {'name': 'Game Score', 'formula': 'PTS + 0.4×FG - 0.7×FGA - 0.4×(FTA-FT) + 0.7×ORB + 0.3×DRB + STL + 0.7×AST + 0.7×BLK - 0.4×PF - TOV', 'description': 'John Hollinger\'s single-game productivity measure. 10 is average, 40+ is outstanding'},
    'bpm': {'name': 'Box Plus/Minus', 'formula': 'Box score estimate of points per 100 possessions vs league average', 'description': 'Points contributed above league-average player per 100 possessions. 0 is average'},
    'ortg': {'name': 'Offensive Rating', 'formula': 'Points produced per 100 possessions', 'description': 'Individual offensive efficiency. League avg ~110'},
    'drtg': {'name': 'Defensive Rating', 'formula': 'Points allowed per 100 possessions', 'description': 'Individual defensive efficiency. Lower is better. League avg ~110'},
    'darko_lite': {'name': 'DARKO Lite', 'formula': 'Weighted combo: 0.25×BPM + 0.20×NetRtg + 0.15×USG + 0.15×TS + 0.10×AST% + 0.10×TRB% + 0.05×STL% + 0.05×BLK% - 0.05×TOV%', 'description': 'Simplified all-in-one impact metric combining key advanced stats'},
    
    # New Advanced Stats
    'ast_to_tov': {'name': 'Assist/Turnover Ratio', 'formula': 'AST / TOV (if TOV=0, equals AST)', 'description': 'Ball security metric. Higher is better. Elite playmakers are 3.0+'},
    'stocks': {'name': 'Stocks', 'formula': 'STL + BLK', 'description': 'Combined steals and blocks - quick defensive impact measure'},
    'net_rtg': {'name': 'Net Rating', 'formula': 'ORTG - DRTG', 'description': 'Point differential per 100 possessions. Positive means net positive impact'},
    'pts_per_shot': {'name': 'Points Per Shot', 'formula': 'PTS / FGA', 'description': 'Scoring efficiency per field goal attempt. Higher is better'},
    'ft_rate': {'name': 'Free Throw Rate', 'formula': 'FTA / FGA', 'description': 'Ability to get to the free throw line. Higher means more FT attempts per shot'},
    'fg3a_rate': {'name': '3PT Attempt Rate', 'formula': '3PA / FGA', 'description': 'Percentage of shots that are 3-pointers. Identifies play style'},
    'floor_pct': {'name': 'Floor %', 'formula': '(FG + FT×0.44) / (FGA + TOV + 0.44×FTA)', 'description': 'Approximate % of possessions used that result in points'},
    
    # Wins & Team Value
    'wins': {'name': 'Team Wins', 'formula': 'Total games won while player active', 'description': 'Number of games where the player\'s team won'},
    'win_pct': {'name': 'Win %', 'formula': 'Wins / Games Played', 'description': 'The percentage of games played that resulted in a team win'},
    'impact_share': {'name': 'Impact Share', 'formula': '(PTS + TRB + AST + STL + BLK) / (Tm PTS + Tm TRB + Tm AST + Tm STL + Tm BLK)', 'description': 'The percentage of collective team counting stats produced by this player. Measures overall workload and contribution relative to teammates.'},

    # On/Off Impact
    'on_net_rtg': {'name': 'On-Court Net Rating', 'formula': '(Team point differential while player is on the floor / minutes on floor) × 48', 'description': "Team's net point differential per 48 minutes while this player is on the court. Null if box-score +/- wasn't tracked for any game in range (common before ~1996-97)"},
    'off_net_rtg': {'name': 'Off-Court Net Rating', 'formula': '(Team point differential while player is off the floor / minutes off floor) × 48', 'description': "Team's net point differential per 48 minutes while this player is on the bench. Null if box-score +/- wasn't tracked for any game in range (common before ~1996-97)"},
    'on_off_diff': {'name': 'On/Off Net Rating', 'formula': 'On-Court Net Rating − Off-Court Net Rating', 'description': 'How much better (positive) or worse (negative) the team performs with this player on the court vs. off it. Null if box-score +/- wasn\'t tracked for any game in range (common before ~1996-97)'},
    'pm_games_tracked': {'name': '+/- Games Tracked', 'formula': 'Count of games in range with real box-score +/- data', 'description': 'How many of this player\'s games actually have +/- data. On/Off Net Rating is only computed from these games, and is null when this is 0'},

    # Consistency
    'pts_cv': {'name': 'Scoring Volatility %', 'formula': '(Standard deviation of points ÷ average points per game) × 100', 'description': 'How much a player\'s scoring swings relative to their own average, as a %. Lower means more consistent; higher means streakier — comparable across players regardless of scoring level'},

    # Home/Away Split
    'pts_home': {'name': 'Points (Home)', 'formula': 'Average points in home games', 'description': 'Average scoring in games played at home'},
    'pts_away': {'name': 'Points (Away)', 'formula': 'Average points in road games', 'description': 'Average scoring in games played on the road'},
    'home_away_diff': {'name': 'Home/Away Split', 'formula': 'Home PPG − Away PPG', 'description': 'Positive means the player scores more at home; negative means more on the road'},

    # Rest / Back-to-Back Split
    'pts_b2b': {'name': 'Points (Back-to-Back)', 'formula': 'Average points on the 2nd night of a back-to-back', 'description': 'Average scoring playing on zero days rest'},
    'pts_rest': {'name': 'Points (Rested)', 'formula': 'Average points with 1+ days rest', 'description': 'Average scoring with at least one day of rest beforehand'},
    'b2b_dropoff': {'name': 'Back-to-Back Dropoff', 'formula': 'Rested PPG − Back-to-Back PPG', 'description': 'How much scoring falls off on zero days rest. Positive means fatigue hurts this player; near zero or negative means they hold up fine'},

    # Opponent-Strength Split
    'pts_vs_strong_def': {'name': 'Points vs. Strong Defense', 'formula': 'Average points vs. opponents allowing fewer points than the season median', 'description': 'Average scoring against tougher, below-median-scoring-allowed defenses'},
    'pts_vs_weak_def': {'name': 'Points vs. Weak Defense', 'formula': 'Average points vs. opponents allowing more points than the season median', 'description': 'Average scoring against weaker, above-median-scoring-allowed defenses'},
    'opp_strength_diff': {'name': 'Opponent-Strength Split', 'formula': 'PPG vs. weak defenses − PPG vs. strong defenses', 'description': 'How much scoring inflates against weaker competition. A large positive value flags stats padded against bad defenses'},

    # Win Shares (Dean Oliver methodology, reimplemented and validated against real
    # historical season totals — see scripts/collect_nba.py for the full derivation)
    'off_win_shares': {'name': 'Offensive Win Shares', 'formula': '(Points Produced − 92% of league-average scoring efficiency) ÷ marginal points per win', 'description': "Estimated wins credited to a player's offense: their own scoring plus assist and offensive-rebound credit, valued relative to a replacement-level baseline"},
    'def_win_shares': {'name': 'Defensive Win Shares', 'formula': '(108% of league-average points allowed − estimated points allowed) ÷ marginal points per win', 'description': "Estimated wins credited to a player's defense, from steals/blocks/defensive rebounding context valued relative to a replacement-level baseline. Less precise than Offensive Win Shares — treat as directional"},
    'win_shares': {'name': 'Win Shares', 'formula': 'Offensive Win Shares + Defensive Win Shares', 'description': "Estimated total wins a player is individually responsible for, based on box score production. Validated against LeBron James's real 2012-13 season (22.1 real vs. 21.96 computed)"},
}

# How often to ask GitHub whether a cached data file has changed. The check is a
# conditional GET (If-None-Match with the file's ETag): GitHub answers 304 with no body
# when nothing changed, so it's cheap, and the ~100MB box-score file is only
# re-downloaded when the `data` branch actually has new data. raw.githubusercontent.com
# itself caches for 5 minutes, so checking much more often than this wouldn't help.
DATA_FRESHNESS_CHECK_SECONDS = 15 * 60
_LAST_FRESHNESS_CHECK = {}  # filename -> time.time() of the last check
_DOWNLOAD_LOCKS = {}  # filename -> asyncio.Lock, so concurrent requests share one download


async def download_file(url: str, filename: str):
    target_path = os.path.join(CACHE_DIR, filename)
    etag_path = target_path + ".etag"

    def recently_checked():
        return (os.path.exists(target_path) and
                time.time() - _LAST_FRESHNESS_CHECK.get(filename, 0) < DATA_FRESHNESS_CHECK_SECONDS)

    if recently_checked():
        return target_path

    lock = _DOWNLOAD_LOCKS.setdefault(filename, asyncio.Lock())
    async with lock:
        if recently_checked():  # another request finished the check while we waited
            return target_path

        headers = {}
        if os.path.exists(target_path) and os.path.exists(etag_path):
            with open(etag_path) as f:
                headers["If-None-Match"] = f.read().strip()

        try:
            async with httpx.AsyncClient(timeout=300) as client:
                response = await client.get(url, headers=headers, follow_redirects=True)
        except httpx.HTTPError as e:
            if os.path.exists(target_path):
                logger.warning(f"Freshness check for {filename} failed ({e}); using cached copy")
                _LAST_FRESHNESS_CHECK[filename] = time.time()
                return target_path
            raise HTTPException(status_code=500, detail=f"Failed to download data from {url}")

        if response.status_code == 304:
            _LAST_FRESHNESS_CHECK[filename] = time.time()
            return target_path

        if response.status_code == 200:
            # Write to a temp file and swap it in, so a reader never sees a partial file.
            tmp_path = target_path + ".tmp"
            with open(tmp_path, "wb") as f:
                f.write(response.content)
            os.replace(tmp_path, target_path)
            etag = response.headers.get("etag")
            if etag:
                with open(etag_path, "w") as f:
                    f.write(etag)
            elif os.path.exists(etag_path):
                os.remove(etag_path)
            _LAST_FRESHNESS_CHECK[filename] = time.time()
            logger.info(f"Downloaded fresh {filename} ({len(response.content) / 1e6:.1f} MB)")
            return target_path

        if os.path.exists(target_path):
            logger.warning(f"Freshness check for {filename} returned {response.status_code}; using cached copy")
            _LAST_FRESHNESS_CHECK[filename] = time.time()
            return target_path
        raise HTTPException(status_code=500, detail=f"Failed to download data from {url}")

# Global Team Name Mapping
TEAM_MAPPING = {
    'ATL': 'Hawks', 'BOS': 'Celtics', 'BKN': 'Nets', 'BRK': 'Nets', 'CHA': 'Hornets', 'CHO': 'Hornets',
    'CHI': 'Bulls', 'CLE': 'Cavaliers', 'DAL': 'Mavericks', 'DEN': 'Nuggets',
    'DET': 'Pistons', 'GSW': 'Warriors', 'HOU': 'Rockets', 'IND': 'Pacers',
    'LAC': 'Clippers', 'LAL': 'Lakers', 'MEM': 'Grizzlies', 'MIA': 'Heat',
    'MIL': 'Bucks', 'MIN': 'Timberwolves', 'NOP': 'Pelicans', 'NYK': 'Knicks',
    'OKC': 'Thunder', 'ORL': 'Magic', 'PHI': '76ers', 'PHX': 'Suns', 'PHO': 'Suns',
    'POR': 'Trail Blazers', 'SAC': 'Kings', 'SAS': 'Spurs', 'TOR': 'Raptors',
    'UTA': 'Jazz', 'WAS': 'Wizards'
}

# In-memory copies of the processed data. Each is rebuilt only when download_file() has
# replaced the parquet on disk, so normal requests never re-read or re-merge anything.
# These frames are shared across requests (and threads): treat them as read-only, and
# copy before adding or changing columns.
_GAMES_CACHE = {'df': None, 'file_mtime': None}
# Locks so concurrent requests share one rebuild. Created on first use, inside the running
# event loop: on Python 3.9 an asyncio.Lock binds to the loop current at construction, and one
# made at import time belongs to a different loop than uvicorn's.
_PROCESS_LOCKS = {}


def _process_lock(name: str) -> asyncio.Lock:
    return _PROCESS_LOCKS.setdefault(name, asyncio.Lock())


def _process_games(path: str) -> pd.DataFrame:
    df = pd.read_parquet(path)
    # Apply team mapping to games data
    if 'home_team' in df.columns:
        df['home_team'] = df['home_team'].replace(TEAM_MAPPING)
    if 'visitor_team' in df.columns:
        df['visitor_team'] = df['visitor_team'].replace(TEAM_MAPPING)
    df['date'] = pd.to_datetime(df['date'])
    # A few games appear twice (rescraped with a corrected score); keep the latest row.
    df = df.drop_duplicates('game_id', keep='last').reset_index(drop=True)
    return df


async def load_games_df():
    path = await download_file(GAMES_URL, "nba_games.parquet")
    file_mtime = os.path.getmtime(path)
    if _GAMES_CACHE['df'] is not None and _GAMES_CACHE['file_mtime'] == file_mtime:
        return _GAMES_CACHE['df']
    async with _process_lock('games'):
        if _GAMES_CACHE['df'] is None or _GAMES_CACHE['file_mtime'] != file_mtime:
            df = await asyncio.to_thread(_process_games, path)
            _GAMES_CACHE.update(df=df, file_mtime=file_mtime)
    return _GAMES_CACHE['df']


def _process_box_scores(path: str, games_df: pd.DataFrame) -> dict:
    start_time = time.time()
    logger.info("Starting load_box_scores_df processing...")

    # Memory matters here: the full file is ~1.4M rows x ~75 columns and Cloud Run instances
    # have 4 GiB, including the in-memory /tmp holding the parquet. So filter and sort in Arrow
    # (cheaper than pandas object columns), then convert with self_destruct so Arrow's buffers
    # are freed as the DataFrame is built, and avoid further whole-frame copies below.
    table = pq.read_table(path, filters=[('mp', '>', 0)])
    table = table.sort_by([('player', 'ascending'), ('date', 'ascending')])  # stable
    df = table.to_pandas(self_destruct=True, split_blocks=True)
    del table

    # Apply Team Name Mapping
    if 'team' in df.columns:
        df['team'] = df['team'].replace(TEAM_MAPPING)
    
    # Standardize common BBRef name variations
    col_map = {
        '+/-': 'plus_minus',
        '3p': 'fg3m',
        '3pa': 'fg3a',
        '3p_pct': 'fg3_pct',
        'fg_pct': 'fg_pct',
        'ft_pct': 'ft_pct'
    }
    df.rename(columns=col_map, inplace=True)
    
    # Process numeric columns and clean plus_minus
    num_cols = MASTER_STATS_LIST + ['mp', 'fga', 'fg', 'fta', 'ft', 'fg3a', 'fg3m']
    for col in num_cols:
        if col in df.columns:
            if col == 'plus_minus':
                # Box-score +/- wasn't tracked league-wide until the mid-90s (e.g. zero
                # coverage for Michael Jordan's 1990-93 and 1995 seasons), so missing values
                # must be tracked as missing rather than defaulted to 0 - defaulting to 0
                # would silently claim "team was exactly even" for untracked minutes and
                # corrupt the on/off net rating below (see has_plus_minus usage).
                cleaned = df[col].astype(str).str.replace('+', '', regex=False)
                numeric = pd.to_numeric(cleaned, errors='coerce')
                df['has_plus_minus'] = numeric.notna()
                df[col] = numeric.fillna(0)
            else:
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
    
    # Wins, on/off net-rating components, home/away & rest & opponent-strength splits,
    # impact share, DARKO Lite, and the other per-game advanced stats used above are now
    # precomputed in nba_box_scores.parquet by scripts/collect_nba.py (they're pure
    # functions of a game's own box score + result, so there's no need to recompute them
    # on every load) — they arrive already on `df` under the same column names used
    # throughout this file (on_court_mp, pts_home, impact_share, darko_lite, etc.).

    # Game-level fields the endpoints filter and group on, joined once here rather than on
    # every request. The box scores carry their own game date; season comes from the games
    # table, already one row per game_id (see _process_games), so the join can't duplicate rows.
    df['season'] = df['game_id'].map(games_df.set_index('game_id')['season'])
    df['date'] = pd.to_datetime(df['date'])
    df['year'] = df['date'].dt.year
    df['decade'] = (df['year'] // 10) * 10
    # Rows are already chronological per player (sorted in Arrow above), so endpoints that
    # take "first N games" needn't re-sort.

    # Career summary per player, for the /api/players search box.
    players = df.groupby('player').agg(
        total_games=('game_id', 'count'),
        first_game=('date', 'min'),
        last_game=('date', 'max'),
        total_minutes=('mp', 'sum'),
    ).reset_index()
    players['first_game'] = players['first_game'].dt.strftime('%Y-%m-%d')
    players['last_game'] = players['last_game'].dt.strftime('%Y-%m-%d')
    players = players.sort_values('total_games', ascending=False, kind='stable')

    logger.info(f"Finished load_box_scores_df processing in {time.time() - start_time:.2f} seconds.")
    return {'df': df, 'players': players}


async def _load_box_scores_bundle() -> dict:
    games_df = await load_games_df()
    path = await download_file(BOX_SCORES_URL, "nba_box_scores.parquet")
    key = (os.path.getmtime(path), _GAMES_CACHE['file_mtime'])
    if _BOX_SCORES_CACHE.get('key') == key:
        return _BOX_SCORES_CACHE
    async with _process_lock('box_scores'):
        if _BOX_SCORES_CACHE.get('key') != key:
            bundle = await asyncio.to_thread(_process_box_scores, path, games_df)
            _BOX_SCORES_CACHE.update(bundle, key=key, timestamp=time.time())
    return _BOX_SCORES_CACHE


async def load_box_scores_df():
    """Processed box scores (mp > 0) with `date` (datetime), `season`, `year` and `decade`.
    Shared and cached: do not modify in place."""
    return (await _load_box_scores_bundle())['df']


@app.get("/api/stat-definitions")
async def get_stat_definitions():
    """Get definitions and formulas for all statistics (for tooltips/documentation)"""
    return STAT_DEFINITIONS

@app.get("/api/seasons")
async def get_seasons():
    """List available NBA seasons (for the player-season comparison picker)."""
    games_df = await load_games_df()
    seasons = sorted((int(s) for s in games_df['season'].dropna().unique()), reverse=True)
    return {"seasons": seasons}

@app.get("/api/games")
async def get_games(date: Optional[str] = None):
    df = await load_games_df()
    if date:
        target_date = pd.to_datetime(date)
        games = df[df['date'].dt.date == target_date.date()]
    else:
        max_date = df['date'].max()
        games = df[df['date'] == max_date]
    games = games.copy()
    games['date_str'] = games['date'].dt.strftime('%Y-%m-%d')
    return games.to_dict(orient="records")

@app.get("/api/players")
async def get_players(search: Optional[str] = None):
    """Get list of all players for autocomplete/search"""
    player_stats = (await _load_box_scores_bundle())['players']  # sorted by total games
    if search:
        player_stats = player_stats[player_stats['player'].str.contains(search, case=False, na=False, regex=False)]
    return player_stats.head(100).to_dict(orient="records")

@app.get("/api/compare")
async def compare_player(
    player: str,
    max_games: int = Query(..., description="Number of games to analyze from player's career start"),
    min_minutes: float = 0,
    stats: Optional[str] = None,
    excluded_decades: Optional[str] = None,
    require_all_stats: bool = False
):
    """
    Compare a player's early career stats to similar players in history.
    """
    df = await load_box_scores_df()
    # pandas/sklearn work is CPU-bound: run it in a worker thread so the event loop keeps
    # serving other requests meanwhile.
    return await asyncio.to_thread(
        _compare_player_impl, df, player, max_games, min_minutes, stats, excluded_decades, require_all_stats
    )


def _compare_player_impl(df, player, max_games, min_minutes, stats, excluded_decades, require_all_stats):
    logger.info(f"=== Starting player comparison for: {player}, max_games: {max_games} ===")
    
    try:
        # df is the shared cached frame: already has date/year/decade and is sorted by
        # player then date, so groupby().head(N) below gives each player's first N games.

        # Calculate developmental window strictly relative to target player
        target_games_count = df[df['player'] == player]['game_id'].nunique()
        effective_max = min(max_games, target_games_count)
        logger.info(f"Target player '{player}' has {target_games_count} games. Analyzing first {effective_max} games for all.")

        # Filter strictly for the developmental window across the entire league
        df_filtered = df.groupby('player').head(effective_max)
        
        # Aggregation rules
        agg_rules = {
            'pts': 'sum', 'ast': 'sum', 'trb': 'sum', 'stl': 'sum', 'blk': 'sum',
            'tov': 'sum', 'pf': 'sum', 'plus_minus': 'sum', 'mp': 'sum',
            'fga': 'sum', 'fg': 'sum', 'fg3a': 'sum', 'fg3m': 'sum', 'fta': 'sum', 'ft': 'sum',
            'bpm': 'mean', 'gmsc': 'mean', 'ortg': 'mean', 'drtg': 'mean',
            'usg_pct': 'mean', 'ts_pct': 'mean', 'ast_pct': 'mean', 'trb_pct': 'mean',
            'stl_pct': 'mean', 'blk_pct': 'mean', 'tov_pct': 'mean', 'darko_lite': 'mean',
            'all_stat': 'sum', 'missed_shots': 'sum', 'game_id': 'count',
            'team': lambda x: ', '.join(sorted(x.unique())),
            'year': lambda x: f"{x.min()}-{x.max()}" if x.min() != x.max() else str(x.min()),
            'wins': 'sum', 'win_pct': 'mean', 'impact_share': 'mean',
            'off_court_plus_minus': 'sum', 'off_mp': 'sum',
            'on_court_plus_minus': 'sum', 'on_court_mp': 'sum', 'has_plus_minus': 'sum',
            'pts_home': 'mean', 'pts_away': 'mean',
            'pts_b2b': 'mean', 'pts_rest': 'mean',
            'pts_vs_strong_def': 'mean', 'pts_vs_weak_def': 'mean',
            'off_win_shares': 'sum', 'def_win_shares': 'sum', 'win_shares': 'sum'
        }
        agg_dict = {k: v for k, v in agg_rules.items() if k in df_filtered.columns}
        df_agg = df_filtered.groupby('player').agg(agg_dict).reset_index()
        df_agg.rename(columns={'game_id': 'gp', 'has_plus_minus': 'pm_games_tracked'}, inplace=True)

        # Scoring volatility: coefficient of variation (std / mean), not raw std dev, so a
        # high-usage scorer's naturally larger point swings don't read as "more volatile"
        # than a bench player who is actually far streakier relative to his own average.
        pts_std = df_filtered.groupby('player')['pts'].std()
        pts_mean_pg = df_agg['pts'] / df_agg['gp'].replace(0, 1)
        df_agg['pts_cv'] = (df_agg['player'].map(pts_std).fillna(0) / pts_mean_pg.replace(0, 1)) * 100
        
        # STRICT GAMES FILTER: Comparison players must have at least as many games as target's analyzed block
        # Unless target has fewer games than max_games
        target_total_games = df[df['player'] == player]['game_id'].nunique()
        actual_max = min(max_games, target_total_games)
        
        df_processed = df_agg[df_agg['gp'] >= actual_max].copy()
        
        # Minutes filter
        df_processed = df_processed[df_processed['mp'] >= min_minutes].copy()
        
        # Generate _pg stats
        total_cols = ['pts', 'ast', 'trb', 'stl', 'blk', 'tov', 'pf', 'plus_minus', 'mp', 'all_stat', 'missed_shots', 'wins', 'win_shares', 'off_win_shares', 'def_win_shares']
        for col in total_cols:
            if col in df_processed.columns:
                df_processed[f'{col}_pg'] = df_processed[col] / df_processed['gp']
                df_processed[f'{col}_per_36'] = (df_processed[col] / df_processed['mp'].replace(0, 1)) * 36
        
        df_processed['fg_pct'] = df_processed['fg'] / df_processed['fga'].replace(0, 1)
        if 'fg3m' in df_processed.columns and 'fg3a' in df_processed.columns:
            df_processed['fg3_pct'] = df_processed['fg3m'] / df_processed['fg3a'].replace(0, 1)
        df_processed['ft_pct'] = df_processed['ft'] / df_processed['fta'].replace(0, 1)
        
        # Calculate Assist to Turnover Ratio (AST/TO) for aggregated data
        # When TOV is 0, ratio equals AST (e.g., 5 AST / 0 TOV = 5.0)
        df_processed['ast_to_tov'] = np.where(
            df_processed['tov'] == 0,
            df_processed['ast'],
            df_processed['ast'] / df_processed['tov']
        )
        
        # Calculate all new advanced stats for aggregated data
        df_processed['stocks'] = df_processed['stl'] + df_processed['blk']
        df_processed['net_rtg'] = df_processed.get('ortg', 0) - df_processed.get('drtg', 0)
        df_processed['pts_per_shot'] = df_processed['pts'] / df_processed['fga'].replace(0, 1)
        df_processed['ft_rate'] = df_processed['fta'] / df_processed['fga'].replace(0, 1)
        df_processed['fg3a_rate'] = df_processed['fg3a'] / df_processed['fga'].replace(0, 1)
        df_processed['efg_pct'] = (df_processed['fg'] + 0.5 * df_processed['fg3m']) / df_processed['fga'].replace(0, 1)
        floor_denom = df_processed['fga'] + df_processed['tov'] + 0.44 * df_processed['fta']
        df_processed['floor_pct'] = (df_processed['fg'] + df_processed['ft'] * 0.44) / floor_denom.replace(0, 1)

        # On/Off Net Rating (per-48-minute team point differential with player on vs. off the
        # floor). Only valid for games with real +/- data (pm_games_tracked > 0) - without
        # that, both sides are null rather than a number computed from missing data.
        has_pm_data = df_processed['pm_games_tracked'] > 0
        on_net_rtg = (df_processed['on_court_plus_minus'] / df_processed['on_court_mp'].replace(0, 1)) * 48
        off_net_rtg = (df_processed['off_court_plus_minus'] / df_processed['off_mp'].replace(0, 1)) * 48
        df_processed['on_net_rtg'] = np.where(has_pm_data, on_net_rtg, np.nan)
        df_processed['off_net_rtg'] = np.where(has_pm_data, off_net_rtg, np.nan)
        df_processed['on_off_diff'] = df_processed['on_net_rtg'] - df_processed['off_net_rtg']

        # Home/Away, Rest, and Opponent-Strength splits (all points-based)
        df_processed['home_away_diff'] = df_processed['pts_home'] - df_processed['pts_away']
        df_processed['b2b_dropoff'] = df_processed['pts_rest'] - df_processed['pts_b2b']
        df_processed['opp_strength_diff'] = df_processed['pts_vs_weak_def'] - df_processed['pts_vs_strong_def']

        # PCA Stat Selection
        potential_inputs = []
        for s in MASTER_STATS_LIST:
            # Check for suffixes
            suffixes = ['_pg', '_per_36']
            for suffix in suffixes:
                if f'{s}{suffix}' in df_processed.columns:
                    potential_inputs.append(f'{s}{suffix}')
            # Also check raw
            if s in df_processed.columns:
                potential_inputs.append(s)
        
        selected_for_pca = [s.strip() for s in stats.split(',')] if stats else potential_inputs
        selected_for_pca = [s for s in selected_for_pca if s in df_processed.columns]
        
        # REQUIRE ALL STATS: Exclude players with 0/NaN in ANY selected PCA stat
        # This handles era-specific missing stats like steals/blocks/3pt before 1970s/80s
        if require_all_stats:
            logger.info("Enforcing strict stat requirements...")
            for s in selected_for_pca:
                # If target player has the stat, others must too
                target_val = df_processed[df_processed['player'] == player][s].iloc[0]
                if not pd.isna(target_val) and target_val != 0:
                    before_count = len(df_processed)
                    df_processed = df_processed[df_processed[s] > 0]
                    logger.info(f"Filtered {before_count - len(df_processed)} players missing {s}")

        # Decade filter
        if excluded_decades:
            excluded_list = [int(d.strip()) for d in excluded_decades.split(',')]
            players_in_excluded_decades = df[df['decade'].isin(excluded_list)]['player'].unique()
            df_processed = df_processed[~df_processed['player'].isin(players_in_excluded_decades)]

        if player not in df_processed['player'].values:
            raise HTTPException(status_code=404, detail="Target player excluded by filters")
        
        # PCA Execution
        X = df_processed[selected_for_pca].fillna(0).replace([np.inf, -np.inf], 0)
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X)
        pca = PCA(n_components=2)
        X_pca = pca.fit_transform(X_scaled)
        
        df_processed['pca_x'] = X_pca[:, 0]
        df_processed['pca_y'] = X_pca[:, 1]
        
        target_row = df_processed[df_processed['player'] == player].iloc[0]
        df_processed['distance_to_target'] = np.sqrt(
            (df_processed['pca_x'] - target_row['pca_x'])**2 + 
            (df_processed['pca_y'] - target_row['pca_y'])**2
        )
        
        closest_players = df_processed[df_processed['player'] != player].nsmallest(5, 'distance_to_target')
        df_processed['cluster'] = 0
        df_processed.loc[df_processed['player'] == player, 'cluster'] = 3
        df_processed.loc[df_processed['player'].isin(closest_players['player']), 'cluster'] = 2
        
        loadings = pca.components_.T * np.sqrt(pca.explained_variance_)
        loadings_list = [{"feature": f, "x": float(l[0]), "y": float(l[1]), "magnitude": float(np.sqrt(l[0]**2 + l[1]**2))} 
                         for f, l in zip(selected_for_pca, loadings)]
        loadings_list = sorted(loadings_list, key=lambda x: x['magnitude'], reverse=True)
        
        # Extract key features (most impactful stats based on PCA loadings)
        # Get top features by magnitude for tooltip display
        key_features = [l['feature'] for l in loadings_list[:15]]  # Top 15 most impactful features
        
        # Z-scores for player-specific top stats (use only key features for tooltips)
        X_key = df_processed[key_features].fillna(0).replace([np.inf, -np.inf], 0)
        X_key_mean = X_key.mean()
        X_key_std = X_key.std().replace(0, 1)
        X_key_zscores = (X_key - X_key_mean) / X_key_std
        
        top_stats_list = []
        for idx, row in X_key_zscores.iterrows():
            p_stats = []
            for col in key_features:
                p_stats.append({
                    "feature": col,
                    "z_score": float(row[col]),
                    "value": float(X_key.loc[idx, col])
                })
            p_stats = sorted(p_stats, key=lambda x: abs(x['z_score']), reverse=True)
            top_stats_list.append(p_stats[:8])  # Top 8 standout stats per player

        players_dict = df_processed.replace([np.inf, -np.inf], np.nan).fillna(0).to_dict(orient="records")
        for i in range(len(players_dict)):
            players_dict[i]['top_impact_stats'] = top_stats_list[i]
            # No real +/- data in this window - null out on/off rather than show a
            # number computed from missing data (see has_plus_minus above)
            if players_dict[i].get('pm_games_tracked', 0) == 0:
                players_dict[i]['on_net_rtg'] = None
                players_dict[i]['off_net_rtg'] = None
                players_dict[i]['on_off_diff'] = None

        return {
            "players": players_dict,
            "loadings": loadings_list,
            "target_player": player,
            "comparison_players": closest_players['player'].tolist(),
            "games_analyzed": int(target_row['gp']),
            "available_stats": [l['feature'] for l in loadings_list],
            "all_numeric_stats": potential_inputs,
            "key_features": key_features
        }
    except Exception as e:
        logger.error(f"Error during player comparison: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/analyze")
async def analyze(
    game_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    seasons: Optional[str] = None,
    aggregate_by: str = "player",
    min_minutes_pct: float = 100,
    stats: Optional[str] = None
):
    df = await load_box_scores_df()
    # CPU-bound pandas/sklearn work runs in a worker thread so the event loop stays free.
    return await asyncio.to_thread(
        _analyze_impl, df, game_id, start_date, end_date, seasons, aggregate_by, min_minutes_pct, stats
    )


def _analyze_impl(df, game_id, start_date, end_date, seasons, aggregate_by, min_minutes_pct, stats):
    # df is the shared cached frame (date and season already attached): filter into a new
    # frame before changing anything.
    if game_id:
        df = df[df['game_id'] == game_id].copy()
    elif seasons:
        # Discrete season-set population filter (e.g. comparing one player's 1995-96 season
        # against a different player's 2001-02 season) - takes precedence over a continuous
        # date range when both are somehow provided.
        season_list = [int(s.strip()) for s in seasons.split(',') if s.strip()]
        df = df[df['season'].isin(season_list)].copy()
    elif start_date and end_date:
        df = df[(df['date'] >= pd.to_datetime(start_date)) & (df['date'] <= pd.to_datetime(end_date))]

    if df.empty:
        return {"error": "No data found for criteria"}

    # Sort by player and date to ensure chronological team ordering
    if 'date' in df.columns:
        df = df.sort_values(['player', 'date'])

    group_keys = ['player', 'season'] if aggregate_by == 'player_season' else ['player']

    # Aggregation rules
    agg_rules = {
        'pts': 'sum', 'ast': 'sum', 'trb': 'sum', 'stl': 'sum', 'blk': 'sum',
        'tov': 'sum', 'pf': 'sum', 'plus_minus': 'sum', 'mp': 'sum',
        'fga': 'sum', 'fg': 'sum', 'fg3a': 'sum', 'fg3m': 'sum', 'fta': 'sum', 'ft': 'sum',
        'bpm': 'mean', 'gmsc': 'mean', 'ortg': 'mean', 'drtg': 'mean',
        'usg_pct': 'mean', 'ts_pct': 'mean', 'ast_pct': 'mean', 'trb_pct': 'mean',
        'stl_pct': 'mean', 'blk_pct': 'mean', 'tov_pct': 'mean', 'darko_lite': 'mean',
        'all_stat': 'sum', 'missed_shots': 'sum', 'game_id': 'count',
        'team': lambda x: ','.join(x.unique()),  # Concatenate unique teams chronologically
        'wins': 'sum', 'win_pct': 'mean', 'impact_share': 'mean',
        'off_court_plus_minus': 'sum', 'off_mp': 'sum',
        'on_court_plus_minus': 'sum', 'on_court_mp': 'sum', 'has_plus_minus': 'sum',
        'pts_home': 'mean', 'pts_away': 'mean',
        'pts_b2b': 'mean', 'pts_rest': 'mean',
        'pts_vs_strong_def': 'mean', 'pts_vs_weak_def': 'mean',
        'off_win_shares': 'sum', 'def_win_shares': 'sum', 'win_shares': 'sum'
    }
    agg_dict = {k: v for k, v in agg_rules.items() if k in df.columns}

    # Group by player (or player + season), combining stats across all teams within the group
    df_agg = df.groupby(group_keys).agg(agg_dict).reset_index()
    df_agg.rename(columns={'game_id': 'gp', 'has_plus_minus': 'pm_games_tracked'}, inplace=True)

    # Scoring volatility: coefficient of variation (std / mean), not raw std dev, so a
    # high-usage scorer's naturally larger point swings don't read as "more volatile"
    # than a bench player who is actually far streakier relative to his own average.
    pts_std = df.groupby(group_keys)['pts'].std().reset_index(name='pts_std')
    df_agg = df_agg.merge(pts_std, on=group_keys, how='left')
    pts_mean_pg = df_agg['pts'] / df_agg['gp'].replace(0, 1)
    df_agg['pts_cv'] = (df_agg['pts_std'].fillna(0) / pts_mean_pg.replace(0, 1)) * 100
    df_agg.drop(columns=['pts_std'], inplace=True)

    # Calculate minute percentile threshold
    current_threshold = 0.0
    players_before = len(df_agg)
    
    # Ensure min_minutes_pct is within valid range
    pct_val = max(0, min(100, float(min_minutes_pct)))
    
    if pct_val < 100:
        # Only consider players who actually played minutes for the percentile calculation
        active_mask = df_agg['mp'] > 0
        if active_mask.any():
            # Calculate threshold: top 50% means 50th percentile, top 10% means 90th percentile
            current_threshold = float(np.percentile(df_agg.loc[active_mask, 'mp'], 100 - pct_val))
            df_processed = df_agg[df_agg['mp'] >= current_threshold].copy()
            logger.info(f"Percentile filtering: pct={pct_val} threshold={current_threshold:.2f} mins. Players: {players_before} -> {len(df_processed)}")
        else:
            df_processed = df_agg.copy()
    else:
        df_processed = df_agg.copy()

    if df_processed.empty:
        logger.warning(f"No players met criteria with min_minutes_pct={pct_val}")
        return {"error": "No players met the criteria"}
    
    players_after = len(df_processed)

    # Generate _pg (Per Game) versions for totals
    total_cols = ['pts', 'ast', 'trb', 'stl', 'blk', 'tov', 'pf', 'plus_minus', 'mp', 'all_stat', 'missed_shots', 'wins', 'win_shares', 'off_win_shares', 'def_win_shares']
    for col in total_cols:
        if col in df_processed.columns:
            df_processed[f'{col}_pg'] = df_processed[col] / df_processed['gp']
            df_processed[f'{col}_per_36'] = (df_processed[col] / df_processed['mp'].replace(0, 1)) * 36

    # Percentages
    df_processed['fg_pct'] = df_processed['fg'] / df_processed['fga'].replace(0, 1)
    if 'fg3m' in df_processed.columns and 'fg3a' in df_processed.columns:
        df_processed['fg3_pct'] = df_processed['fg3m'] / df_processed['fg3a'].replace(0, 1)
    df_processed['ft_pct'] = df_processed['ft'] / df_processed['fta'].replace(0, 1)
    
    # Calculate Assist to Turnover Ratio (AST/TO) for aggregated data
    # When TOV is 0, ratio equals AST (e.g., 5 AST / 0 TOV = 5.0)
    df_processed['ast_to_tov'] = np.where(
        df_processed['tov'] == 0,
        df_processed['ast'],
        df_processed['ast'] / df_processed['tov']
    )
    
    # Calculate all new advanced stats for aggregated data
    df_processed['stocks'] = df_processed['stl'] + df_processed['blk']
    df_processed['net_rtg'] = df_processed.get('ortg', 0) - df_processed.get('drtg', 0)
    df_processed['pts_per_shot'] = df_processed['pts'] / df_processed['fga'].replace(0, 1)
    df_processed['ft_rate'] = df_processed['fta'] / df_processed['fga'].replace(0, 1)
    df_processed['fg3a_rate'] = df_processed['fg3a'] / df_processed['fga'].replace(0, 1)
    df_processed['efg_pct'] = (df_processed['fg'] + 0.5 * df_processed['fg3m']) / df_processed['fga'].replace(0, 1)
    floor_denom = df_processed['fga'] + df_processed['tov'] + 0.44 * df_processed['fta']
    df_processed['floor_pct'] = (df_processed['fg'] + df_processed['ft'] * 0.44) / floor_denom.replace(0, 1)

    # On/Off Net Rating (per-48-minute team point differential with player on vs. off the
    # floor). Only valid for games with real +/- data (pm_games_tracked > 0) - without that,
    # both sides are null rather than a number computed from missing data.
    has_pm_data = df_processed['pm_games_tracked'] > 0
    on_net_rtg = (df_processed['on_court_plus_minus'] / df_processed['on_court_mp'].replace(0, 1)) * 48
    off_net_rtg = (df_processed['off_court_plus_minus'] / df_processed['off_mp'].replace(0, 1)) * 48
    df_processed['on_net_rtg'] = np.where(has_pm_data, on_net_rtg, np.nan)
    df_processed['off_net_rtg'] = np.where(has_pm_data, off_net_rtg, np.nan)
    df_processed['on_off_diff'] = df_processed['on_net_rtg'] - df_processed['off_net_rtg']

    # Home/Away, Rest, and Opponent-Strength splits (all points-based)
    df_processed['home_away_diff'] = df_processed['pts_home'] - df_processed['pts_away']
    df_processed['b2b_dropoff'] = df_processed['pts_rest'] - df_processed['pts_b2b']
    df_processed['opp_strength_diff'] = df_processed['pts_vs_weak_def'] - df_processed['pts_vs_strong_def']

    # PCA Setup - Dynamic stat selection based on actual data variance
    # Build comprehensive list of all available numeric stats, prioritizing _pg versions
    potential_inputs = []
    for s in MASTER_STATS_LIST:
        # Check for suffixes
        suffixes = ['_pg', '_per_36']
        for suffix in suffixes:
            if f'{s}{suffix}' in df_processed.columns:
                potential_inputs.append(f'{s}{suffix}')
        # Also check raw
        if s in df_processed.columns:
            potential_inputs.append(s)

    # If user specifies stats, use those; otherwise use ALL available numeric stats
    if stats:
        input_list = [s.strip() for s in stats.split(',')]
        selected_for_pca = [s for s in input_list if s in df_processed.columns]
    else:
        # Use ALL available numeric stats for PCA to capture full variance
        selected_for_pca = potential_inputs

    # Fallback if no stats available
    if not selected_for_pca:
        selected_for_pca = [s for s in ['pts_pg', 'ast_pg', 'trb_pg', 'gmsc'] if s in df_processed.columns]

    # Run PCA on all selected features
    X = df_processed[selected_for_pca].fillna(0).replace([np.inf, -np.inf], 0)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)
    
    pca = PCA(n_components=2)
    X_pca = pca.fit_transform(X_scaled)
    
    kmeans = KMeans(n_clusters=min(5, len(df_processed)), random_state=42, n_init='auto')
    df_processed['cluster'] = kmeans.fit_predict(X_pca)
    df_processed['pca_x'] = X_pca[:, 0]
    df_processed['pca_y'] = X_pca[:, 1]
    
    # Calculate loadings with magnitude (distance from zero)
    loadings = pca.components_.T * np.sqrt(pca.explained_variance_)
    loadings_df = pd.DataFrame({
        'feature': selected_for_pca,
        'x': loadings[:, 0],
        'y': loadings[:, 1]
    })
    loadings_df['distance_from_zero'] = np.sqrt(loadings_df['x']**2 + loadings_df['y']**2)
    
    # Following quick_clstr_util logic: select most extreme loadings
    # Get top/bottom 5 in x direction and top/bottom 5 in y direction
    extreme_loadings = pd.concat([
        loadings_df.nsmallest(5, 'x'),
        loadings_df.nlargest(5, 'x'),
        loadings_df.nsmallest(5, 'y'),
        loadings_df.nlargest(5, 'y')
    ]).drop_duplicates()
    
    # Sort by distance from zero to rank by impact
    extreme_loadings = extreme_loadings.sort_values('distance_from_zero', ascending=False)
    key_features = extreme_loadings['feature'].tolist()
    
    # Build loadings list for frontend (all features, sorted by magnitude)
    loadings_list = []
    for _, row in loadings_df.iterrows():
        loadings_list.append({
            "feature": row['feature'],
            "x": float(row['x']),
            "y": float(row['y']),
            "magnitude": float(row['distance_from_zero'])
        })
    loadings_list = sorted(loadings_list, key=lambda x: x['magnitude'], reverse=True)

    # Z-scores for player-specific top stats (use only key features for tooltips)
    X_key = df_processed[key_features].fillna(0).replace([np.inf, -np.inf], 0)
    X_key_mean = X_key.mean()
    X_key_std = X_key.std().replace(0, 1)
    X_key_zscores = (X_key - X_key_mean) / X_key_std
    
    top_stats_list = []
    for idx, row in X_key_zscores.iterrows():
        p_stats = []
        for col in key_features:
            p_stats.append({
                "feature": col,
                "z_score": float(row[col]),
                "value": float(X_key.loc[idx, col])
            })
        p_stats = sorted(p_stats, key=lambda x: abs(x['z_score']), reverse=True)
        top_stats_list.append(p_stats[:8])

    players_dict = df_processed.replace([np.inf, -np.inf], np.nan).fillna(0).to_dict(orient="records")
    for i in range(len(players_dict)):
        players_dict[i]['top_impact_stats'] = top_stats_list[i]
        # No real +/- data in this window - null out on/off rather than show a
        # number computed from missing data (see has_plus_minus above)
        if players_dict[i].get('pm_games_tracked', 0) == 0:
            players_dict[i]['on_net_rtg'] = None
            players_dict[i]['off_net_rtg'] = None
            players_dict[i]['on_off_diff'] = None
        # Distinct display/identity label so the same player can appear as multiple
        # season-rows in one analysis (aggregate_by=player_season) without colliding -
        # always set, even in plain player mode, so the frontend never has to special-case.
        season_val = players_dict[i].get('season') if aggregate_by == 'player_season' else None
        if season_val:
            season_int = int(season_val)
            players_dict[i]['player_label'] = f"{players_dict[i]['player']} {season_int - 1}-{str(season_int)[-2:]}"
        else:
            players_dict[i]['player_label'] = players_dict[i]['player']

    return {
        "players": players_dict,
        "loadings": loadings_list,  # All features sorted by magnitude
        "key_features": key_features,  # Most extreme/impactful features for this game
        "global_top_driver": loadings_list[0] if loadings_list else None,
        "available_stats": [l['feature'] for l in loadings_list],
        "all_numeric_stats": potential_inputs,
        "explained_variance": pca.explained_variance_ratio_.tolist(),
        "minute_threshold": current_threshold,
        "debug": {
            "pct_received": pct_val,
            "players_before": players_before,
            "players_after": players_after
        }
    }


# ─────────────────────────────────────────────────────────────────────────────
# AI ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

class AIQuery(BaseModel):
    query: str

class AISettings(BaseModel):
    backend: str
    model: str
    google_api_key: Optional[str] = ""
    nvidia_api_key: Optional[str] = ""

class AIInsightsRequest(BaseModel):
    original_query: str
    analysis_type: str
    metrics: List[str]
    top_players: List[dict]       # top 10-15 rows from ranking
    players_data: List[dict]      # full aggregated dataset for distribution context
    date_range: Optional[dict] = None

class QueryLogEntry(BaseModel):
    # Size caps: these are stored durably and the endpoints are public.
    query: str = Field(max_length=2000)
    model: Optional[str] = Field(default=None, max_length=200)
    analysis_type: Optional[str] = Field(default=None, max_length=100)
    metrics_used: Optional[List[Annotated[str, Field(max_length=100)]]] = Field(default=[], max_length=50)
    player_count: Optional[int] = None
    response_time_ms: Optional[float] = None   # submit → data received
    render_time_ms: Optional[float] = None     # submit → component rendered
    rating: Optional[int] = Field(default=None, ge=1, le=10)  # 1-10 user rating
    timestamp: Optional[str] = None            # ignored: the server sets it


class RatingUpdate(QueryLogEntry):
    query: str = Field(default="", max_length=2000)


@app.post("/api/ai/insights", dependencies=[Depends(rate_limit_llm)])
async def ai_insights(body: AIInsightsRequest):
    """
    Given the result data from /api/ai/analyze, ask the LLM to narrate
    3-4 concise, specific, data-driven insights about the findings.
    """
    config = await asyncio.to_thread(get_ai_client_config)
    client = AIClient(backend=config["backend"], model=config["model"], api_key=config["api_key"])

    # Build a tight data summary to pass to the LLM (avoid giant payloads)
    top_rows = body.top_players[:15]
    primary_metric = body.metrics[0] if body.metrics else "primary metric"

    # Compute a few aggregate stats to give the LLM context
    import statistics
    # Include ALL players (including those with 0) so averages aren't inflated
    all_vals_full = [r.get(primary_metric, 0) for r in body.players_data]
    all_vals_nonzero = [v for v in all_vals_full if v > 0]
    pct_with_stat = round(len(all_vals_nonzero) / len(all_vals_full) * 100, 1) if all_vals_full else 0

    league_avg = round(statistics.mean(all_vals_full), 2) if all_vals_full else "N/A"
    league_avg_nonzero = round(statistics.mean(all_vals_nonzero), 2) if all_vals_nonzero else "N/A"
    league_median = round(statistics.median(all_vals_full), 2) if all_vals_full else "N/A"
    league_p90 = None
    if all_vals_full:
        all_vals_sorted = sorted(all_vals_full)
        p90_idx = int(len(all_vals_sorted) * 0.9)
        league_p90 = round(all_vals_sorted[p90_idx], 2)

    top_summary = "\n".join([
        f"  {i+1}. {r.get('player','?')}: {r.get(primary_metric, 0):.2f} ({r.get('gp',0)} games)"
        for i, r in enumerate(top_rows[:10])
    ])

    date_ctx = ""
    if body.date_range and body.date_range.get("start"):
        date_ctx = f"Date range analyzed: {body.date_range['start']} to {body.date_range.get('end','present')}."

    system_prompt = """You are a sharp, insightful NBA analyst. When given player data, 
you generate clear, specific observations that feel like expert commentary — not generic summaries.
Be data-specific (reference actual numbers). Surface what's surprising, notable, or meaningful.
Always return valid JSON only."""

    prompt = f"""
Original question: "{body.original_query}"
Analysis type: {body.analysis_type}
Primary metric: {primary_metric}
{date_ctx}

League context for {primary_metric}:
  Average across ALL {len(body.players_data)} players (including 0s): {league_avg}
  Average among players who recorded the stat ({pct_with_stat}% of players): {league_avg_nonzero}
  Median (all players): {league_median}
  90th percentile: {league_p90}
  Total players in dataset: {len(body.players_data)}

Top 10 results:
{top_summary}

Based on this data, generate a JSON object with:
{{
  "headline": "A single punchy sentence summarizing the key finding (e.g. 'Steph Curry dominates 3-point creation, putting up 18% more per-36 than any other player in the past 3 seasons')",
  "insights": [
    "Insight 1: specific, references actual names and numbers",
    "Insight 2: highlights a surprising or notable pattern (tier groupings, outliers, efficiency vs volume tradeoffs)",
    "Insight 3: provides context (how do top performers compare to the league average / 90th percentile?)",
    "Insight 4: optional — any other interesting observation worth calling out"
  ]
}}

Return ONLY valid JSON. No preamble.
"""

    try:
        raw = await asyncio.to_thread(client.query, prompt, system_prompt=system_prompt)
    except Exception as e:
        return {"headline": "Analysis complete.", "insights": [f"Could not generate AI insights: {str(e)}"]}

    # Parse response
    import re
    plan = None
    clean = re.sub(r'```json\s*', '', raw)
    clean = re.sub(r'```', '', clean).strip()
    for match in re.finditer(r'\{', clean):
        try:
            obj, _ = json.JSONDecoder().raw_decode(clean[match.start():])
            if isinstance(obj, dict) and 'headline' in obj:
                plan = obj
                break
        except Exception:
            continue

    if plan is None:
        return {"headline": "Analysis complete.", "insights": [raw[:500] if raw else "No insights generated."]}

    return plan



@app.get("/api/ai/ollama/models")
def get_ollama_models():
    """Fetch the list of models currently available in the local Ollama instance."""
    import requests as _req
    try:
        resp = _req.get("http://localhost:11434/api/tags", timeout=5)
        resp.raise_for_status()
        data = resp.json()
        models = [m["name"] for m in data.get("models", [])]
        return {"models": models}
    except Exception as e:
        logger.warning(f"Could not reach Ollama: {e}")
        return {"models": [], "error": str(e)}


@app.get("/api/ai/models")
def get_all_models():
    """
    Return all available models grouped by provider.
    - ollama: fetched live from local Ollama instance
    - gemini: curated list; available=True if GOOGLE_API_KEY is set
    - nvidia: curated list; available=True if NVIDIA_API_KEY is set
    """
    import requests as _req

    settings = load_settings()
    has_google = bool(settings.get("google_api_key") or os.environ.get("GOOGLE_API_KEY"))
    has_nvidia = bool(settings.get("nvidia_api_key") or os.environ.get("NVIDIA_API_KEY"))

    # Fetch live Ollama models
    ollama_models = []
    ollama_error = None
    try:
        resp = _req.get("http://localhost:11434/api/tags", timeout=4)
        resp.raise_for_status()
        ollama_models = [m["name"] for m in resp.json().get("models", [])]
    except Exception as e:
        ollama_error = str(e)

    GEMINI_MODELS = [
        {"id": "gemini-flash-latest",       "label": "Gemini Flash (latest)",      "speed": "fast"},
        {"id": "gemini-2.5-flash",          "label": "Gemini 2.5 Flash",           "speed": "fast"},
        {"id": "gemini-2.5-pro",            "label": "Gemini 2.5 Pro",             "speed": "slow"},
        {"id": "gemini-2.0-flash-lite",     "label": "Gemini 2.0 Flash Lite",      "speed": "fastest"},
        {"id": "gemini-2.0-flash-001",      "label": "Gemini 2.0 Flash (001)",     "speed": "fast"},
        {"id": "gemini-pro-latest",         "label": "Gemini Pro (latest)",        "speed": "slow"},
        {"id": "gemini-flash-lite-latest",  "label": "Gemini Flash Lite (latest)", "speed": "fastest"},
    ]

    NVIDIA_MODELS = [
        {"id": "meta/llama-3.3-70b-instruct",          "label": "Llama 3.3 70B",            "speed": "fast"},
        {"id": "meta/llama-3.1-405b-instruct",         "label": "Llama 3.1 405B",           "speed": "slow"},
        {"id": "meta/llama-3.1-70b-instruct",          "label": "Llama 3.1 70B",            "speed": "fast"},
        {"id": "mistralai/mixtral-8x22b-instruct-v0.1","label": "Mixtral 8x22B",            "speed": "medium"},
        {"id": "mistralai/mistral-large",              "label": "Mistral Large",             "speed": "medium"},
        {"id": "microsoft/phi-3-medium-128k-instruct", "label": "Phi-3 Medium 128k",        "speed": "fast"},
        {"id": "deepseek-ai/deepseek-r1",              "label": "DeepSeek R1 (NVIDIA)",     "speed": "slow"},
    ]

    return {
        "providers": {
            "ollama": {
                "available": len(ollama_models) > 0,
                "error": ollama_error,
                "models": [{"id": m, "label": m, "speed": "local"} for m in ollama_models],
            },
            "gemini": {
                "available": has_google,
                "models": GEMINI_MODELS,
            },
            "nvidia": {
                "available": has_nvidia,
                "models": NVIDIA_MODELS,
            },
        },
        "current": {
            "backend": settings.get("backend", "ollama"),
            "model": settings.get("model", ""),
        }
    }


@app.get("/api/ai/settings")
def get_ai_settings():
    """Return current AI backend configuration (keys are masked)."""
    settings = load_settings()
    # Mask keys for security
    result = {
        "backend": settings.get("backend", "ollama"),
        "model": settings.get("model", "qwen2.5:7b"),
        "has_google_key": bool(settings.get("google_api_key") or os.environ.get("GOOGLE_API_KEY")),
        "has_nvidia_key": bool(settings.get("nvidia_api_key") or os.environ.get("NVIDIA_API_KEY")),
    }
    return result


@app.post("/api/ai/settings", dependencies=[Depends(require_admin)])
def update_ai_settings(body: AISettings):
    """Update AI backend configuration.
    
    If google_api_key or nvidia_api_key is the sentinel '__KEEP__',
    the existing stored key is preserved (used when only switching models).
    On Cloud Run keys can't be set here: they come from Secret Manager.
    """
    new_keys = [k for k in (body.google_api_key, body.nvidia_api_key) if k and k != "__KEEP__"]
    if new_keys and on_cloud_run():
        raise HTTPException(
            status_code=400,
            detail="API keys can't be set from the app on this deployment. "
                   "Store them in Secret Manager and attach them to the Cloud Run service.",
        )
    existing = load_settings()

    # Resolve google key: use new value unless sentinel or empty → keep existing
    if body.google_api_key and body.google_api_key != "__KEEP__":
        google_key = body.google_api_key
    else:
        google_key = existing.get("google_api_key") or ""

    # Resolve nvidia key
    if body.nvidia_api_key and body.nvidia_api_key != "__KEEP__":
        nvidia_key = body.nvidia_api_key
    else:
        nvidia_key = existing.get("nvidia_api_key") or ""

    settings = {
        "backend": body.backend,
        "model": body.model,
        "google_api_key": google_key,
        "nvidia_api_key": nvidia_key,
    }
    try:
        save_settings(settings)
    except Exception as e:
        logger.error(f"Saving AI settings failed: {e}")
        raise HTTPException(status_code=503, detail="Couldn't save AI settings. Please try again.")
    return {"status": "ok", "settings": {"backend": body.backend, "model": body.model}}


@app.post("/api/ai/log", dependencies=[Depends(rate_limit_log_writes)])
def log_query(body: QueryLogEntry):
    """
    Called by the frontend after a query completes (and optionally after rating).
    Saves timing + rating data for model comparison.
    """
    from datetime import datetime, timezone
    entry = body.model_dump()
    # Always server time: entries are ordered by it, so clients mustn't be able to set it.
    entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    append_entry(entry)
    return {"status": "ok"}


@app.patch("/api/ai/log/rating", dependencies=[Depends(rate_limit_log_writes)])
def update_rating(payload: RatingUpdate):
    """
    Update the rating for the most recent entry matching the query + model.
    Simpler than keeping IDs — just re-append with rating filled in.
    """
    from datetime import datetime, timezone
    entry = payload.model_dump()
    entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    entry["_type"] = "rating"
    append_entry(entry)
    return {"status": "ok"}


@app.get("/api/ai/log/summary")
def query_log_summary():
    """Return per-model performance and rating summary."""
    return get_log_summary()


@app.get("/api/ai/log")
def query_log_entries(limit: int = 50):
    """Return the most recent log entries (newest first)."""
    entries = read_entries()
    return {"entries": list(reversed(entries))[:limit], "total": len(entries)}


@app.post("/api/ai/interpret", dependencies=[Depends(rate_limit_llm)])
async def ai_interpret(body: AIQuery):
    """
    Step 1: Interpret a plain-English query into a structured analysis plan.
    Returns an analysis plan + the interpreted date range for user review.
    """
    if not body.query or not body.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    config = await asyncio.to_thread(get_ai_client_config)
    client = AIClient(backend=config["backend"], model=config["model"], api_key=config["api_key"])

    prompt = get_interpretation_prompt(body.query)

    try:
        raw_response = await asyncio.to_thread(client.query, prompt, system_prompt=ANALYSIS_SYSTEM_PROMPT)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM call failed: {str(e)}")

    # Parse JSON from LLM response
    plan = None
    import re
    clean = re.sub(r'```json\s*', '', raw_response)
    clean = re.sub(r'```', '', clean).strip()
    for match in re.finditer(r'\{', clean):
        try:
            obj, _ = json.JSONDecoder().raw_decode(clean[match.start():])
            if isinstance(obj, dict) and 'analysis_type' in obj:
                plan = obj
                break
        except Exception:
            continue

    if plan is None:
        logger.warning(f"ai_interpret: failed to parse plan. backend={config['backend']} model={config['model']}")
        logger.warning(f"ai_interpret raw_response: {repr(raw_response[:500])}")

        # Check if the client returned an error string rather than an LLM response
        if raw_response and any(raw_response.startswith(pfx) for pfx in [
            'Error:', 'Gemini Error:', 'NVIDIA Error:', 'Error connecting'
        ]):
            raise HTTPException(status_code=502, detail=f"AI backend error: {raw_response}")

        return {
            "status": "needs_clarification",
            "message": "Your query was too vague or could not be interpreted. Try something like: 'Who is the best 3-point shooter in the last 30 days?' or 'How similar is LeBron James to Michael Jordan?'",
            "raw_response": raw_response
        }

    intent = plan.get("intent", "ask_ai")
    dispatch_mode = plan.get("dispatch_mode")

    # Safeguard: if the LLM correctly identified a dispatch intent, ignore the vague flag
    if intent == "dispatch":
        plan["is_vague"] = False

    if plan.get("is_vague"):
        return {
            "status": "needs_clarification",
            "message": plan.get("suggestion_if_vague", "Please refine your query."),
            "plan": plan
        }

    return {
        "status": "ok",
        "intent": intent,
        "dispatch_mode": dispatch_mode,
        "dispatch_params": {
            "game_date": plan.get("game_date"),
            "team_a": plan.get("team_a"),
            "team_b": plan.get("team_b"),
            "start_date": plan.get("start_date"),
            "end_date": plan.get("end_date"),
            "suggested_stats": plan.get("suggested_stats", []),
            "aggregation_mode": plan.get("aggregation_mode", "per_game"),
            "min_minutes_pct": plan.get("min_minutes_pct", 100),
        } if intent == "dispatch" else None,
        "plan": plan,
        "original_query": body.query,
        "interpreted_context": {
            "analysis_type": plan.get("analysis_type"),
            "players": plan.get("players", []),
            "metrics": plan.get("metrics", []),
            "start_date": plan.get("start_date"),
            "end_date": plan.get("end_date"),
            "summary": plan.get("reasoning_summary", "")
        }
    }


@app.post("/api/ai/analyze", dependencies=[Depends(rate_limit_llm)])
async def ai_analyze(body: AIQuery):
    """
    Full pipeline: interpret query → fetch data → compute analysis → return results.
    Combines /api/ai/interpret + the existing /api/analyze into one shot.
    """
    # Step 1: Interpret
    interpret_result = await ai_interpret(body)
    if interpret_result.get("status") == "needs_clarification":
        return interpret_result

    # Short-circuit: if the LLM detected a dispatch intent, return dispatch params
    # so the frontend can render the existing analysis page inline.
    if interpret_result.get("intent") == "dispatch":
        return {
            "status": "dispatch",
            "intent": "dispatch",
            "dispatch_mode": interpret_result.get("dispatch_mode"),
            "dispatch_params": interpret_result.get("dispatch_params"),
            "interpreted_context": interpret_result.get("interpreted_context"),
            "plan": interpret_result.get("plan"),
        }

    # Step 2: Load data, then filter + compute in a worker thread (CPU-bound pandas work)
    df = await load_box_scores_df()
    return await asyncio.to_thread(_ai_analyze_compute, df, interpret_result)


def _ai_analyze_compute(df, interpret_result):
    plan = interpret_result["plan"]
    analysis_type = plan.get("analysis_type", "ranking")
    metrics = plan.get("metrics", [])
    start_date = plan.get("start_date")
    end_date = plan.get("end_date")
    players_filter = plan.get("players", [])

    # df is the shared cached frame (dates already parsed): filtering below makes new frames.
    if start_date:
        df = df[df['date'] >= pd.to_datetime(start_date)]
    if end_date:
        df = df[df['date'] <= pd.to_datetime(end_date)]

    if players_filter and analysis_type in ['comparison', 'similarity']:
        df = df[df['player'].isin(players_filter)]

    if df.empty:
        return {"status": "no_data", "message": "No data found for the given criteria.", "plan": plan}

    # Step 3: Aggregate per player
    agg_rules = {
        'pts': 'sum', 'ast': 'sum', 'trb': 'sum', 'stl': 'sum', 'blk': 'sum',
        'tov': 'sum', 'pf': 'sum', 'plus_minus': 'sum', 'mp': 'sum',
        'fga': 'sum', 'fg': 'sum', 'fg3a': 'sum', 'fg3m': 'sum', 'fta': 'sum', 'ft': 'sum',
        'bpm': 'mean', 'gmsc': 'mean', 'ortg': 'mean', 'drtg': 'mean',
        'usg_pct': 'mean', 'ts_pct': 'mean', 'ast_pct': 'mean', 'trb_pct': 'mean',
        'stl_pct': 'mean', 'blk_pct': 'mean', 'tov_pct': 'mean', 'darko_lite': 'mean',
        'all_stat': 'sum', 'missed_shots': 'sum', 'game_id': 'count',
        'wins': 'sum', 'win_pct': 'mean', 'impact_share': 'mean',
        'off_court_plus_minus': 'sum', 'off_mp': 'sum',
        'on_court_plus_minus': 'sum', 'on_court_mp': 'sum', 'has_plus_minus': 'sum',
        'pts_home': 'mean', 'pts_away': 'mean',
        'pts_b2b': 'mean', 'pts_rest': 'mean',
        'pts_vs_strong_def': 'mean', 'pts_vs_weak_def': 'mean',
        'off_win_shares': 'sum', 'def_win_shares': 'sum', 'win_shares': 'sum'
    }
    agg_dict = {k: v for k, v in agg_rules.items() if k in df.columns}
    df_agg = df.groupby('player').agg(agg_dict).reset_index()
    df_agg.rename(columns={'game_id': 'gp', 'has_plus_minus': 'pm_games_tracked'}, inplace=True)

    # Scoring volatility: coefficient of variation (std / mean), not raw std dev, so a
    # high-usage scorer's naturally larger point swings don't read as "more volatile"
    # than a bench player who is actually far streakier relative to his own average.
    pts_std = df.groupby('player')['pts'].std()
    pts_mean_pg = df_agg['pts'] / df_agg['gp'].replace(0, 1)
    df_agg['pts_cv'] = (df_agg['player'].map(pts_std).fillna(0) / pts_mean_pg.replace(0, 1)) * 100

    # Per-game and per-36-minute stats for all key counting stats including 3PM
    per_game_cols = ['pts', 'ast', 'trb', 'stl', 'blk', 'tov', 'wins', 'fg3m', 'fg3a', 'fga', 'fg', 'win_shares', 'off_win_shares', 'def_win_shares']
    for col in per_game_cols:
        if col in df_agg.columns:
            df_agg[f'{col}_pg'] = df_agg[col] / df_agg['gp'].replace(0, 1)
            # Per-36 minutes
            df_agg[f'{col}_per_36'] = (df_agg[col] / df_agg['mp'].replace(0, 1)) * 36

    # Derived shooting and advanced stats
    df_agg['fg_pct'] = df_agg['fg'] / df_agg['fga'].replace(0, 1)
    df_agg['fg3_pct'] = df_agg['fg3m'] / df_agg['fg3a'].replace(0, 1)
    df_agg['ft_pct'] = df_agg['ft'] / df_agg['fta'].replace(0, 1)
    df_agg['ts_pct'] = df_agg['pts'] / (2 * (df_agg['fga'] + 0.44 * df_agg['fta'])).replace(0, 1)
    df_agg['efg_pct'] = (df_agg['fg'] + 0.5 * df_agg['fg3m']) / df_agg['fga'].replace(0, 1)
    df_agg['pts_per_shot'] = df_agg['pts'] / df_agg['fga'].replace(0, 1)
    df_agg['fg3a_rate'] = df_agg['fg3a'] / df_agg['fga'].replace(0, 1)
    df_agg['ft_rate'] = df_agg['fta'] / df_agg['fga'].replace(0, 1)
    df_agg['stocks'] = df_agg['stl'] + df_agg['blk']
    df_agg['stocks_pg'] = df_agg['stocks'] / df_agg['gp'].replace(0, 1)
    df_agg['stocks_per_36'] = (df_agg['stocks'] / df_agg['mp'].replace(0, 1)) * 36
    df_agg['ast_to_tov'] = np.where(df_agg['tov'] == 0, df_agg['ast'], df_agg['ast'] / df_agg['tov'])
    df_agg['net_rtg'] = df_agg.get('ortg', 0) - df_agg.get('drtg', 0)
    floor_denom = df_agg['fga'] + df_agg['tov'] + 0.44 * df_agg['fta']
    df_agg['floor_pct'] = (df_agg['fg'] + df_agg['ft'] * 0.44) / floor_denom.replace(0, 1)

    # On/Off Net Rating (per-48-minute team point differential with player on vs. off the
    # floor). Only valid for games with real +/- data (pm_games_tracked > 0) - without that,
    # both sides are null rather than a number computed from missing data.
    has_pm_data = df_agg['pm_games_tracked'] > 0
    on_net_rtg = (df_agg['on_court_plus_minus'] / df_agg['on_court_mp'].replace(0, 1)) * 48
    off_net_rtg = (df_agg['off_court_plus_minus'] / df_agg['off_mp'].replace(0, 1)) * 48
    df_agg['on_net_rtg'] = np.where(has_pm_data, on_net_rtg, np.nan)
    df_agg['off_net_rtg'] = np.where(has_pm_data, off_net_rtg, np.nan)
    df_agg['on_off_diff'] = df_agg['on_net_rtg'] - df_agg['off_net_rtg']

    # Home/Away, Rest, and Opponent-Strength splits (all points-based)
    df_agg['home_away_diff'] = df_agg['pts_home'] - df_agg['pts_away']
    df_agg['b2b_dropoff'] = df_agg['pts_rest'] - df_agg['pts_b2b']
    df_agg['opp_strength_diff'] = df_agg['pts_vs_weak_def'] - df_agg['pts_vs_strong_def']

    # Use LLM-supplied min_games, with smart defaults by analysis type
    min_games = plan.get('min_games', None)
    if min_games is None:
        min_games = 5 if analysis_type == 'ranking' else 1
    if analysis_type == 'ranking':
        df_agg = df_agg[df_agg['gp'] >= int(min_games)]

    # ── Minutes-played filter (default: top 50th percentile) ──────────────────
    # SKIP for named-player comparisons: if the user asked about specific players,
    # we must not filter them out regardless of minutes.
    named_player_query = bool(players_filter) or analysis_type in ['comparison', 'similarity']
    min_minutes_pct = plan.get('min_minutes_pct', 50)
    minutes_threshold = 0.0
    if min_minutes_pct > 0 and not named_player_query and 'mp' in df_agg.columns and not df_agg.empty:
        active = df_agg[df_agg['mp'] > 0]['mp']
        if not active.empty:
            minutes_threshold = float(np.percentile(active, min_minutes_pct))
            before = len(df_agg)
            df_agg = df_agg[df_agg['mp'] >= minutes_threshold]
            logger.info(
                f"Minutes filter: pct={min_minutes_pct} → threshold={minutes_threshold:.1f} min "
                f"({before} → {len(df_agg)} players)"
            )
    elif named_player_query:
        logger.info(f"Minutes filter: SKIPPED (named player query, players_filter={players_filter})")

    if df_agg.empty:
        return {"status": "no_data", "message": "Not enough data found after filters. Try broadening the date range.", "plan": plan}

    # Step 4: Compute similarity scores if comparison
    similarity_results = None
    if analysis_type in ['comparison', 'similarity'] and len(df_agg) >= 2:
        valid_metrics = [m for m in metrics if m in df_agg.columns]
        if not valid_metrics:
            valid_metrics = ['pts_pg', 'ast_pg', 'trb_pg', 'ts_pct', 'fg3_pct']

        from sklearn.preprocessing import normalize
        X = df_agg[valid_metrics].fillna(0).replace([np.inf, -np.inf], 0)
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X)
        X_norm = normalize(X_scaled)

        cos_sim = np.dot(X_norm, X_norm.T)
        players = df_agg['player'].tolist()

        sim_out = []
        for i, p1 in enumerate(players):
            for j, p2 in enumerate(players):
                if j > i:
                    sim_out.append({
                        "player_a": p1,
                        "player_b": p2,
                        "similarity_score": round(float(cos_sim[i][j]) * 100, 1)
                    })
        similarity_results = sorted(sim_out, key=lambda x: x['similarity_score'], reverse=True)

    # Step 5: Ranking
    ranking_results = None
    if analysis_type == 'ranking' and metrics:
        primary_metric = next((m for m in metrics if m in df_agg.columns), None)
        if primary_metric:
            ranking_cols = ['player', 'gp'] + [m for m in metrics if m in df_agg.columns]
            if 'pm_games_tracked' in df_agg.columns and 'pm_games_tracked' not in ranking_cols:
                ranking_cols.append('pm_games_tracked')
            ranking_results = (
                df_agg[ranking_cols]
                .sort_values(primary_metric, ascending=False)
                .head(25)
                .replace([np.inf, -np.inf], np.nan)
                .fillna(0)
                .to_dict(orient='records')
            )

    # No real +/- data in this window - null out on/off rather than show a number computed
    # from missing data (see has_plus_minus above)
    no_pm_players = set(df_agg.loc[df_agg.get('pm_games_tracked', 1) == 0, 'player']) if 'pm_games_tracked' in df_agg.columns else set()
    players_data_list = df_agg.replace([np.inf, -np.inf], np.nan).fillna(0).to_dict(orient='records')
    for rec in players_data_list:
        if rec['player'] in no_pm_players:
            rec['on_net_rtg'] = None
            rec['off_net_rtg'] = None
            rec['on_off_diff'] = None
    if ranking_results:
        for rec in ranking_results:
            if rec['player'] in no_pm_players:
                for k in ('on_net_rtg', 'off_net_rtg', 'on_off_diff'):
                    if k in rec:
                        rec[k] = None

    return {
        "status": "ok",
        "analysis_type": analysis_type,
        "plan": plan,
        "interpreted_context": interpret_result["interpreted_context"],
        "players_data": players_data_list,
        "ranking": ranking_results,
        "similarity": similarity_results,
        "date_range": {"start": start_date, "end": end_date},
        "metrics_used": metrics,
        "filters_applied": {
            "min_games": min_games,
            "min_minutes_pct": min_minutes_pct,
            "minutes_threshold": round(minutes_threshold, 1),
        }
    }


# ─────────────────────────────────────────────────────────────────────────────
# COLLEGE STATS FEATURE
# ─────────────────────────────────────────────────────────────────────────────

COLLEGE_STATS_LIST = [
    # Per-game counting stats
    "pts_pg", "trb_pg", "orb_pg", "drb_pg", "ast_pg",
    "stl_pg", "blk_pg", "tov_pg", "mpg",
    # Advanced / rate stats
    "ortg", "drtg", "usg_pct", "efg_pct", "ts_pct",
    "orb_pct", "drb_pct", "ast_pct", "tov_pct",
    "blk_pct", "stl_pct", "ft_pct", "fg3_pct", "ft_rate",
    "bpm", "obpm", "dbpm", "prpg",
]

COLLEGE_STAT_DEFINITIONS = {
    # Counting / per-game
    "pts_pg":  {"name": "Points",            "formula": "(FTM + 2×FG2M + 3×FG3M) / GP",          "description": "Points per game"},
    "trb_pg":  {"name": "Rebounds",          "formula": "(ORB + DRB) / GP",                       "description": "Total rebounds per game"},
    "orb_pg":  {"name": "Off Rebounds",      "formula": "ORB / GP",                               "description": "Offensive rebounds per game"},
    "drb_pg":  {"name": "Def Rebounds",      "formula": "DRB / GP",                               "description": "Defensive rebounds per game"},
    "ast_pg":  {"name": "Assists",           "formula": "AST / GP",                               "description": "Assists per game"},
    "stl_pg":  {"name": "Steals",            "formula": "STL / GP",                               "description": "Steals per game"},
    "blk_pg":  {"name": "Blocks",            "formula": "BLK / GP",                               "description": "Blocks per game"},
    "tov_pg":  {"name": "Turnovers",         "formula": "Estimated from tov% / GP",               "description": "Turnovers per game (estimated from tov%)"},
    "mpg":     {"name": "Minutes",           "formula": "min% × 40",                              "description": "Minutes per game"},
    # Advanced / rate
    "ortg":    {"name": "Off Rating",        "formula": "Points per 100 possessions used",        "description": "Individual offensive efficiency. 110+ is excellent in college"},
    "drtg":    {"name": "Def Rating",        "formula": "Points allowed per 100 possessions",     "description": "Defensive efficiency. Lower is better"},
    "usg_pct": {"name": "Usage %",           "formula": "% of team plays used while on floor",    "description": "How central this player is to the offense. 20% is average"},
    "efg_pct": {"name": "eFG %",             "formula": "(FG + 0.5×3P) / FGA",                   "description": "FG% adjusted for 3-pointers being worth more"},
    "ts_pct":  {"name": "TS %",              "formula": "PTS / (2 × (FGA + 0.44×FTA))",          "description": "Overall shooting efficiency including FTs"},
    "orb_pct": {"name": "ORB %",             "formula": "ORB per available offensive rebound",    "description": "% of available offensive rebounds grabbed"},
    "drb_pct": {"name": "DRB %",             "formula": "DRB per available defensive rebound",    "description": "% of available defensive rebounds grabbed"},
    "ast_pct": {"name": "Assist %",          "formula": "% of teammate FGs assisted",             "description": "Playmaking volume while on the floor"},
    "tov_pct": {"name": "TOV %",             "formula": "TOV per 100 plays",                      "description": "Ball security. Lower is better"},
    "blk_pct": {"name": "Block %",           "formula": "% of opponent 2PT attempts blocked",     "description": "Shot-blocking rate"},
    "stl_pct": {"name": "Steal %",           "formula": "% of opponent possessions stolen",       "description": "Active hands defensive stat"},
    "ft_pct":  {"name": "FT %",              "formula": "FTM / FTA",                              "description": "Free throw shooting accuracy"},
    "fg3_pct": {"name": "3P %",              "formula": "3PM / 3PA",                              "description": "3-point shooting accuracy"},
    "ft_rate": {"name": "FT Rate",           "formula": "FTA / FGA",                              "description": "Ability to get to the line. Higher = more free throw attempts per shot"},
    "bpm":     {"name": "BPM",               "formula": "OBPM + DBPM",                            "description": "Barttorvik Box Plus/Minus — points above avg per 100 poss. 0 = average college player"},
    "obpm":    {"name": "Off BPM",           "formula": "Offensive component of BPM",             "description": "Offensive contribution above average per 100 possessions"},
    "dbpm":    {"name": "Def BPM",           "formula": "Defensive component of BPM",             "description": "Defensive contribution above average per 100 possessions"},
    "prpg":    {"name": "PRPG!",             "formula": "Barttorvik composite production rating",  "description": "Points Responsible Per Game — Barttorvik's composite player value metric"},
}

COLLEGE_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

_COLLEGE_CACHE: dict = {}


def _load_college_players(season: int) -> pd.DataFrame:
    if season in _COLLEGE_CACHE:
        return _COLLEGE_CACHE[season]
    path = os.path.join(COLLEGE_DATA_DIR, f"college_{season}_players.parquet")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail=f"No college data for season {season}")
    df = pd.read_parquet(path)
    _COLLEGE_CACHE[season] = df
    return df


def _load_college_comps(season: int) -> pd.DataFrame:
    path = os.path.join(COLLEGE_DATA_DIR, f"college_{season}_comps.parquet")
    if not os.path.exists(path):
        return pd.DataFrame()
    return pd.read_parquet(path)


def _run_pca_pipeline(df: pd.DataFrame, feature_cols: list, id_col: str = "player") -> dict:
    """Shared PCA core: StandardScaler → PCA(2) → KMeans → loadings → z-score tooltips.
    Returns a dict matching the /api/analyze response shape."""
    X = df[feature_cols].fillna(0).replace([np.inf, -np.inf], 0)
    # Clip to ±10 std-devs per column to prevent overflow in PCA matmul
    col_std = X.std().replace(0, 1)
    X = X.clip(lower=-10 * col_std, upper=10 * col_std, axis=1)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    pca = PCA(n_components=2)
    X_pca = pca.fit_transform(X_scaled)

    kmeans = KMeans(n_clusters=min(5, len(df)), random_state=42, n_init="auto")
    df = df.copy()
    df["cluster"] = kmeans.fit_predict(X_pca)
    df["pca_x"] = X_pca[:, 0]
    df["pca_y"] = X_pca[:, 1]

    loadings = pca.components_.T * np.sqrt(pca.explained_variance_)
    loadings_df = pd.DataFrame({"feature": feature_cols, "x": loadings[:, 0], "y": loadings[:, 1]})
    loadings_df["distance_from_zero"] = np.sqrt(loadings_df["x"] ** 2 + loadings_df["y"] ** 2)

    extreme = pd.concat([
        loadings_df.nsmallest(5, "x"), loadings_df.nlargest(5, "x"),
        loadings_df.nsmallest(5, "y"), loadings_df.nlargest(5, "y"),
    ]).drop_duplicates().sort_values("distance_from_zero", ascending=False)
    key_features = extreme["feature"].tolist()

    loadings_list = sorted(
        [{"feature": r["feature"], "x": float(r["x"]), "y": float(r["y"]), "magnitude": float(r["distance_from_zero"])}
         for _, r in loadings_df.iterrows()],
        key=lambda x: x["magnitude"], reverse=True
    )

    X_key = df[key_features].fillna(0).replace([np.inf, -np.inf], 0)
    X_key_std = X_key.std().replace(0, 1)
    X_key_z = (X_key - X_key.mean()) / X_key_std

    top_stats_list = []
    for idx_row in X_key_z.index:
        p_stats = sorted(
            [{"feature": col, "z_score": float(X_key_z.loc[idx_row, col]), "value": float(X_key.loc[idx_row, col])}
             for col in key_features],
            key=lambda s: abs(s["z_score"]), reverse=True
        )
        top_stats_list.append(p_stats[:8])

    players_dict = df.replace([np.inf, -np.inf], np.nan).fillna(0).to_dict(orient="records")
    for i in range(len(players_dict)):
        players_dict[i]["top_impact_stats"] = top_stats_list[i]

    return {
        "players": players_dict,
        "loadings": loadings_list,
        "key_features": key_features,
        "global_top_driver": loadings_list[0] if loadings_list else None,
        "available_stats": [l["feature"] for l in loadings_list],
        "all_numeric_stats": feature_cols,
        "explained_variance": pca.explained_variance_ratio_.tolist(),
    }


@app.get("/api/college/seasons")
def college_seasons():
    """List available college seasons based on committed parquet files."""
    if not os.path.exists(COLLEGE_DATA_DIR):
        return {"seasons": []}
    seasons = []
    for fname in sorted(os.listdir(COLLEGE_DATA_DIR)):
        if fname.startswith("college_") and fname.endswith("_players.parquet"):
            try:
                year = int(fname.split("_")[1])
                df = _load_college_players(year)
                seasons.append({
                    "season": year,
                    "player_count": len(df),
                    "anchor_count": int(df["is_anchor"].sum()) if "is_anchor" in df.columns else 0,
                })
            except Exception:
                pass
    return {"seasons": seasons}


def _add_player_labels(players: list) -> None:
    """Mutates each player dict in-place: adds player_label with season suffix."""
    for p in players:
        yr = p.get("season")
        if yr and yr != 0:
            suffix = f"'{str(int(yr))[2:]}"
            p["player_label"] = f"{p['player']} {suffix}"
        else:
            p["player_label"] = p["player"]


@app.get("/api/college/analyze")
def college_analyze(
    season: str = "2026",
    stats: Optional[str] = None,
):
    """PCA analysis over college player-seasons (anchors + their nearest-neighbor comps).
    Pass season='all' to combine anchors from all available seasons in one PCA."""

    if season == "all":
        # Build on-the-fly from individually-cached season DFs so that any
        # season whose parquet was refreshed after startup is always reflected.
        frames = []
        for fname in sorted(os.listdir(COLLEGE_DATA_DIR)):
            if fname.startswith("college_") and fname.endswith("_players.parquet"):
                try:
                    yr = int(fname.split("_")[1])
                    frames.append(_load_college_players(yr))
                except Exception:
                    pass
        if not frames:
            raise HTTPException(status_code=404, detail="No college data found")
        df = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["player", "season"])

        if stats:
            selected = [s.strip() for s in stats.split(",") if s.strip() in df.columns]
        else:
            selected = [s for s in COLLEGE_STATS_LIST if s in df.columns]

        if not selected:
            raise HTTPException(status_code=400, detail="No valid stats available for PCA")

        df_clean = df.dropna(subset=selected, how="all").copy()
        result = _run_pca_pipeline(df_clean, selected)
        _add_player_labels(result["players"])
        result["comp_edges"] = {}
        result["season_count"] = int(df["season"].nunique())
        result["stat_definitions"] = {k: v for k, v in COLLEGE_STAT_DEFINITIONS.items() if k in selected}
        return result

    # Single-season path
    try:
        season_int = int(season)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid season: {season}")

    df = _load_college_players(season_int)

    # Select PCA features present in the file
    if stats:
        selected = [s.strip() for s in stats.split(",") if s.strip() in df.columns]
    else:
        selected = [s for s in COLLEGE_STATS_LIST if s in df.columns]

    if not selected:
        raise HTTPException(status_code=400, detail="No valid stats available for PCA")

    # Drop rows with all-NaN in selected features (shouldn't happen for anchors, may for old comps)
    df_clean = df.dropna(subset=selected, how="all").copy()

    result = _run_pca_pipeline(df_clean, selected)

    # Load comp edges and attach as a lookup for frontend
    comps_df = _load_college_comps(season_int)
    comps_by_anchor: dict = {}
    if not comps_df.empty:
        for anchor_trid, grp in comps_df.groupby("anchor_trid"):
            comps_by_anchor[int(anchor_trid)] = grp.sort_values("rank")[
                ["rank", "neighbor_name", "neighbor_season", "neighbor_team", "similarity"]
            ].to_dict(orient="records")

    _add_player_labels(result["players"])
    result["comp_edges"] = comps_by_anchor
    result["stat_definitions"] = COLLEGE_STAT_DEFINITIONS
    result["season"] = season_int

    return result


# Serve static files in production
# Check if dist folder exists (relative to where script is run typically)
FRONTEND_DIST = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist")

if os.path.exists(FRONTEND_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="assets")
    
    # Mount other static files if needed (like images in root of dist)
    for file in os.listdir(FRONTEND_DIST):
        if file != "index.html" and file != "assets":
            full_path = os.path.join(FRONTEND_DIST, file)
            if os.path.isfile(full_path):
                 target = f"/{file}"
                 # Define a route handler for each root file
                 @app.get(target)
                 async def serve_root_file(file=file):
                     return FileResponse(os.path.join(FRONTEND_DIST, file))

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        # API routes are already handled above due to FastAPI routing priority based on definition order
        # If it matches an API route, it won't reach here (unless 404, but API routes are specific)
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
            
        # Serve index.html for client-side routing
        return FileResponse(os.path.join(FRONTEND_DIST, "index.html"))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8008)
