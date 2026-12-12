"""
Query log — stores per-query performance + rating data so we can compare models.
Entries are kept by ai.store (a local JSONL file, or Firestore in production).
These functions block on storage I/O: call them from plain `def` routes or a worker thread.
"""
import logging
from typing import List, Dict, Any
from statistics import mean, median

from ai.store import get_store

logger = logging.getLogger(__name__)


def append_entry(entry: Dict[str, Any]) -> None:
    """Store a single log entry. Logging is best-effort: failures are logged, not raised."""
    try:
        get_store().append_log(entry)
    except Exception as e:
        logger.error(f"Failed to write query log: {e}")


def read_entries() -> List[Dict[str, Any]]:
    """Recent log entries, oldest first."""
    try:
        return get_store().read_log()
    except Exception as e:
        logger.error(f"Failed to read query log: {e}")
        return []


def get_summary() -> Dict[str, Any]:
    """
    Aggregate entries by model and return per-model stats:
    avg/median response time, avg rating, query count, etc.
    """
    entries = read_entries()
    if not entries:
        return {"total_queries": 0, "by_model": {}}

    by_model: Dict[str, List[Dict]] = {}
    for e in entries:
        m = e.get("model") or "unknown"
        by_model.setdefault(m, []).append(e)

    summary: Dict[str, Any] = {}
    for model, rows in by_model.items():
        resp_times = [r["response_time_ms"] for r in rows if r.get("response_time_ms") is not None]
        ratings    = [r["rating"] for r in rows if r.get("rating") is not None]

        summary[model] = {
            "query_count": len(rows),
            "rated_count": len(ratings),
            "avg_response_ms": round(mean(resp_times), 0) if resp_times else None,
            "median_response_ms": round(median(resp_times), 0) if resp_times else None,
            "min_response_ms": round(min(resp_times), 0) if resp_times else None,
            "max_response_ms": round(max(resp_times), 0) if resp_times else None,
            "avg_rating": round(mean(ratings), 2) if ratings else None,
            "median_rating": round(median(ratings), 2) if ratings else None,
            "recent_queries": [
                {
                    "query": r.get("query", ""),
                    "response_time_ms": r.get("response_time_ms"),
                    "rating": r.get("rating"),
                    "timestamp": r.get("timestamp"),
                    "analysis_type": r.get("analysis_type"),
                }
                for r in sorted(rows, key=lambda x: x.get("timestamp", ""), reverse=True)[:10]
            ],
        }

    return {
        "total_queries": len(entries),
        "by_model": summary,
    }
