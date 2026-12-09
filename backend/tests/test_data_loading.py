import asyncio

import pandas as pd

import main

DUPLICATED_GAMES = ["202311140CHO", "202511070WAS"]


def test_games_table_maps_team_codes_and_dedupes(raw_games):
    games = asyncio.run(main.load_games_df())
    teams = set(games["home_team"]) | set(games["visitor_team"])
    assert "Nets" in teams and "Suns" in teams
    assert not teams & {"BRK", "PHO", "CHO"}
    assert games["game_id"].is_unique
    # the fixture really does contain the duplicates being removed
    assert raw_games["game_id"].isin(DUPLICATED_GAMES).sum() == 4
    assert pd.api.types.is_datetime64_any_dtype(games["date"])


def test_box_scores_map_team_codes(box_df):
    assert not set(box_df["team"]) & {"BRK", "PHO", "CHO"}
    assert {"Nets", "Suns", "Hornets"} <= set(box_df["team"])


def test_box_scores_drop_players_who_did_not_play(box_df, raw_box):
    assert (box_df["mp"] > 0).all()
    assert len(box_df) == (raw_box["mp"] > 0).sum()


def test_untracked_plus_minus_is_flagged_not_zero_filled(box_df):
    old = box_df[box_df["year"] == 1991]
    assert len(old) > 0
    assert not old["has_plus_minus"].any()
    recent = box_df[box_df["year"] == 2023]
    # Tracked for nearly everyone now; a few seconds-long garbage-time stints are left blank.
    assert recent["has_plus_minus"].mean() > 0.99
    assert (recent.loc[~recent["has_plus_minus"], "plus_minus"] == 0).all()


def test_duplicated_games_are_not_double_counted(box_df, raw_box):
    raw_played = raw_box[raw_box["mp"] > 0]
    for game_id in DUPLICATED_GAMES:
        assert (box_df["game_id"] == game_id).sum() == (raw_played["game_id"] == game_id).sum()


def test_game_fields_attached_once(box_df):
    assert box_df["season"].notna().all()
    assert set(box_df["season"]) == {1991, 2024, 2026}
    assert pd.api.types.is_datetime64_any_dtype(box_df["date"])
    assert (box_df["decade"] == (box_df["date"].dt.year // 10) * 10).all()
    # sorted by player, then date, so "first N games" needs no per-request sort
    ordered = box_df.sort_values(["player", "date"], kind="stable")
    assert box_df.index.equals(ordered.index)


def test_cache_is_reused_until_file_changes():
    first = asyncio.run(main.load_box_scores_df())
    second = asyncio.run(main.load_box_scores_df())
    assert first is second


def test_concurrent_loads_share_one_rebuild():
    main._BOX_SCORES_CACHE.update(df=None, players=None, key=None)
    main._GAMES_CACHE.update(df=None, file_mtime=None)

    async def load_many():
        return await asyncio.gather(*(main.load_box_scores_df() for _ in range(4)))

    frames = asyncio.run(load_many())
    assert all(f is frames[0] for f in frames)
