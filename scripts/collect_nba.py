#!/usr/bin/env python3
"""
collect_nba.py  —  Build the two canonical parquet files (nba_games.parquet,
nba_box_scores.parquet) that the app and other tools consume.

Default (--source bbref): download the raw BBRef-native files from the bbref repo, which
already scrapes basketball-reference daily, and add the derived-stat columns. Legacy
(--source scrape): scrape basketball-reference.com directly, as below.

Ported from the standalone `bbref` repo (github.com/aaroncolesmith/bbref). Scraping
logic (get_season / get_box_score / proxy handling) is preserved as-is. What's new
here is a block of *additive* per-game derived stat columns (DARKO Lite, on/off net
rating, home/away & rest & opponent-strength splits, impact share, etc.) that used to
be recomputed on every request in backend/main.py's load_box_scores_df(). Since those
are all pure functions of a game's own box score + result (no request-scoped inputs),
they're computed once here instead.

IMPORTANT: this script only ever *adds* new columns and *appends* new rows — it never
renames, mutates, or drops any BBRef-native column, and never filters rows. Other
tools consume these files directly with their original schema; anything destructive
here would silently break them.

Usage:
    python scripts/collect_nba.py --data-dir /path/to/data-branch-checkout
    python scripts/collect_nba.py --source scrape --data-dir ./data_branch --season 2026

Outputs (written to --data-dir):
    nba_games.parquet
    nba_box_scores.parquet
"""

import argparse
import ast
import random
import time
from datetime import date, timedelta
from io import BytesIO, StringIO
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from bs4 import BeautifulSoup

# ── Paths ─────────────────────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_DATA_DIR = REPO_ROOT / "data_branch"

GAMES_FILENAME = "nba_games.parquet"
BOX_SCORES_FILENAME = "nba_box_scores.parquet"

# Raw (BBRef-native) data source for --source bbref (the default).
BBREF_RAW_BASE = "https://github.com/aaroncolesmith/bbref/raw/refs/heads/main/data"

# Raw numeric columns as scraped from basketball-reference box scores.
NUM_COLS = [
    "mp", "fg", "fga", "fg_pct", "3p", "3pa", "3p_pct", "ft",
    "fta", "ft_pct", "orb", "drb", "trb", "ast", "stl", "blk", "tov", "pf",
    "pts", "+/-", "ts_pct", "efg_pct", "3par", "ftr", "orb_pct", "drb_pct",
    "trb_pct", "ast_pct", "stl_pct", "blk_pct", "tov_pct", "usg_pct",
    "ortg", "drtg", "bpm",
]


def current_season() -> int:
    """NBA season label (e.g. Oct 2025-Jun 2026 is season 2026)."""
    today = date.today()
    return today.year + 1 if today.month >= 10 else today.year


# ── Games schedule scraping ─────────────────────────────────────────────────────
def get_season(season: int) -> pd.DataFrame:
    playoffs = False

    game_id = []
    game_url = []
    visitor_team = []
    home_team = []
    visitor_score = []
    home_score = []

    months = ["October", "November", "December", "January", "February", "March",
              "April", "May", "June", "July"]
    if season == 2020:
        months = ["October-2019", "November", "December", "January", "February", "March",
                  "July", "August", "September", "October-2020"]
    df = pd.DataFrame()
    for month in months:
        r = requests.get(f"https://www.basketball-reference.com/leagues/NBA_{season}_games-{month.lower()}.html")
        if r.status_code == 200:
            soup = BeautifulSoup(r.content, "html.parser")
            table = soup.find("table", attrs={"id": "schedule"})
            if table:
                month_df = pd.read_html(StringIO(str(table)))[0]
                for row in table.find_all("tr"):
                    try:
                        if "csk" in str(row):
                            game_id.append(str(row).split('csk="')[1].split('"')[0])
                            game_url.append(str(row).split('data-stat="box_score_text"><a href="')[1].split('"')[0])
                            visitor_team.append(str(row).split('data-stat="visitor_team_name"><a href="/teams/')[1].split("/")[0])
                            home_team.append(str(row).split('data-stat="home_team_name"><a href="/teams/')[1].split("/")[0])
                            visitor_score.append(str(row).split('data-stat="visitor_pts">')[1].split("<")[0])
                            home_score.append(str(row).split('data-stat="home_pts">')[1].split("<")[0])
                    except Exception:
                        pass
                df = pd.concat([df, month_df])

    df = df.reset_index()

    cols_to_remove = [i for i in df.columns if "Unnamed" in i]
    cols_to_remove += [i for i in df.columns if "Start" in i]
    cols_to_remove += [i for i in df.columns if "Attend" in i]
    cols_to_remove += [i for i in df.columns if "Arena" in i]
    cols_to_remove += [i for i in df.columns if "LOG" in i]
    cols_to_remove += ["index"]
    df = df.drop(cols_to_remove, axis=1)
    df.columns = ["DATE", "VISITOR", "VISITOR_PTS", "HOME", "HOME_PTS", "NOTES"]

    if season == 2020:
        df = df[df["DATE"] != "Playoffs"]
        df["DATE"] = df["DATE"].apply(lambda x: pd.to_datetime(x))
        df = df.sort_values(by="DATE")
        df = df.reset_index().drop("index", axis=1)
        playoff_loc = df[df["DATE"] == pd.to_datetime("2020-08-17")].head(n=1)
        playoff_index = playoff_loc.index[0] if len(playoff_loc.index) > 0 else len(df)
        playoff_date = df.iloc[playoff_index + 1].DATE
        df = df[playoff_index:] if playoffs else df[:playoff_index]
    else:
        if season == 1953:
            df.drop_duplicates(subset=["DATE", "HOME", "VISITOR"], inplace=True)
        playoff_loc = df[df["DATE"] == "Playoffs"]
        playoff_loc = df[df["NOTES"] == "Play-In Game"]
        playoff_index = playoff_loc.index[0] if len(playoff_loc.index) > 0 else len(df)
        if season == 1980:
            playoff_date = pd.to_datetime("1980-04-02")
        if season == 2021:
            playoff_date = pd.to_datetime("2021-05-17")
        else:
            try:
                playoff_date = df.iloc[playoff_index + 1].DATE
            except Exception:
                playoff_date = pd.to_datetime(df.DATE).max() + timedelta(days=1)
        df = df[playoff_index + 1:] if playoffs else df[:playoff_index]
        df["DATE"] = df["DATE"].apply(lambda x: pd.to_datetime(x))

    d2 = pd.DataFrame({
        "game_id": game_id[:len(game_url)],
        "game_url": game_url,
        "visitor_team": visitor_team,
        "visitor_score": visitor_score,
        "home_team": home_team,
        "home_score": home_score,
        "season": season,
    })
    if d2.empty:
        # No played games yet (e.g. early October, before the season tips off): an empty
        # game_id list becomes a float64 column and .str below would raise.
        return d2.assign(date=pd.Series(dtype="datetime64[ns]"), game_type=pd.Series(dtype="object"))
    d2["date"] = pd.to_datetime(d2["game_id"].astype(str).str[:8])
    d2.loc[d2.date >= playoff_date, "game_type"] = "Playoffs"
    d2.loc[d2.date < playoff_date, "game_type"] = "Regular Season"

    return d2


# ── Box score scraping ───────────────────────────────────────────────────────────
def get_proxy():
    r = requests.get("https://www.us-proxy.org/")
    soup = BeautifulSoup(r.content, "html.parser")
    table = soup.find_all("table")[0]
    df = pd.read_html(StringIO(str(table)))[0]
    i = random.randint(0, df.index.size - 3)
    proxy_string = "{'http': '" + df.loc[i]["IP Address"] + ":" + df.loc[i]["Port"].astype("str") + "'}"
    return ast.literal_eval(proxy_string)


def get_box_score(game_id: str, visiting_team: str, home_team: str) -> pd.DataFrame:
    proxy = get_proxy()
    url = "https://www.basketball-reference.com/boxscores/" + game_id + ".html"

    sleep_time = 2.0 + np.random.uniform(1, 6) + np.random.uniform(0, 1)
    time.sleep(sleep_time)

    df = pd.DataFrame()
    r = requests.get(url, proxies=proxy)

    if r.status_code == 429:
        hold_for = r.headers.get("retry-after")
        time.sleep(int(hold_for) + 10)
        r = requests.get(url, proxies=proxy)

    d = pd.read_html(r.content)
    for i in range(len(d)):
        try:
            d[i].columns = d[i].columns.droplevel()
        except Exception:
            pass

    df = pd.concat([df, pd.merge(d[0], d[int((len(d) / 2) - 1)])], sort=False)
    df["team"] = visiting_team
    df = pd.concat([df, pd.merge(d[int((len(d) / 2))], d[int((len(d)) - 1)])], sort=False)
    df.loc[df.team.isnull(), "team"] = home_team

    try:
        df = df.loc[df.Starters != "Team Totals"]
        df = df.loc[df.Starters != "Reserves"]
    except Exception:
        df = df.loc[df.Player != "Team Totals"]
        df = df.loc[df.Player != "Reserves"]

    df = df.loc[df.MP != "Did Not Play"]
    df = df.loc[df.MP != "Did Not Dress"]
    df = df.loc[df.MP != "Not With Team"]
    df = df.loc[df.MP != "DNP"]
    df = df.reset_index(drop=True)

    if df[["MP"]].isnull().all()["MP"] != True:  # noqa: E712
        try:
            df["MP"] = round(pd.to_timedelta("00:" + df["MP"]).astype("timedelta64[s]").astype(int) / 60, 2)
        except Exception:
            df["MP"] = df.MP.str.replace(":", ".")

    df["game_id"] = url[-17:].replace(".html", "")
    df.rename(columns={"Starters": "player"}, inplace=True)
    df["date"] = pd.to_datetime(df["game_id"].str[:8])

    df.columns = [x.lower() for x in df.columns]
    df.columns = [x.replace("%", "_pct") for x in df.columns]

    return df


def fetch_missing_box_scores(games_df: pd.DataFrame, box_df: pd.DataFrame) -> pd.DataFrame:
    """Scrape box scores only for games not already present in box_df."""
    counts = box_df.groupby("game_id").size().to_frame("cnt").reset_index() if len(box_df) else pd.DataFrame(columns=["game_id", "cnt"])
    missing = pd.merge(games_df, counts, how="left", on="game_id").query("cnt.isnull()")
    # Only attempt games that have already been played (schedule includes future games with no score yet)
    missing = missing[missing["visitor_score"].notna() & missing["home_score"].notna()]

    print(f"  {len(missing)} games missing box scores")
    new_scores = []
    for i, r in missing.iterrows():
        print(f"  [{i}] fetching box score for {r['game_id']}...")
        try:
            new_scores.append(get_box_score(r["game_id"], r["visitor_team"], r["home_team"]))
        except Exception as e:
            print(f"    failed: {e}")
    if not new_scores:
        return box_df
    return pd.concat([box_df, *new_scores], ignore_index=True, sort=False)


# ── Additive derived-stat computation ────────────────────────────────────────────
# All new column names below are chosen to avoid colliding with any BBRef-native
# raw column (which are left untouched). Working copies of raw columns used only
# for computation are local variables, never written back to the raw columns.
#
# This exact list of names is what this function adds to df — kept explicit (rather
# than diffing before/after) so it can also be used to strip a previous run's derived
# columns before recomputing (see DERIVED_COLUMNS usage below). This script re-runs
# daily against its own prior output, so box_df already carries these columns from
# the last run; without stripping them first, the later merges below would collide
# with the same-named existing columns and pandas would silently suffix them
# (e.g. is_b2b -> is_b2b_x/is_b2b_y) instead of overwriting, breaking every column
# reference downstream.
#
# "gmsc" is the one deliberate exception to "never drops a BBRef-native column" above:
# unlike pts/ast/etc. it's already a BBRef-computed derived stat, not a raw measurement,
# and older box scores are frequently missing it entirely even though every input the
# Hollinger formula needs is present. Recomputing it ourselves here (and stripping
# whatever BBRef/a prior run supplied first) gives 100% coverage and one consistent
# formula across the whole dataset instead of a patchwork of BBRef's value where present
# and nothing where it isn't.
DERIVED_COLUMNS = [
    "has_plus_minus", "missed_shots", "all_stat", "darko_lite", "ast_to_tov",
    "stocks", "net_rtg", "pts_per_shot", "ft_rate", "fg3a_rate", "floor_pct",
    "wins", "win_pct", "on_court_mp", "on_court_plus_minus", "off_mp",
    "off_court_plus_minus", "is_home", "pts_home", "pts_away", "is_b2b",
    "pts_b2b", "pts_rest", "opponent", "is_strong_def", "pts_vs_strong_def",
    "pts_vs_weak_def", "impact_share", "gmsc",
    "off_win_shares", "def_win_shares", "win_shares",
]


def compute_season_context(box_df: pd.DataFrame, games_df: pd.DataFrame):
    """Team-season and league-season aggregates needed for Win Shares (pace, offensive/
    defensive rating, rebound rate, league points-per-possession). Win Shares — unlike
    every other stat in this file — isn't a pure function of one game's own box score; it
    needs season-level team/league context too. Built once per collector run from the same
    box scores/schedule already being collected here, so no new scrape targets are needed.

    Returns (team_season_df indexed by [season, team], league_season_df indexed by [season]).
    """
    def num(frame, col):
        return pd.to_numeric(frame[col], errors="coerce").fillna(0) if col in frame.columns else pd.Series(0, index=frame.index)

    d = box_df.copy()
    for raw, tmp in [("fga", "_fga"), ("fg", "_fg"), ("fta", "_fta"), ("ft", "_ft"),
                      ("orb", "_orb"), ("drb", "_drb"), ("tov", "_tov"), ("pts", "_pts"),
                      ("mp", "_mp"), ("blk", "_blk")]:
        d[tmp] = num(d, raw)

    # Minutes aren't recorded per-player in bbref's box scores for most of the 1950s-60s
    # (mp is NaN for the large majority of rows in those seasons). num()'s fillna(0) makes
    # mp_season for those team-seasons collapse to near-zero, which later blows up
    # def_win_shares' mp_numeric/mp_season ratio into wild outliers. Track completeness here
    # so add_derived_stats can suppress DWS for team-seasons where mp data isn't usable.
    d["_mp_present"] = d["mp"].notna().astype(int) if "mp" in d.columns else 0
    d["_row"] = 1

    # Per-game team totals (own box score, summed across the players who played)
    tmp_cols = ["_fga", "_fg", "_fta", "_ft", "_orb", "_drb", "_tov", "_pts", "_mp", "_blk",
                "_mp_present", "_row"]
    team_game = d.groupby(["game_id", "team"])[tmp_cols].sum().reset_index()

    g = games_df.drop_duplicates(subset=["game_id"], keep="last").copy()
    team_game = team_game.merge(
        g[["game_id", "season", "home_team", "visitor_team"]], on="game_id", how="left"
    )
    team_game["opponent"] = np.where(
        team_game["team"] == team_game["home_team"], team_game["visitor_team"], team_game["home_team"]
    )
    team_game = team_game.drop(columns=["home_team", "visitor_team"])

    # Opponent's own per-game totals, joined back onto each team-game row (needed for the
    # pace/possession estimate and defensive-rebound-rate below)
    opp_game = team_game[["game_id", "team", "_fga", "_fg", "_fta", "_tov", "_orb", "_drb", "_pts"]].rename(
        columns={"team": "opponent", "_fga": "opp_fga", "_fg": "opp_fg", "_fta": "opp_fta",
                 "_tov": "opp_tov", "_orb": "opp_orb", "_drb": "opp_drb", "_pts": "opp_pts"}
    )
    team_game = team_game.merge(opp_game, on=["game_id", "opponent"], how="left")

    # Standard pace/possession estimate (average of each side's own estimate)
    def poss_estimate(fga, fta, orb, opp_drb, fg, tov):
        return fga + 0.4 * fta - 1.07 * (orb / (orb + opp_drb).replace(0, 1)) * (fga - fg) + tov

    team_game["poss"] = 0.5 * (
        poss_estimate(team_game["_fga"], team_game["_fta"], team_game["_orb"], team_game["opp_drb"], team_game["_fg"], team_game["_tov"]) +
        poss_estimate(team_game["opp_fga"], team_game["opp_fta"], team_game["opp_orb"], team_game["_drb"], team_game["opp_fg"], team_game["opp_tov"])
    )

    # Sum per-game team totals up to team-season
    season_sum_cols = ["_fga", "_fg", "_fta", "_ft", "_orb", "_drb", "_tov", "_pts", "_mp",
                        "_blk", "opp_fga", "opp_fg", "opp_orb", "opp_pts", "opp_tov", "poss",
                        "_mp_present", "_row"]
    team_season_df = team_game.groupby(["season", "team"])[season_sum_cols].sum().reset_index()
    team_season_df = team_season_df.rename(columns={c: c.lstrip("_") + "_season" for c in season_sum_cols})

    team_season_df["team_pace"] = 48 * team_season_df["poss_season"] / (team_season_df["mp_season"] / 5).replace(0, 1)
    team_season_df["team_ortg"] = 100 * team_season_df["pts_season"] / team_season_df["poss_season"].replace(0, 1)
    team_season_df["team_drtg"] = 100 * team_season_df["opp_pts_season"] / team_season_df["poss_season"].replace(0, 1)
    team_season_df["team_drb_pct"] = team_season_df["drb_season"] / (team_season_df["drb_season"] + team_season_df["opp_orb_season"]).replace(0, 1)
    team_season_df["team_def_fg_pct"] = team_season_df["opp_fg_season"] / team_season_df["opp_fga_season"].replace(0, 1)
    # At least 80% of this team-season's box-score rows need real minutes for mp_season to
    # be a trustworthy denominator (see comment above on _mp_present).
    team_season_df["mp_reliable"] = (team_season_df["mp_present_season"] / team_season_df["row_season"].replace(0, 1)) >= 0.8

    # League-season: pool every team-game row for that season (not team_season_df, which is
    # already collapsed to one row per team — counting *that* would undercount team-games by
    # ~80x, one per team instead of one per team per game, wrecking league_ppg's scale).
    # Each game contributes two team-game rows (one per side), which is exactly the right
    # weighting for a league average — every team-game participation counts once.
    league_season_df = team_game.groupby("season").agg(
        league_pts=("_pts", "sum"),
        league_poss=("poss", "sum"),
        league_mp=("_mp", "sum"),
        team_games=("game_id", "count"),
    ).reset_index()
    league_season_df["league_ppp"] = league_season_df["league_pts"] / league_season_df["league_poss"].replace(0, 1)
    league_season_df["league_ppg"] = league_season_df["league_pts"] / league_season_df["team_games"].replace(0, 1)
    league_season_df["league_pace"] = 48 * league_season_df["league_poss"] / (league_season_df["league_mp"] / 5).replace(0, 1)

    return team_season_df, league_season_df


def add_derived_stats(box_df: pd.DataFrame, games_df: pd.DataFrame) -> pd.DataFrame:
    # Reset to a clean 0..n-1 index so the working Series computed below (pts, trb,
    # ...) stay positionally aligned with df across the several left-merges that
    # follow (each merge emits a fresh RangeIndex in the same row order). Also drop
    # any derived columns from a previous run (see DERIVED_COLUMNS comment above).
    df = box_df.drop(columns=[c for c in DERIVED_COLUMNS if c in box_df.columns])
    df = df.reset_index(drop=True).copy()

    # Local, zero-filled numeric copies of raw columns (mirrors the app's existing
    # fillna(0) convention for early eras where advanced stats weren't tracked) —
    # used only to compute the new columns below; raw columns are left untouched.
    def num(col):
        return pd.to_numeric(df[col], errors="coerce").fillna(0) if col in df.columns else pd.Series(0, index=df.index)

    pts, fga, fg, fta, ft, tov, ast, trb, stl, blk = (
        num("pts"), num("fga"), num("fg"), num("fta"), num("ft"), num("tov"),
        num("ast"), num("trb"), num("stl"), num("blk"),
    )
    orb, drb, pf = num("orb"), num("drb"), num("pf")
    fg3a, fg3m = num("3pa"), num("3p")
    bpm, ortg, drtg, usg_pct, ts_pct, ast_pct, trb_pct, stl_pct, blk_pct, tov_pct = (
        num("bpm"), num("ortg"), num("drtg"), num("usg_pct"), num("ts_pct"),
        num("ast_pct"), num("trb_pct"), num("stl_pct"), num("blk_pct"), num("tov_pct"),
    )

    # Cleaned plus/minus: raw "+/-" is a string like "+12"/"-5"; box-score +/- wasn't
    # tracked league-wide until the mid-90s, so missing values must stay missing
    # rather than default to 0 (defaulting would corrupt the on/off net rating below).
    plus_minus_clean = pd.to_numeric(
        df["+/-"].astype(str).str.replace("+", "", regex=False), errors="coerce"
    ) if "+/-" in df.columns else pd.Series(np.nan, index=df.index)
    df["has_plus_minus"] = plus_minus_clean.notna()
    plus_minus = plus_minus_clean.fillna(0)

    df["missed_shots"] = (fga - fg) + (fta - ft)
    df["all_stat"] = pts + trb + ast
    # Game Score (Hollinger). See DERIVED_COLUMNS comment above for why this is always
    # recomputed here rather than trusting BBRef's own (frequently missing) gmsc column.
    df["gmsc"] = (
        pts + 0.4 * fg - 0.7 * fga - 0.4 * (fta - ft) + 0.7 * orb + 0.3 * drb +
        stl + 0.7 * ast + 0.7 * blk - 0.4 * pf - tov
    )
    df["darko_lite"] = (
        0.25 * bpm + 0.20 * (ortg - drtg) + 0.15 * usg_pct + 0.15 * ts_pct +
        0.10 * ast_pct + 0.10 * trb_pct + 0.05 * stl_pct + 0.05 * blk_pct - 0.05 * tov_pct
    )
    df["ast_to_tov"] = np.where(tov == 0, ast, ast / tov)
    df["stocks"] = stl + blk
    df["net_rtg"] = ortg - drtg
    df["pts_per_shot"] = np.where(fga == 0, 0, pts / fga)
    df["ft_rate"] = np.where(fga == 0, 0, fta / fga)
    df["fg3a_rate"] = np.where(fga == 0, 0, fg3a / fga)
    floor_denominator = fga + tov + 0.44 * fta
    df["floor_pct"] = np.where(floor_denominator == 0, 0, (fg + ft * 0.44) / floor_denominator)

    # --- Game-context-dependent stats (need games_df) ---
    # BBRef occasionally revises a box score's final score after initial posting,
    # leaving two rows with the same game_id but different scores in games_df (this
    # is preserved as-is in the output file — see the dedup comment in main()). For
    # this merge specifically, duplicate game_ids would fan out box_df's row count
    # (each box-score row would match every duplicate games_df row), so dedupe to one
    # row per game_id here, preferring the later-scraped (likely corrected) row.
    g = games_df.drop_duplicates(subset=["game_id"], keep="last").copy()
    g["winner"] = np.where(g["home_score"] > g["visitor_score"], g["home_team"], g["visitor_team"])

    df = df.merge(
        g[["game_id", "winner", "home_team", "home_score", "visitor_team", "visitor_score", "season"]],
        on="game_id", how="left",
    )

    df["wins"] = (df["team"] == df["winner"]).astype(int)
    df["win_pct"] = df["wins"]

    df["team_game_margin"] = np.where(
        df["team"] == df["home_team"],
        df["home_score"] - df["visitor_score"],
        df["visitor_score"] - df["home_score"],
    )
    team_total_mp = df.groupby(["game_id", "team"])["mp"].transform(lambda s: pd.to_numeric(s, errors="coerce").fillna(0).sum())
    game_length_min = team_total_mp / 5.0
    mp_numeric = pd.to_numeric(df["mp"], errors="coerce").fillna(0)

    df["on_court_mp"] = np.where(df["has_plus_minus"], mp_numeric, np.nan)
    df["on_court_plus_minus"] = np.where(df["has_plus_minus"], plus_minus, np.nan)
    df["off_mp"] = np.where(df["has_plus_minus"], (game_length_min - mp_numeric).clip(lower=0), np.nan)
    df["off_court_plus_minus"] = np.where(df["has_plus_minus"], df["team_game_margin"] - plus_minus, np.nan)

    df["is_home"] = df["team"] == df["home_team"]
    df["pts_home"] = np.where(df["is_home"], pts, np.nan)
    df["pts_away"] = np.where(~df["is_home"], pts, np.nan)

    home_sched = g[["game_id", "date", "home_team"]].rename(columns={"home_team": "team"})
    away_sched = g[["game_id", "date", "visitor_team"]].rename(columns={"visitor_team": "team"})
    team_schedule = pd.concat([home_sched, away_sched], ignore_index=True)
    team_schedule["date"] = pd.to_datetime(team_schedule["date"])
    team_schedule = team_schedule.sort_values(["team", "date"])
    team_schedule["days_rest"] = team_schedule.groupby("team")["date"].diff().dt.days - 1
    team_schedule["is_b2b"] = team_schedule["days_rest"] <= 0

    df = df.merge(team_schedule[["game_id", "team", "is_b2b"]], on=["game_id", "team"], how="left")
    df["is_b2b"] = df["is_b2b"].fillna(False)
    df["pts_b2b"] = np.where(df["is_b2b"], pts, np.nan)
    df["pts_rest"] = np.where(~df["is_b2b"], pts, np.nan)

    home_allowed = g[["game_id", "season", "home_team"]].rename(columns={"home_team": "team"})
    home_allowed["pts_allowed"] = g["visitor_score"]
    away_allowed = g[["game_id", "season", "visitor_team"]].rename(columns={"visitor_team": "team"})
    away_allowed["pts_allowed"] = g["home_score"]
    team_defense = pd.concat([home_allowed, away_allowed], ignore_index=True)
    season_team_def = team_defense.groupby(["season", "team"])["pts_allowed"].mean().reset_index()
    season_team_def["is_strong_def"] = (
        season_team_def["pts_allowed"] <= season_team_def.groupby("season")["pts_allowed"].transform("median")
    )

    df["opponent"] = np.where(df["team"] == df["home_team"], df["visitor_team"], df["home_team"])
    df = df.merge(
        season_team_def[["season", "team", "is_strong_def"]].rename(columns={"team": "opponent"}),
        on=["season", "opponent"], how="left",
    )
    df["pts_vs_strong_def"] = np.where(df["is_strong_def"] == True, pts, np.nan)  # noqa: E712
    df["pts_vs_weak_def"] = np.where(df["is_strong_def"] == False, pts, np.nan)  # noqa: E712

    # Team totals for impact share: use temp columns so groupby().transform('sum')
    # aggregates the zero-filled working copies, not the raw (possibly NaN) columns.
    df["_pts"], df["_trb"], df["_ast"], df["_stl"], df["_blk"] = pts, trb, ast, stl, blk
    team_sums = df.groupby(["game_id", "team"])[["_pts", "_trb", "_ast", "_stl", "_blk"]].transform("sum")
    numerator = pts + trb + ast + stl + blk
    denominator = team_sums["_pts"] + team_sums["_trb"] + team_sums["_ast"] + team_sums["_stl"] + team_sums["_blk"]
    df["impact_share"] = numerator / denominator.replace(0, 1)

    # --- Win Shares (OWS/DWS/WS), per game-row --------------------------------------
    # See scripts/collect_nba.py plan / DERIVED_COLUMNS comment: unlike everything above,
    # Win Shares needs team-season and league-season context (pace, ratings, rebound rate),
    # not just this game's own box score. This computes a per-game OWS/DWS contribution
    # (using this game's box stats + that season's team/league context) rather than a true
    # season-total, so that summing a player's rows over any date range - exactly like every
    # other summed stat in this app - gives that range's Win Shares. Formula reconstructed
    # from the public Dean Oliver / Justin Kubatko methodology (basketball-reference.com
    # blocks automated fetches, so this wasn't verified against the source page directly -
    # validate against a season of known real win-share totals before trusting this).
    team_season_df, league_season_df = compute_season_context(box_df, games_df)
    df = df.merge(team_season_df, on=["season", "team"], how="left")
    df = df.merge(league_season_df[["season", "league_ppp", "league_ppg"]], on="season", how="left")

    # This game's own team totals (distinct from the team-SEASON totals just merged in)
    df["_fga"], df["_ft"] = fga, ft
    team_game_sums = df.groupby(["game_id", "team"])[["_fga", "_ft"]].transform("sum")
    team_fga, team_ft = team_game_sums["_fga"], team_game_sums["_ft"]
    team_pts_game = df.groupby(["game_id", "team"])["_pts"].transform("sum")

    # Full FG credit, undiscounted. An earlier version of this applied a "Qast"
    # assisted-shot discount here (crediting less of a made shot's value to the scorer
    # when a teammate's assist, rather than individual shot creation, set it up) — but
    # validated against bbref's own already-scraped `ortg` column (ORTG = 100*PProd/Poss
    # is bbref's own definition, so it backs out their real Points Produced for these
    # exact games with no scraping needed), that discount was the dominant source of
    # error: it pulled the mean PProd ratio (ours / bbref's real value) down to 0.78,
    # worst for exactly the highest-usage stars (0.5-0.65 for 50+ point games). Dropping
    # it brought the mean ratio to 0.92, distribution centered much closer to 1.0.
    pprod_fg = 2 * (fg + 0.5 * fg3m)
    pprod_ast = 0.5 * np.where(
        (team_fga - fga) == 0, 0,
        ((team_pts_game - team_ft) - (pts - ft)) / (2 * (team_fga - fga))
    ) * ast
    pprod_orb = orb * (df["pts_season"] / df["poss_season"].replace(0, 1))
    # Made free throws credited directly - PProd_FG only covers field goals and
    # PProd_AST explicitly excludes FT from its redistribution, so without this term
    # free-throw points were being dropped from Points Produced entirely. This was the
    # single biggest remaining error: adding it moved the mean PProd-vs-bbref-ORTG ratio
    # from 0.92 to 1.04 (validated the same way as the Qast fix above).
    pprod_ft = ft
    pprod = pprod_fg + pprod_ast + pprod_orb + pprod_ft

    possessions_used = fga + 0.44 * fta + tov  # same estimate used for floor_pct above
    marginal_offense = pprod - 0.92 * df["league_ppp"] * possessions_used
    df["off_win_shares"] = marginal_offense / (0.32 * df["league_ppg"]).replace(0, 1)

    # Defensive Win Shares
    fmwt = (df["opp_fga_season"] * df["team_def_fg_pct"]) / (
        df["opp_fga_season"] * df["team_def_fg_pct"] + df["opp_tov_season"]
    ).replace(0, 1)
    stops1 = stl + blk * fmwt + drb * (1 - fmwt)
    stops2 = (
        (df["opp_fga_season"] - df["opp_fg_season"] - df["blk_season"]) / df["mp_season"].replace(0, 1)
        * mp_numeric * df["team_drb_pct"] * (1 - fmwt)
    )
    stops = stops1 + stops2
    stop_pct_raw = np.where(mp_numeric == 0, 0, (stops * df["mp_season"]) / (df["poss_season"] * mp_numeric).replace(0, 1))
    # Empirical calibration: algebraically solving "what Stop% would reproduce bbref's own
    # (already-scraped) drtg column exactly" for the 2023-24 season and regressing that
    # against stop_pct_raw gives this fit (R^2=0.27 - real signal, not a full recovery of
    # bbref's exact Stop% definition, which is evidently a different, wider-spread quantity
    # than the bounded 0-1 "fraction of team stops" computed above). Flagged as the
    # remaining weak point in this formula - see Win Shares plan/PR notes.
    stop_pct = -0.6507 + 2.3743 * stop_pct_raw
    ind_drtg = df["team_drtg"] + 0.2 * (100 * df["league_ppp"] * (1 - stop_pct) - df["team_drtg"])

    def_poss_share = (mp_numeric / df["mp_season"].replace(0, 1)) * df["poss_season"]
    points_allowed = (ind_drtg / 100) * def_poss_share
    marginal_defense = def_poss_share * 1.08 * df["league_ppp"] - points_allowed
    def_win_shares_raw = marginal_defense / (0.32 * df["league_ppg"]).replace(0, 1)
    # Suppress DWS for team-seasons where mp_season isn't a trustworthy denominator (mostly
    # 1950s-60s box scores missing minutes) - otherwise mp_numeric/mp_season blows up into
    # wild per-game outliers (seen up to +/-190 in backtesting) instead of a plausible
    # per-game magnitude. OWS doesn't depend on minutes, so it's unaffected.
    df["def_win_shares"] = np.where(df["mp_reliable"].fillna(False), def_win_shares_raw, 0.0)

    # Belt-and-suspenders clamp: no single game should be worth more than a couple of wins
    # by either formula. Guards against any other data-quality gap across 75+ seasons of
    # historical box scores corrupting career/season sums via a "sum" aggregation.
    df["off_win_shares"] = df["off_win_shares"].clip(-1.5, 1.5)
    df["def_win_shares"] = df["def_win_shares"].clip(-1.5, 1.5)
    df["win_shares"] = df["off_win_shares"] + df["def_win_shares"]

    # Drop merge/temp helper columns that duplicate games_df fields (keep raw
    # box-score columns exactly as scraped; consumers can still join games_df for these).
    season_context_cols = [c for c in team_season_df.columns if c not in ("season", "team")]
    df = df.drop(columns=["winner", "home_team", "home_score", "visitor_team",
                           "visitor_score", "season", "team_game_margin",
                           "_pts", "_trb", "_ast", "_stl", "_blk",
                           "_fga", "_ft",
                           "league_ppp", "league_ppg"] + season_context_cols)

    return df


# ── I/O ────────────────────────────────────────────────────────────────────────
def load_existing(data_dir: Path):
    games_path = data_dir / GAMES_FILENAME
    box_path = data_dir / BOX_SCORES_FILENAME
    games_df = pd.read_parquet(games_path) if games_path.exists() else pd.DataFrame()
    box_df = pd.read_parquet(box_path) if box_path.exists() else pd.DataFrame()
    return games_df, box_df


def load_from_bbref():
    """Download the raw games/box-score parquet files from the bbref repo, which already
    scrapes basketball-reference daily (and feeds other tools too). Using it as the raw
    source means this repo no longer runs a second, duplicate scraper — we only add the
    derived-stat columns on top. bbref's files carry the same BBRef-native schema this
    script's scraper produces (plus a `player_id` column, kept as-is)."""
    frames = []
    for filename in (GAMES_FILENAME, BOX_SCORES_FILENAME):
        url = f"{BBREF_RAW_BASE}/{filename}"
        print(f"  Downloading {url}")
        r = requests.get(url, timeout=300)
        r.raise_for_status()
        frames.append(pd.read_parquet(BytesIO(r.content)))
    return frames[0], frames[1]


def write_outputs(data_dir: Path, games_df: pd.DataFrame, box_df: pd.DataFrame):
    data_dir.mkdir(parents=True, exist_ok=True)
    games_path = data_dir / GAMES_FILENAME
    box_path = data_dir / BOX_SCORES_FILENAME

    pq.write_table(pa.Table.from_pandas(games_df, preserve_index=False), games_path, compression="BROTLI")
    pq.write_table(pa.Table.from_pandas(box_df, preserve_index=False), box_path, compression="BROTLI")

    print(f"\n  Wrote {games_path}  ({len(games_df)} rows)")
    print(f"  Wrote {box_path}  ({len(box_df)} rows)")


# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Build NBA game/box-score parquet files with derived stats")
    parser.add_argument("--data-dir", type=str, default=str(DEFAULT_DATA_DIR),
                         help="Directory containing (or to write) nba_games.parquet / nba_box_scores.parquet")
    parser.add_argument("--source", choices=["bbref", "scrape"], default="bbref",
                         help="bbref (default): pull raw data from the bbref repo and add derived stats. "
                              "scrape: legacy mode, scrape basketball-reference.com directly.")
    parser.add_argument("--season", type=int, default=current_season(),
                         help="Season year to scrape (e.g. 2026); --source scrape only")
    args = parser.parse_args()
    data_dir = Path(args.data_dir)

    if args.source == "bbref":
        print(f"\n=== NBA Data Collector: source=bbref data_dir={data_dir} ===\n")
        print("[1/2] Downloading raw data from bbref...")
        games_df, box_df = load_from_bbref()
        box_df[NUM_COLS] = box_df[NUM_COLS].apply(pd.to_numeric, errors="coerce")
        print(f"  Games: {len(games_df)} (latest {games_df['date'].max()}), box score rows: {len(box_df)}")
        print("\n[2/2] Computing derived stat columns...")
        box_df = add_derived_stats(box_df, games_df)
        write_outputs(data_dir, games_df, box_df)
        print("\nDone.")
        return

    print(f"\n=== NBA Data Collector: source=scrape season={args.season} data_dir={data_dir} ===\n")

    print("[1/4] Loading existing data...")
    games_df, box_df = load_existing(data_dir)
    print(f"  Existing games: {len(games_df)}, existing box score rows: {len(box_df)}")

    print(f"\n[2/4] Fetching {args.season} season schedule...")
    season_games = get_season(args.season)
    games_df = pd.concat([games_df, season_games]).reset_index(drop=True)
    games_df["visitor_score"] = pd.to_numeric(games_df["visitor_score"], errors="coerce")
    games_df["home_score"] = pd.to_numeric(games_df["home_score"], errors="coerce")
    # Full-row dedup (not subset=game_id): BBRef occasionally revises a box score's
    # final score after initial posting, producing two rows with the same game_id but
    # different scores. Deduping on game_id alone would arbitrarily pick one instead of
    # preferring the correction, so this matches the original bbref.py behavior of
    # only collapsing true exact-duplicate rows and leaving score corrections as-is.
    games_df = games_df.drop_duplicates().reset_index(drop=True)
    print(f"  Total games: {len(games_df)}")

    print("\n[3/4] Fetching missing box scores...")
    box_df = fetch_missing_box_scores(games_df, box_df)
    box_df[NUM_COLS] = box_df[NUM_COLS].apply(pd.to_numeric, errors="coerce")
    print(f"  Total box score rows: {len(box_df)}")

    print("\n[4/4] Computing derived stat columns...")
    box_df = add_derived_stats(box_df, games_df)

    write_outputs(data_dir, games_df, box_df)
    print("\nDone.")


if __name__ == "__main__":
    main()
