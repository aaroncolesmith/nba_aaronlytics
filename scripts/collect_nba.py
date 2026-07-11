#!/usr/bin/env python3
"""
collect_nba.py  —  Scrape NBA game/box-score data from basketball-reference.com and
maintain the two canonical parquet files (nba_games.parquet, nba_box_scores.parquet)
that the app and other tools consume.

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
    python scripts/collect_nba.py --data-dir ./data_branch --season 2026

Outputs (written to --data-dir):
    nba_games.parquet
    nba_box_scores.parquet
"""

import argparse
import ast
import random
import time
from datetime import date, timedelta
from io import StringIO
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
    d2["date"] = pd.to_datetime(d2["game_id"].str[:8])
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
DERIVED_COLUMNS = [
    "has_plus_minus", "missed_shots", "all_stat", "darko_lite", "ast_to_tov",
    "stocks", "net_rtg", "pts_per_shot", "ft_rate", "fg3a_rate", "floor_pct",
    "wins", "win_pct", "on_court_mp", "on_court_plus_minus", "off_mp",
    "off_court_plus_minus", "is_home", "pts_home", "pts_away", "is_b2b",
    "pts_b2b", "pts_rest", "opponent", "is_strong_def", "pts_vs_strong_def",
    "pts_vs_weak_def", "impact_share",
]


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
    fg3a = num("3pa")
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

    # Drop merge/temp helper columns that duplicate games_df fields (keep raw
    # box-score columns exactly as scraped; consumers can still join games_df for these).
    df = df.drop(columns=["winner", "home_team", "home_score", "visitor_team",
                           "visitor_score", "season", "team_game_margin",
                           "_pts", "_trb", "_ast", "_stl", "_blk"])

    return df


# ── I/O ────────────────────────────────────────────────────────────────────────
def load_existing(data_dir: Path):
    games_path = data_dir / GAMES_FILENAME
    box_path = data_dir / BOX_SCORES_FILENAME
    games_df = pd.read_parquet(games_path) if games_path.exists() else pd.DataFrame()
    box_df = pd.read_parquet(box_path) if box_path.exists() else pd.DataFrame()
    return games_df, box_df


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
    parser = argparse.ArgumentParser(description="Scrape NBA game/box-score data from basketball-reference.com")
    parser.add_argument("--data-dir", type=str, default=str(DEFAULT_DATA_DIR),
                         help="Directory containing (or to write) nba_games.parquet / nba_box_scores.parquet")
    parser.add_argument("--season", type=int, default=current_season(), help="Season year to scrape (e.g. 2026)")
    args = parser.parse_args()
    data_dir = Path(args.data_dir)

    print(f"\n=== NBA Data Collector: season={args.season} data_dir={data_dir} ===\n")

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
