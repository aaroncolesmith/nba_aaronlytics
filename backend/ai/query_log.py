"""
Query log — stores per-query performance + rating data so we can compare models.
Uses JSONL (newline-delimited JSON) for simple, append-friendly storage.
"""
import os
import json
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from statistics import mean, median

logger = logging.getLogger(__name__)

LOG_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "query_log.jsonl")


def append_entry(entry: Dict[str, Any]) -> None:
    """Append a single log entry to the JSONL file."""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as e:
        logger.error(f"Failed to write query log: {e}")


def read_entries() -> List[Dict[str, Any]]:
    """Read all log entries from disk."""
    if not os.path.exists(LOG_FILE):
        return []
    entries = []
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    except Exception as e:
        logger.error(f"Failed to read query log: {e}")
    return entries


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
        m = e.get("model", "unknown")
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
