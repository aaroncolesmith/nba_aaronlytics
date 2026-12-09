"""
AI backend configuration.

- backend/model: stored via ai.store (a local JSON file, or Firestore in production), cached
  in memory for SETTINGS_CACHE_SECONDS so AI requests don't each read the store.
- API keys: GOOGLE_API_KEY / NVIDIA_API_KEY environment variables. On Cloud Run these come
  from Secret Manager (`gcloud run services update --update-secrets ...`). Locally they can
  also live in backend/.env, which the settings route may write; it never does on Cloud Run.
"""
import logging
import os
import threading
import time
from typing import Any, Dict

from ai.store import get_store

logger = logging.getLogger(__name__)

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(_BACKEND_DIR, ".env")

DEFAULT_BACKEND = "ollama"
DEFAULT_MODEL = "qwen2.5:7b"
SETTINGS_CACHE_SECONDS = 30

_cache: Dict[str, Any] = {"value": None, "at": 0.0}
_cache_lock = threading.Lock()


def on_cloud_run() -> bool:
    return bool(os.environ.get("K_SERVICE"))


def _read_env_file() -> Dict[str, str]:
    env: Dict[str, str] = {}
    if not os.path.exists(ENV_FILE):
        return env
    try:
        with open(ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, value = line.partition("=")
                    env[key.strip()] = value.strip()
    except Exception as e:
        logger.error(f"Error reading .env file: {e}")
    return env


def _write_env_file(google_key: str, nvidia_key: str):
    try:
        with open(ENV_FILE, "w") as f:
            if google_key:
                f.write(f"GOOGLE_API_KEY={google_key}\n")
            if nvidia_key:
                f.write(f"NVIDIA_API_KEY={nvidia_key}\n")
    except Exception as e:
        logger.error(f"Error writing .env file: {e}")


def _load_backend_model() -> Dict[str, str]:
    with _cache_lock:
        if _cache["value"] is not None and time.time() - _cache["at"] < SETTINGS_CACHE_SECONDS:
            return dict(_cache["value"])
    value = {"backend": DEFAULT_BACKEND, "model": DEFAULT_MODEL}
    try:
        stored = get_store().get_settings() or {}
        value["backend"] = stored.get("backend") or DEFAULT_BACKEND
        value["model"] = stored.get("model") or DEFAULT_MODEL
    except Exception as e:
        # Keep serving with defaults (and retry after the cache window) if storage is down.
        logger.error(f"Error loading AI settings: {e}")
    with _cache_lock:
        _cache["value"], _cache["at"] = value, time.time()
    return dict(value)


def clear_cache() -> None:
    with _cache_lock:
        _cache["value"], _cache["at"] = None, 0.0


def load_settings() -> Dict[str, Any]:
    data: Dict[str, Any] = _load_backend_model()
    env_file = {} if on_cloud_run() else _read_env_file()
    data["google_api_key"] = os.environ.get("GOOGLE_API_KEY") or env_file.get("GOOGLE_API_KEY", "")
    data["nvidia_api_key"] = os.environ.get("NVIDIA_API_KEY") or env_file.get("NVIDIA_API_KEY", "")
    return data


def save_settings(settings: Dict[str, Any]):
    """Persist backend/model. Raises if the store can't be written, so callers can report it."""
    get_store().put_settings({
        "backend": settings.get("backend") or DEFAULT_BACKEND,
        "model": settings.get("model") or DEFAULT_MODEL,
    })
    clear_cache()

    # Keys go to .env only for local development; on Cloud Run they come from Secret Manager.
    if not on_cloud_run():
        _write_env_file(
            google_key=settings.get("google_api_key") or "",
            nvidia_key=settings.get("nvidia_api_key") or "",
        )


def get_ai_client_config():
    settings = load_settings()
    backend = settings.get("backend", DEFAULT_BACKEND)
    model = settings.get("model", DEFAULT_MODEL)
    key = (
        settings.get("google_api_key") if backend == "gemini"
        else settings.get("nvidia_api_key") if backend == "nvidia"
        else None
    )
    return {"backend": backend, "model": model, "api_key": key}
