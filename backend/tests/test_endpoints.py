import pandas as pd
import pytest

ANALYZE_KEYS = {"players", "loadings", "key_features", "available_stats", "all_numeric_stats",
                "explained_variance", "global_top_driver"}


def test_seasons(client):
    assert client.get("/api/seasons").json() == {"seasons": [2026, 2024, 1991]}


def test_games_for_a_date_lists_each_game_once(client):
    games = client.get("/api/games?date=2023-11-14").json()
    ids = [g["game_id"] for g in games]
    assert "202311140CHO" in ids
    assert len(ids) == len(set(ids))
    assert all(g["date_str"] == "2023-11-14" for g in games)


def test_players_career_totals(client, raw_box):
    players = client.get("/api/players").json()
    assert len(players) == 100
    totals = [p["total_games"] for p in players]
    assert totals == sorted(totals, reverse=True)

    played = raw_box[raw_box["mp"] > 0]
    row = next(p for p in players if p["player"] == "Payton Pritchard")
    mine = played[played["player"] == "Payton Pritchard"]
    assert row["total_games"] == mine["game_id"].nunique()
    assert row["total_minutes"] == pytest.approx(mine["mp"].sum())
    assert row["first_game"] == mine["date"].min().strftime("%Y-%m-%d")


@pytest.mark.parametrize("search", ["T.J.", "Jr.", "(", "["])
def test_player_search_treats_input_as_text(client, search):
    r = client.get("/api/players", params={"search": search})
    assert r.status_code == 200
    assert all(search.lower() in p["player"].lower() for p in r.json())


def test_analyze_date_range(client):
    body = client.get("/api/analyze?start_date=2023-11-06&end_date=2023-11-20").json()
    assert ANALYZE_KEYS <= set(body)
    assert len(body["players"]) > 50
    assert len(body["explained_variance"]) == 2
    first = body["players"][0]
    for key in ("player", "pca_x", "pca_y", "cluster", "gp", "top_impact_stats"):
        assert key in first


def test_analyze_player_season_grouping(client):
    body = client.get("/api/analyze?seasons=2024&aggregate_by=player_season").json()
    assert ANALYZE_KEYS <= set(body)
    assert {p["season"] for p in body["players"]} == {2024}


def test_analyze_single_game(client):
    body = client.get("/api/analyze?game_id=202311140CHO").json()
    names = {p["player"] for p in body["players"]}
    assert len(names) == len(body["players"])  # nobody counted twice
    assert all(p["gp"] == 1 for p in body["players"])


def test_analyze_no_data_is_404(client):
    r = client.get("/api/analyze?start_date=2010-01-01&end_date=2010-02-01")
    assert r.status_code == 404
    assert "No games" in r.json()["detail"]


@pytest.mark.parametrize("query", [
    "start_date=not-a-date&end_date=2023-11-20",
    "start_date=2023-11-20&end_date=2023-11-06",
    "seasons=2024,abc",
    "start_date=2023-11-06&end_date=2023-11-20&stats=pts_pg",
])
def test_analyze_bad_input_is_400(client, query):
    r = client.get(f"/api/analyze?{query}")
    assert r.status_code == 400
    assert r.json()["detail"]


def test_compare_unknown_player_is_404(client):
    r = client.get("/api/compare?player=Nobody%20Atall&max_games=5")
    assert r.status_code == 404
    assert "Nobody Atall" in r.json()["detail"]


def test_compare_keeps_its_own_4xx(client):
    # Too few stats used to surface as a 500 from the catch-all.
    r = client.get("/api/compare?player=Payton%20Pritchard&max_games=5&stats=pts_pg")
    assert r.status_code == 400


def test_compare(client):
    body = client.get("/api/compare?player=Payton%20Pritchard&max_games=5").json()
    assert body["target_player"] == "Payton Pritchard"
    assert body["games_analyzed"] == 5
    assert "Payton Pritchard" in {p["player"] for p in body["players"]}
    assert body["comparison_players"]


def test_requests_do_not_modify_the_shared_frame(client, box_df):
    before = box_df.copy()
    client.get("/api/analyze?start_date=2023-11-06&end_date=2023-11-20")
    client.get("/api/analyze?seasons=2024&aggregate_by=player_season")
    client.get("/api/compare?player=Payton%20Pritchard&max_games=5")
    client.get("/api/players?search=a")
    client.get("/api/games")
    pd.testing.assert_frame_equal(box_df, before)


def test_college_matches_analyze_shape(client):
    seasons = client.get("/api/college/seasons").json()["seasons"]
    assert seasons
    season = seasons[-1]["season"]
    body = client.get(f"/api/college/analyze?season={season}").json()
    assert ANALYZE_KEYS <= set(body)
    assert body["players"]
    assert {"pca_x", "pca_y", "cluster"} <= set(body["players"][0])


def test_unknown_api_route_is_404_not_index_html(client):
    assert client.get("/api/does-not-exist").status_code == 404
