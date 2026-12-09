import pytest

import main

SETTINGS = {"backend": "ollama", "model": "x", "google_api_key": "__KEEP__", "nvidia_api_key": "__KEEP__"}


@pytest.fixture(autouse=True)
def no_settings_writes(monkeypatch):
    saved = []
    monkeypatch.setattr(main, "save_settings", saved.append)
    return saved


def test_settings_open_locally_without_token(client, no_settings_writes):
    assert client.post("/api/ai/settings", json=SETTINGS).status_code == 200
    assert len(no_settings_writes) == 1


def test_settings_refused_on_cloud_run_without_token(client, monkeypatch, no_settings_writes):
    monkeypatch.setenv("K_SERVICE", "nba-viz")
    assert client.post("/api/ai/settings", json=SETTINGS).status_code == 403
    assert no_settings_writes == []


@pytest.mark.parametrize("headers, status", [({}, 401), ({"X-Admin-Token": "nope"}, 401),
                                             ({"X-Admin-Token": "s3cret"}, 200)])
def test_settings_require_admin_token(client, monkeypatch, headers, status):
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    monkeypatch.setenv("K_SERVICE", "nba-viz")
    assert client.post("/api/ai/settings", json=SETTINGS, headers=headers).status_code == status


def test_reading_settings_never_returns_keys(client):
    body = client.get("/api/ai/settings").json()
    assert not {"google_api_key", "nvidia_api_key"} & set(body)


def _interpret(client, ip_header, **headers):
    # An empty query passes the rate limiter, then fails validation without calling an LLM.
    return client.post("/api/ai/interpret", json={"query": ""}, headers={"X-Forwarded-For": ip_header, **headers})


def test_rate_limit_keys_on_rightmost_forwarded_ip(client, monkeypatch):
    monkeypatch.setenv("AI_RATE_LIMIT_PER_MINUTE", "2")
    codes = [_interpret(client, f"10.0.0.{i}, 203.0.113.7").status_code for i in range(3)]
    assert codes == [400, 400, 429]
    limited = _interpret(client, "203.0.113.7")
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) >= 1
    assert _interpret(client, "198.51.100.1").status_code == 400


def test_admin_token_skips_rate_limit(client, monkeypatch):
    monkeypatch.setenv("AI_RATE_LIMIT_PER_MINUTE", "1")
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    _interpret(client, "203.0.113.7")
    assert _interpret(client, "203.0.113.7").status_code == 429
    assert _interpret(client, "203.0.113.7", **{"X-Admin-Token": "s3cret"}).status_code == 400


def test_daily_cap_applies_across_clients(client, monkeypatch):
    monkeypatch.setenv("AI_DAILY_LIMIT", "3")
    codes = [_interpret(client, f"192.0.2.{i}").status_code for i in range(4)]
    assert codes == [400, 400, 400, 429]


def test_cors_only_allows_dev_origin(client):
    preflight = {"Access-Control-Request-Method": "POST"}
    assert client.options("/api/ai/settings", headers={"Origin": "https://evil.example", **preflight}).status_code == 400
    ok = client.options("/api/ai/settings", headers={"Origin": "http://localhost:5173", **preflight})
    assert ok.status_code == 200
