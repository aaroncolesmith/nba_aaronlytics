import os
import json
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

_BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))
SETTINGS_FILE = os.path.join(_BACKEND_DIR, "ai_settings.json")
ENV_FILE = os.path.join(_BACKEND_DIR, ".env")

DEFAULT_SETTINGS = {
    "backend": "ollama",
    "model": "qwen2.5:7b",
    "google_api_key": "",
    "nvidia_api_key": ""
}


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


def load_settings() -> Dict[str, Any]:
    data = DEFAULT_SETTINGS.copy()

    # Backend/model from JSON (no secrets stored here)
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE) as f:
                file_data = json.load(f)
            data["backend"] = file_data.get("backend", data["backend"])
            data["model"] = file_data.get("model", data["model"])
            # Defensively strip legacy keys if someone still has old JSON
            data.pop("google_api_key", None)
            data.pop("nvidia_api_key", None)
            data["google_api_key"] = ""
            data["nvidia_api_key"] = ""
        except Exception as e:
            logger.error(f"Error loading AI settings: {e}")

    # API keys: os.environ takes priority, then .env file
    env_file = _read_env_file()
    data["google_api_key"] = os.environ.get("GOOGLE_API_KEY") or env_file.get("GOOGLE_API_KEY", "")
    data["nvidia_api_key"] = os.environ.get("NVIDIA_API_KEY") or env_file.get("NVIDIA_API_KEY", "")

    return data


def save_settings(settings: Dict[str, Any]):
    # Persist backend/model to JSON — no secrets
    try:
        with open(SETTINGS_FILE, "w") as f:
            json.dump({
                "backend": settings.get("backend", "ollama"),
                "model": settings.get("model", "qwen2.5:7b"),
            }, f, indent=4)
    except Exception as e:
        logger.error(f"Error saving AI settings: {e}")

    # Persist API keys to .env
    _write_env_file(
        google_key=settings.get("google_api_key") or "",
        nvidia_key=settings.get("nvidia_api_key") or "",
    )


def get_ai_client_config():
    settings = load_settings()
    backend = settings.get("backend", "ollama")
    model = settings.get("model", "qwen2.5:7b")
    key = (
        settings.get("google_api_key") if backend == "gemini"
        else settings.get("nvidia_api_key") if backend == "nvidia"
        else None
    )
    return {"backend": backend, "model": model, "api_key": key}
