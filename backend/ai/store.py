"""
Storage for the AI assistant's non-secret state: the active backend/model, and the query log
used for model benchmarking.

AI_STORAGE selects where it lives:
  file       (default) ai_settings.json and query_log.jsonl next to the backend. Fine locally;
             on Cloud Run these vanish on every redeploy and each instance keeps its own copy.
  firestore  Firestore in GOOGLE_CLOUD_PROJECT (or the runtime's default project). Settings are
             the document ai_config/settings; each log entry is a document in ai_query_log.

API keys are never stored here: they come from environment variables (see settings.py).
All calls block, so call them from plain `def` routes or via asyncio.to_thread.
"""
import json
import logging
import os
import threading
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The summary and log views read at most this many of the most recent entries.
MAX_LOG_READ = 5000


class FileStore:
    def __init__(self, base_dir: str = _BACKEND_DIR):
        self.settings_file = os.path.join(base_dir, "ai_settings.json")
        self.log_file = os.path.join(base_dir, "query_log.jsonl")
        self._lock = threading.Lock()

    def get_settings(self) -> Optional[Dict[str, Any]]:
        if not os.path.exists(self.settings_file):
            return None
        with open(self.settings_file) as f:
            return json.load(f)

    def put_settings(self, settings: Dict[str, Any]) -> None:
        with open(self.settings_file, "w") as f:
            json.dump(settings, f, indent=4)

    def append_log(self, entry: Dict[str, Any]) -> None:
        with self._lock, open(self.log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def read_log(self) -> List[Dict[str, Any]]:
        """Entries oldest first."""
        if not os.path.exists(self.log_file):
            return []
        entries = []
        with open(self.log_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return entries[-MAX_LOG_READ:]


class FirestoreStore:
    SETTINGS_COLLECTION, SETTINGS_DOC = "ai_config", "settings"
    LOG_COLLECTION = "ai_query_log"

    def __init__(self, project: Optional[str] = None, client=None):
        if client is None:
            from google.cloud import firestore  # imported lazily: only needed in production
            client = firestore.Client(project=project)
        self.db = client

    def get_settings(self) -> Optional[Dict[str, Any]]:
        snap = self.db.collection(self.SETTINGS_COLLECTION).document(self.SETTINGS_DOC).get()
        return snap.to_dict() if snap.exists else None

    def put_settings(self, settings: Dict[str, Any]) -> None:
        self.db.collection(self.SETTINGS_COLLECTION).document(self.SETTINGS_DOC).set(settings)

    def append_log(self, entry: Dict[str, Any]) -> None:
        self.db.collection(self.LOG_COLLECTION).add(entry)

    def read_log(self) -> List[Dict[str, Any]]:
        """Entries oldest first."""
        query = (
            self.db.collection(self.LOG_COLLECTION)
            .order_by("timestamp", direction="DESCENDING")
            .limit(MAX_LOG_READ)
        )
        return [doc.to_dict() for doc in query.stream()][::-1]


_store = None
_store_lock = threading.Lock()


def get_store():
    global _store
    with _store_lock:
        if _store is None:
            kind = os.environ.get("AI_STORAGE", "file").lower()
            if kind == "firestore":
                _store = FirestoreStore(project=os.environ.get("GOOGLE_CLOUD_PROJECT") or None)
            elif kind == "file":
                _store = FileStore()
            else:
                raise ValueError(f"Unknown AI_STORAGE {kind!r}; use 'file' or 'firestore'.")
        return _store


def set_store(store) -> None:
    """Replace the store (tests)."""
    global _store
    with _store_lock:
        _store = store
