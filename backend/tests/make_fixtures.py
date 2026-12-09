"""Rebuild the small test fixtures from the full data files.

    python backend/tests/make_fixtures.py [path/to/nba_games.parquet path/to/nba_box_scores.parquet]

Defaults to the app's download cache (<tempdir>/nba_cache). The slice is chosen to cover cases
the tests rely on:
  - two weeks of November 2023 (~110 games), including 202311140CHO, which appears twice in
    the games table, and Nets/Suns games recorded under BRK/PHO;
  - every game on 2025-11-07, including 202511070WAS, also duplicated;
  - two games from January 1991, before box-score +/- was tracked.
"""
import os
import sys
import tempfile

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
cache = os.path.join(tempfile.gettempdir(), "nba_cache")
games_path = sys.argv[1] if len(sys.argv) > 2 else os.path.join(cache, "nba_games.parquet")
box_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(cache, "nba_box_scores.parquet")

games = pd.read_parquet(games_path)
in_window = (games["date"] >= "2023-11-06") & (games["date"] <= "2023-11-20")
on_day = games["date"] == "2025-11-07"
old = games[games["date"].dt.year == 1991].sort_values("date").head(2)
keep_ids = set(games.loc[in_window | on_day, "game_id"]) | set(old["game_id"])

games_fx = games[games["game_id"].isin(keep_ids)].reset_index(drop=True)
box = pd.read_parquet(box_path)
box_fx = box[box["game_id"].isin(keep_ids)].reset_index(drop=True)

games_fx.to_parquet(os.path.join(HERE, "fixtures", "nba_games.parquet"), index=False)
box_fx.to_parquet(os.path.join(HERE, "fixtures", "nba_box_scores.parquet"), index=False)
print(f"games: {len(games_fx)} rows, box scores: {len(box_fx)} rows")
