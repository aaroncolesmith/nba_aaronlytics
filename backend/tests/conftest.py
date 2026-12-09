import asyncio
import os
import sys

import pandas as pd
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

import main  # noqa: E402
import security  # noqa: E402
from ai import settings as ai_settings  # noqa: E402
from ai import store as ai_store  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


@pytest.fixture(autouse=True)
def fixture_data(monkeypatch):
    """Serve the small fixture parquets instead of downloading the real data."""
    async def fake_download(url, filename):
        return os.path.join(FIXTURES, filename)

    monkeypatch.setattr(main, "download_file", fake_download)


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    for name in ("ADMIN_TOKEN", "K_SERVICE", "AI_RATE_LIMIT_PER_MINUTE", "AI_RATE_LIMIT_PER_HOUR", "AI_DAILY_LIMIT",
                 "AI_LOG_WRITES_PER_MINUTE", "AI_LOG_WRITES_PER_DAY", "AI_STORAGE",
                 "GOOGLE_API_KEY", "NVIDIA_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    security._per_client.clear()
    security._global.clear()
    security._log_per_client.clear()
    security._log_global.clear()
    # Locks bind to an event loop on Python 3.9; tests run several loops, so start fresh.
    main._PROCESS_LOCKS.clear()
    yield


@pytest.fixture(autouse=True)
def ai_storage(tmp_path, monkeypatch):
    """Keep AI settings, keys and the query log in a temp dir, never the real backend/ files."""
    store = ai_store.FileStore(str(tmp_path))
    ai_store.set_store(store)
    monkeypatch.setattr(ai_settings, "ENV_FILE", str(tmp_path / ".env"))
    ai_settings.clear_cache()
    yield store
    ai_store.set_store(None)
    ai_settings.clear_cache()


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def box_df():
    return asyncio.run(main.load_box_scores_df())


@pytest.fixture
def raw_box():
    """The fixture box scores as stored, before any app processing."""
    return pd.read_parquet(os.path.join(FIXTURES, "nba_box_scores.parquet"))


@pytest.fixture
def raw_games():
    return pd.read_parquet(os.path.join(FIXTURES, "nba_games.parquet"))
