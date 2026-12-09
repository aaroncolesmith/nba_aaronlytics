"""AI settings and query log storage: file and Firestore stores, key handling, log routes."""
import itertools

import pytest

from ai import settings as ai_settings
from ai import store as ai_store
from ai.query_log import get_summary

ADMIN = {"X-Admin-Token": "t0ken"}
KEEP = {"google_api_key": "__KEEP__", "nvidia_api_key": "__KEEP__"}
LOG_ENTRY = {"query": "best rebounders", "model": "gemini-2.5-flash", "response_time_ms": 1200.0}


# --- A minimal in-memory stand-in for the Firestore client -------------------------------

class _Snap:
    def __init__(self, data):
        self._data = data
        self.exists = data is not None

    def to_dict(self):
        return dict(self._data)


class _Doc:
    def __init__(self, coll, key):
        self.coll, self.key = coll, key

    def get(self):
        return _Snap(self.coll.docs.get(self.key))

    def set(self, data):
        self.coll.docs[self.key] = dict(data)


class _Query:
    def __init__(self, docs, field=None, desc=False, limit=None):
        self.docs, self.field, self.desc, self._limit = docs, field, desc, limit

    def order_by(self, field, direction="ASCENDING"):
        return _Query(self.docs, field, direction == "DESCENDING", self._limit)

    def limit(self, n):
        return _Query(self.docs, self.field, self.desc, n)

    def stream(self):
        rows = sorted(self.docs.values(), key=lambda d: d[self.field], reverse=self.desc)
        return [_Snap(r) for r in rows[: self._limit]]


class _Coll:
    _ids = itertools.count()

    def __init__(self):
        self.docs = {}

    def document(self, key):
        return _Doc(self, key)

    def add(self, data):
        self.docs[f"auto{next(self._ids)}"] = dict(data)

    def order_by(self, field, direction="ASCENDING"):
        return _Query(self.docs).order_by(field, direction)


class FakeFirestore:
    def __init__(self):
        self.colls = {}

    def collection(self, name):
        return self.colls.setdefault(name, _Coll())


# --- Stores ---------------------------------------------------------------------------------

@pytest.fixture(params=["file", "firestore"])
def store(request, tmp_path):
    if request.param == "file":
        return ai_store.FileStore(str(tmp_path))
    return ai_store.FirestoreStore(client=FakeFirestore())


def test_store_settings_round_trip(store):
    assert store.get_settings() is None
    store.put_settings({"backend": "gemini", "model": "gemini-2.5-flash"})
    assert store.get_settings() == {"backend": "gemini", "model": "gemini-2.5-flash"}


def test_store_log_returns_recent_entries_oldest_first(store, monkeypatch):
    monkeypatch.setattr(ai_store, "MAX_LOG_READ", 3)
    for i in range(5):
        store.append_log({"query": f"q{i}", "timestamp": f"2026-12-09T00:00:0{i}+00:00"})
    assert [e["query"] for e in store.read_log()] == ["q2", "q3", "q4"]


def test_unknown_storage_kind_is_an_error(monkeypatch):
    ai_store.set_store(None)
    monkeypatch.setenv("AI_STORAGE", "s3")
    with pytest.raises(ValueError):
        ai_store.get_store()


# --- Settings -------------------------------------------------------------------------------

def test_settings_default_then_saved(ai_storage):
    assert ai_settings.load_settings()["backend"] == "ollama"
    ai_settings.save_settings({"backend": "nvidia", "model": "meta/llama-3.3-70b-instruct"})
    loaded = ai_settings.load_settings()
    assert (loaded["backend"], loaded["model"]) == ("nvidia", "meta/llama-3.3-70b-instruct")
    # Secrets never reach the settings store.
    assert set(ai_storage.get_settings()) == {"backend", "model"}


def test_settings_fall_back_to_defaults_when_storage_fails(monkeypatch):
    class Broken:
        def get_settings(self):
            raise RuntimeError("firestore down")

    ai_store.set_store(Broken())
    assert ai_settings.load_settings()["backend"] == "ollama"


def test_keys_come_from_environment(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "g-env")
    ai_settings.save_settings({"backend": "gemini", "model": "m"})
    assert ai_settings.get_ai_client_config()["api_key"] == "g-env"


def test_local_keys_saved_to_env_file():
    ai_settings.save_settings({"backend": "gemini", "model": "m", "google_api_key": "g-local"})
    assert ai_settings.load_settings()["google_api_key"] == "g-local"


def test_cloud_run_never_reads_or_writes_env_file(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("GOOGLE_API_KEY=stale\n")
    monkeypatch.setenv("K_SERVICE", "nba-viz")
    assert ai_settings.load_settings()["google_api_key"] == ""
    ai_settings.save_settings({"backend": "gemini", "model": "m", "google_api_key": "new"})
    assert (tmp_path / ".env").read_text() == "GOOGLE_API_KEY=stale\n"


# --- Routes ---------------------------------------------------------------------------------

def test_cloud_run_refuses_keys_from_the_app(client, monkeypatch):
    monkeypatch.setenv("K_SERVICE", "nba-viz")
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN["X-Admin-Token"])
    body = {"backend": "gemini", "model": "m", "google_api_key": "AIza-new", "nvidia_api_key": "__KEEP__"}
    assert client.post("/api/ai/settings", json=body, headers=ADMIN).status_code == 400


def test_cloud_run_model_switch_is_saved(client, monkeypatch, ai_storage):
    monkeypatch.setenv("K_SERVICE", "nba-viz")
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN["X-Admin-Token"])
    resp = client.post("/api/ai/settings", json={"backend": "gemini", "model": "m2", **KEEP}, headers=ADMIN)
    assert resp.status_code == 200
    assert ai_storage.get_settings() == {"backend": "gemini", "model": "m2"}
    assert client.get("/api/ai/settings").json()["model"] == "m2"


def test_settings_save_failure_is_reported(client, monkeypatch):
    class ReadOnly(ai_store.FileStore):
        def put_settings(self, settings):
            raise RuntimeError("permission denied")

    ai_store.set_store(ReadOnly())
    resp = client.post("/api/ai/settings", json={"backend": "gemini", "model": "m", **KEEP})
    assert resp.status_code == 503


def test_log_and_rating_feed_the_summary(client):
    assert client.post("/api/ai/log", json=LOG_ENTRY).status_code == 200
    assert client.patch("/api/ai/log/rating", json={**LOG_ENTRY, "rating": 8}).status_code == 200
    model = get_summary()["by_model"]["gemini-2.5-flash"]
    assert (model["query_count"], model["avg_rating"]) == (2, 8)
    entries = client.get("/api/ai/log").json()["entries"]
    assert entries[0]["_type"] == "rating"


def test_log_timestamp_is_set_by_server(client, ai_storage):
    client.post("/api/ai/log", json={**LOG_ENTRY, "timestamp": "2099-01-01T00:00:00"})
    assert not ai_storage.read_log()[0]["timestamp"].startswith("2099")


@pytest.mark.parametrize("bad", [
    {"query": "x" * 2001},
    {"rating": 11},
    {"metrics_used": ["m"] * 51},
])
def test_log_rejects_oversized_or_invalid_entries(client, bad):
    assert client.post("/api/ai/log", json={**LOG_ENTRY, **bad}).status_code == 422


def test_log_writes_are_rate_limited(client, monkeypatch):
    monkeypatch.setenv("AI_LOG_WRITES_PER_MINUTE", "3")
    codes = [client.post("/api/ai/log", json=LOG_ENTRY).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
