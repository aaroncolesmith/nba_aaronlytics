"""The shared PCA pipeline behind /api/analyze, /api/compare and /api/college/analyze."""
import numpy as np
import pandas as pd

import main


def _frame(n=60, seed=0):
    rng = np.random.default_rng(seed)
    base = rng.normal(size=n)
    return pd.DataFrame({
        "player": [f"p{i}" for i in range(n)],
        # Correlated with `a`, but sitting far from zero relative to its spread, like TS% or ORtg.
        "far_from_zero": 100 + base + rng.normal(scale=0.1, size=n),
        "a": base,
        "b": rng.normal(size=n),
    })


def test_clipping_keeps_stats_that_sit_far_from_zero():
    df = _frame()
    loadings = main._pca_loadings(main._pca_project(df, ["far_from_zero", "a", "b"])[1], ["far_from_zero", "a", "b"])
    # Clipping around zero used to flatten this column to a constant, giving it zero loading.
    assert loadings.set_index("feature").loc["far_from_zero", "distance_from_zero"] > 0.5


def test_clipping_caps_a_single_extreme_value():
    df = _frame(n=400)
    df.loc[0, "b"] = 1e6
    coords, _ = main._pca_project(df, ["a", "b"])
    clean, _ = main._pca_project(df.drop(index=0), ["a", "b"])
    # The outlier is held to mean + 10σ instead of stretching the whole plot.
    assert np.abs(coords).max() < 25
    assert np.isfinite(coords).all() and np.abs(clean).max() < 10


def test_pipeline_shape_and_no_mutation():
    df = _frame()
    before = df.copy()
    result = main._run_pca_pipeline(df, ["far_from_zero", "a", "b"], all_numeric_stats=["x"])
    pd.testing.assert_frame_equal(df, before)
    assert list(result) == ["players", "loadings", "key_features", "global_top_driver",
                            "available_stats", "all_numeric_stats", "explained_variance"]
    assert result["all_numeric_stats"] == ["x"]
    p = result["players"][0]
    assert {"cluster", "pca_x", "pca_y", "top_impact_stats"} <= set(p)
    zs = [abs(s["z_score"]) for s in p["top_impact_stats"]]
    assert zs == sorted(zs, reverse=True)


def test_untracked_on_off_is_nulled():
    players = [{"pm_games_tracked": 0, "on_net_rtg": 0.0}, {"pm_games_tracked": 3, "on_net_rtg": 4.5}]
    main._null_untracked_on_off(players)
    assert players[0]["on_net_rtg"] is None and players[1]["on_net_rtg"] == 4.5
