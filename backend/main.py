import pandas as pd
import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
from sklearn.cluster import KMeans
import httpx
import os
import json
import logging
from datetime import datetime, timedelta
import time
import tempfile
from typing import List, Optional
from pydantic import BaseModel

# AI Module Imports
from ai.client import AIClient
from ai.settings import load_settings, save_settings, get_ai_client_config
from ai.prompts import ANALYSIS_SYSTEM_PROMPT, get_interpretation_prompt
from ai.query_log import append_entry, read_entries, get_summary as get_log_summary

# Global cache for processed data
_BOX_SCORES_CACHE = {
    'df': None,
    'expiry': None,
    'timestamp': 0
}

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

app = FastAPI(title="NBA Aaronlytics API")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Routes defined below...
# ... (existing API routes)

GAMES_URL = "https://github.com/aaroncolesmith/bbref/raw/refs/heads/main/data/nba_games.parquet"
BOX_SCORES_URL = "https://github.com/aaroncolesmith/bbref/raw/refs/heads/main/data/nba_box_scores.parquet"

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
    'wins', 'win_pct', 'impact_share'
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
}

async def download_file(url: str, filename: str):
    target_path = os.path.join(CACHE_DIR, filename)
    if os.path.exists(target_path):
        mtime = os.path.getmtime(target_path)
        if datetime.now() - datetime.fromtimestamp(mtime) < timedelta(hours=12):
            return target_path
    
    async with httpx.AsyncClient() as client:
        response = await client.get(url, follow_redirects=True)
        if response.status_code == 200:
            with open(target_path, "wb") as f:
                f.write(response.content)
            return target_path
        else:
            raise HTTPException(status_code=500, detail=f"Failed to download data from {url}")

# Global Team Name Mapping
TEAM_MAPPING = {
    'ATL': 'Hawks', 'BOS': 'Celtics', 'BKN': 'Nets', 'CHA': 'Hornets', 'CHO': 'Hornets',
    'CHI': 'Bulls', 'CLE': 'Cavaliers', 'DAL': 'Mavericks', 'DEN': 'Nuggets',
    'DET': 'Pistons', 'GSW': 'Warriors', 'HOU': 'Rockets', 'IND': 'Pacers',
    'LAC': 'Clippers', 'LAL': 'Lakers', 'MEM': 'Grizzlies', 'MIA': 'Heat',
    'MIL': 'Bucks', 'MIN': 'Timberwolves', 'NOP': 'Pelicans', 'NYK': 'Knicks',
    'OKC': 'Thunder', 'ORL': 'Magic', 'PHI': '76ers', 'PHX': 'Suns',
    'POR': 'Trail Blazers', 'SAC': 'Kings', 'SAS': 'Spurs', 'TOR': 'Raptors',
    'UTA': 'Jazz', 'WAS': 'Wizards'
}

async def load_games_df():
    path = await download_file(GAMES_URL, "nba_games.parquet")
    df = pd.read_parquet(path)
    # Apply team mapping to games data
    if 'home_team' in df.columns:
        df['home_team'] = df['home_team'].replace(TEAM_MAPPING)
    if 'visitor_team' in df.columns:
        df['visitor_team'] = df['visitor_team'].replace(TEAM_MAPPING)
    return df

async def load_box_scores_df():
    global _BOX_SCORES_CACHE
    
    # Check if cache is valid (6 hours)
    now = time.time()
    if _BOX_SCORES_CACHE['df'] is not None and (now - _BOX_SCORES_CACHE['timestamp'] < 6 * 3600):
        return _BOX_SCORES_CACHE['df']

    start_time = time.time()
    logger.info("Starting load_box_scores_df processing...")
    
    path = await download_file(BOX_SCORES_URL, "nba_box_scores.parquet")
    df = pd.read_parquet(path)
    df = df.loc[df['mp'] > 0].copy()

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
    df = df.rename(columns=col_map)
    
    # Process numeric columns and clean plus_minus
    num_cols = MASTER_STATS_LIST + ['mp', 'fga', 'fg', 'fta', 'ft', 'fg3a', 'fg3m']
    for col in num_cols:
        if col in df.columns:
            if col == 'plus_minus':
                # Convert string like '+8' or '-2' to float
                df[col] = df[col].astype(str).str.replace('+', '', regex=False).replace('None', '0')
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
            else:
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
    
    # --- NEW: Wins & Impact Share (calculated after numeric conversion for sum accuracy) ---
    # Load games to determine winners and team context
    games_df = await load_games_df()
    games_df['winner'] = np.where(
        games_df['home_score'] > games_df['visitor_score'],
        games_df['home_team'],
        games_df['visitor_team']
    )
    
    # Merge winner info
    df = df.merge(games_df[['game_id', 'winner']], on='game_id', how='left')
    
    # Wins/Losses
    df['wins'] = (df['team'] == df['winner']).astype(int)
    # win_pct at the game level is just the same as wins (1 or 0), will be averaged
    df['win_pct'] = df['wins']
    
    # Team Totals for Impact Share
    core_metrics = ['pts', 'trb', 'ast', 'stl', 'blk']
    team_sums = df.groupby(['game_id', 'team'])[core_metrics].transform('sum')
    
    # Impact Share: % of team's total production in key categories
    numerator = df['pts'] + df['trb'] + df['ast'] + df['stl'] + df['blk']
    denominator = team_sums['pts'] + team_sums['trb'] + team_sums['ast'] + team_sums['stl'] + team_sums['blk']
    df['impact_share'] = numerator / denominator.replace(0, 1)
    # --- END NEW STATS ---

    # Ensure calculated items exist
    if 'missed_shots' not in df.columns:
        df['missed_shots'] = (df['fga'].fillna(0) - df['fg'].fillna(0)) + (df['fta'].fillna(0) - df['ft'].fillna(0))
    if 'all_stat' not in df.columns:
        df['all_stat'] = df['pts'].fillna(0) + df['trb'].fillna(0) + df['ast'].fillna(0)
    
    # Recalculate Darko Lite to ensure accuracy using standardized names
    df["darko_lite"] = (
        0.25 * df.get("bpm", 0) +
        0.20 * (df.get("ortg", 0) - df.get("drtg", 0)) +
        0.15 * df.get("usg_pct", 0) +
        0.15 * df.get("ts_pct", 0) +
        0.10 * df.get("ast_pct", 0) +
        0.10 * df.get("trb_pct", 0) +
        0.05 * df.get("stl_pct", 0) +
        0.05 * df.get("blk_pct", 0) -
        0.05 * df.get("tov_pct", 0)
    )
    
    # Calculate Assist to Turnover Ratio (AST/TO)
    df["ast_to_tov"] = np.where(df["tov"] == 0, df["ast"], df["ast"] / df["tov"])
    
    # Calculate other advanced stats
    df["stocks"] = df["stl"].fillna(0) + df["blk"].fillna(0)
    df["net_rtg"] = df.get("ortg", 0) - df.get("drtg", 0)
    df["pts_per_shot"] = np.where(df["fga"] == 0, 0, df["pts"] / df["fga"])
    df["ft_rate"] = np.where(df["fga"] == 0, 0, df["fta"] / df["fga"])
    df["fg3a_rate"] = np.where(df["fga"] == 0, 0, df["fg3a"] / df["fga"])
    df["efg_pct"] = np.where(df["fga"] == 0, 0, (df["fg"] + 0.5 * df["fg3m"]) / df["fga"])
    
    floor_denominator = df["fga"] + df["tov"] + 0.44 * df["fta"]
    df["floor_pct"] = np.where(floor_denominator == 0, 0, (df["fg"] + df["ft"] * 0.44) / floor_denominator)
    
    _BOX_SCORES_CACHE = {
        'df': df,
        'timestamp': time.time()
    }
    
    logger.info(f"Finished load_box_scores_df processing in {time.time() - start_time:.2f} seconds.")
    return df

@app.get("/api/stat-definitions")
async def get_stat_definitions():
    """Get definitions and formulas for all statistics (for tooltips/documentation)"""
    return STAT_DEFINITIONS

@app.get("/api/games")
async def get_games(date: Optional[str] = None):
    df = await load_games_df()
    df['date'] = pd.to_datetime(df['date'])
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
    df = await load_box_scores_df()
    games_df = await load_games_df()
    
    # Merge with games to get dates
    df = df.merge(games_df[['game_id', 'date']], on='game_id', how='left', suffixes=('', '_game'))
    
    # Handle date column naming after merge
    if 'date' not in df.columns and 'date_game' in df.columns:
        df['date'] = df['date_game']
    
    df['date'] = pd.to_datetime(df['date'])
    
    # Group by player to get career stats
    player_stats = df.groupby('player').agg({
        'game_id': 'count',
        'date': ['min', 'max'],
        'mp': 'sum'
    }).reset_index()
    
    player_stats.columns = ['player', 'total_games', 'first_game', 'last_game', 'total_minutes']
    
    # Convert datetime to string for JSON serialization
    player_stats['first_game'] = player_stats['first_game'].dt.strftime('%Y-%m-%d')
    player_stats['last_game'] = player_stats['last_game'].dt.strftime('%Y-%m-%d')
    
    # Filter by search term if provided
    if search:
        player_stats = player_stats[player_stats['player'].str.contains(search, case=False, na=False)]
    
    # Sort by total games (most games first)
    player_stats = player_stats.sort_values('total_games', ascending=False)
    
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
    logger.info(f"=== Starting player comparison for: {player}, max_games: {max_games} ===")
    
    try:
        df = await load_box_scores_df()
        games_df = await load_games_df()
        
        df = df.merge(games_df[['game_id', 'date']], on='game_id', how='left', suffixes=('', '_game'))
        if 'date' not in df.columns and 'date_game' in df.columns:
            df['date'] = df['date_game']

        df['date'] = pd.to_datetime(df['date'])
        df['year'] = df['date'].dt.year
        df['decade'] = (df['year'] // 10) * 10
        
        # Sort chronologically to get "First N Games"
        df = df.sort_values(['player', 'date'])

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
            'wins': 'sum', 'win_pct': 'mean', 'impact_share': 'mean'
        }
        agg_dict = {k: v for k, v in agg_rules.items() if k in df_filtered.columns}
        df_agg = df_filtered.groupby('player').agg(agg_dict).reset_index()
        df_agg.rename(columns={'game_id': 'gp'}, inplace=True)
        
        # STRICT GAMES FILTER: Comparison players must have at least as many games as target's analyzed block
        # Unless target has fewer games than max_games
        target_total_games = df[df['player'] == player]['game_id'].nunique()
        actual_max = min(max_games, target_total_games)
        
        df_processed = df_agg[df_agg['gp'] >= actual_max].copy()
        
        # Minutes filter
        df_processed = df_processed[df_processed['mp'] >= min_minutes].copy()
        
        # Generate _pg stats
        total_cols = ['pts', 'ast', 'trb', 'stl', 'blk', 'tov', 'pf', 'plus_minus', 'mp', 'all_stat', 'missed_shots', 'wins']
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
    min_minutes_pct: float = 100,
    stats: Optional[str] = None
):
    df = await load_box_scores_df()
    games_df = await load_games_df()
    
    if game_id:
        df = df[df['game_id'] == game_id].copy()
    elif start_date and end_date:
        df = df.merge(games_df[['game_id', 'date']], on='game_id', suffixes=('', '_game'))
        if 'date' not in df.columns and 'date_game' in df.columns:
            df['date'] = df['date_game']
        df['date'] = pd.to_datetime(df['date'])
        df = df[(df['date'] >= pd.to_datetime(start_date)) & (df['date'] <= pd.to_datetime(end_date))]
    
    if df.empty:
        return {"error": "No data found for criteria"}

    # First, add a date column if we're doing custom range analysis (for chronological team ordering)
    if 'date' not in df.columns and (start_date or end_date):
        df = df.merge(games_df[['game_id', 'date']], on='game_id', how='left')
    
    # Sort by player and date to ensure chronological team ordering
    if 'date' in df.columns:
        df = df.sort_values(['player', 'date'])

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
        'wins': 'sum', 'win_pct': 'mean', 'impact_share': 'mean'
    }
    agg_dict = {k: v for k, v in agg_rules.items() if k in df.columns}
    
    # Group by player only, combining stats across all teams
    df_agg = df.groupby('player').agg(agg_dict).reset_index()
    df_agg.rename(columns={'game_id': 'gp'}, inplace=True)
    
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
    total_cols = ['pts', 'ast', 'trb', 'stl', 'blk', 'tov', 'pf', 'plus_minus', 'mp', 'all_stat', 'missed_shots', 'wins']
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
    query: str
    model: str
    analysis_type: Optional[str] = None
    metrics_used: Optional[List[str]] = []
    player_count: Optional[int] = None
    response_time_ms: Optional[float] = None   # submit → data received
    render_time_ms: Optional[float] = None     # submit → component rendered
    rating: Optional[int] = None               # 1-10 user rating
    timestamp: Optional[str] = None


@app.post("/api/ai/insights")
async def ai_insights(body: AIInsightsRequest):
    """
    Given the result data from /api/ai/analyze, ask the LLM to narrate
    3-4 concise, specific, data-driven insights about the findings.
    """
    config = get_ai_client_config()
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
        raw = client.query(prompt, system_prompt=system_prompt)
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
async def get_ollama_models():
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
async def get_all_models():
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
async def get_ai_settings():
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


@app.post("/api/ai/settings")
async def update_ai_settings(body: AISettings):
    """Update AI backend configuration.
    
    If google_api_key or nvidia_api_key is the sentinel '__KEEP__',
    the existing stored key is preserved (used when only switching models).
    """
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
    save_settings(settings)
    return {"status": "ok", "settings": {"backend": body.backend, "model": body.model}}


@app.post("/api/ai/log")
async def log_query(body: QueryLogEntry):
    """
    Called by the frontend after a query completes (and optionally after rating).
    Saves timing + rating data for model comparison.
    """
    from datetime import datetime, timezone
    entry = body.model_dump()
    if not entry.get("timestamp"):
        entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    append_entry(entry)
    return {"status": "ok"}


@app.patch("/api/ai/log/rating")
async def update_rating(payload: dict):
    """
    Update the rating for the most recent entry matching the query + model.
    Simpler than keeping IDs — just re-append with rating filled in.
    """
    from datetime import datetime, timezone
    entry = {
        "query": payload.get("query", ""),
        "model": payload.get("model", ""),
        "rating": payload.get("rating"),
        "analysis_type": payload.get("analysis_type"),
        "metrics_used": payload.get("metrics_used", []),
        "player_count": payload.get("player_count"),
        "response_time_ms": payload.get("response_time_ms"),
        "render_time_ms": payload.get("render_time_ms"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "_type": "rating",
    }
    append_entry(entry)
    return {"status": "ok"}


@app.get("/api/ai/log/summary")
async def query_log_summary():
    """Return per-model performance and rating summary."""
    return get_log_summary()


@app.get("/api/ai/log")
async def query_log_entries(limit: int = 50):
    """Return the most recent log entries (newest first)."""
    entries = read_entries()
    return {"entries": list(reversed(entries))[:limit], "total": len(entries)}


@app.post("/api/ai/interpret")

async def ai_interpret(body: AIQuery):
    """
    Step 1: Interpret a plain-English query into a structured analysis plan.
    Returns an analysis plan + the interpreted date range for user review.
    """
    if not body.query or not body.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    config = get_ai_client_config()
    client = AIClient(backend=config["backend"], model=config["model"], api_key=config["api_key"])

    prompt = get_interpretation_prompt(body.query)

    try:
        raw_response = client.query(prompt, system_prompt=ANALYSIS_SYSTEM_PROMPT)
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


@app.post("/api/ai/analyze")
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

    plan = interpret_result["plan"]
    analysis_type = plan.get("analysis_type", "ranking")
    metrics = plan.get("metrics", [])
    start_date = plan.get("start_date")
    end_date = plan.get("end_date")
    players_filter = plan.get("players", [])

    # Step 2: Load & filter data
    df = await load_box_scores_df()
    games_df = await load_games_df()

    df = df.merge(games_df[['game_id', 'date']], on='game_id', how='left', suffixes=('', '_game'))
    if 'date' not in df.columns and 'date_game' in df.columns:
        df['date'] = df['date_game']
    df['date'] = pd.to_datetime(df['date'])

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
        'wins': 'sum', 'win_pct': 'mean', 'impact_share': 'mean'
    }
    agg_dict = {k: v for k, v in agg_rules.items() if k in df.columns}
    df_agg = df.groupby('player').agg(agg_dict).reset_index()
    df_agg.rename(columns={'game_id': 'gp'}, inplace=True)

    # Per-game and per-36-minute stats for all key counting stats including 3PM
    per_game_cols = ['pts', 'ast', 'trb', 'stl', 'blk', 'tov', 'wins', 'fg3m', 'fg3a', 'fga', 'fg']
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
            ranking_results = (
                df_agg[['player', 'gp'] + [m for m in metrics if m in df_agg.columns]]
                .sort_values(primary_metric, ascending=False)
                .head(25)
                .replace([np.inf, -np.inf], np.nan)
                .fillna(0)
                .to_dict(orient='records')
            )

    return {
        "status": "ok",
        "analysis_type": analysis_type,
        "plan": plan,
        "interpreted_context": interpret_result["interpreted_context"],
        "players_data": df_agg.replace([np.inf, -np.inf], np.nan).fillna(0).to_dict(orient='records'),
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
