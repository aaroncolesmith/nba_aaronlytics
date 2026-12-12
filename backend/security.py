"""Access control for the AI endpoints: an admin token for settings changes, and rate limits
on the routes that call a paid LLM backend.

Configuration (environment variables):
  ADMIN_TOKEN              Required to change AI settings. When unset, settings changes are
                           allowed locally but refused on Cloud Run (detected via K_SERVICE),
                           so a deploy without a token can never be reconfigured by visitors.
  AI_RATE_LIMIT_PER_MINUTE Per-client limit on LLM calls (default 6).
  AI_RATE_LIMIT_PER_HOUR   Per-client limit on LLM calls (default 40).
  AI_DAILY_LIMIT           Limit across all clients per rolling 24h (default 500). Bounds spend
                           even if someone rotates IPs.

  AI_LOG_WRITES_PER_MINUTE Per-client limit on query-log writes (default 20).
  AI_LOG_WRITES_PER_DAY    Limit on query-log writes across all clients per rolling 24h
                           (default 2000). The log is stored durably, so this bounds its growth.

Limits are kept in memory, so they apply per server instance: on Cloud Run the effective
ceiling is the limit times the number of instances (cap that with --max-instances).
Requests carrying a valid admin token skip the rate limits.
"""
import hmac
import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

ADMIN_TOKEN_HEADER = "X-Admin-Token"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _has_valid_admin_token(request: Request) -> bool:
    expected = os.environ.get("ADMIN_TOKEN", "")
    supplied = request.headers.get(ADMIN_TOKEN_HEADER, "")
    return bool(expected) and hmac.compare_digest(supplied.encode(), expected.encode())


async def require_admin(request: Request) -> None:
    """FastAPI dependency guarding routes that change server-wide state."""
    if os.environ.get("ADMIN_TOKEN"):
        if not _has_valid_admin_token(request):
            raise HTTPException(status_code=401, detail="Admin token required to change AI settings.")
        return
    if os.environ.get("K_SERVICE"):
        raise HTTPException(
            status_code=403,
            detail="AI settings can't be changed on this deployment (no ADMIN_TOKEN configured).",
        )
    # Local development with no token configured: allow.


def client_ip(request: Request) -> str:
    # Google's front end appends the address it observed to X-Forwarded-For, after anything the
    # client sent itself, so the rightmost entry is the one a client can't forge.
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


_MINUTE, _HOUR, _DAY = 60, 3600, 86400
_per_client: dict = defaultdict(deque)  # ip -> timestamps of LLM calls in the last hour
_global: deque = deque()  # timestamps of all LLM calls in the last 24h


def _retry_after(window_start: float, window: int, now: float) -> int:
    return max(1, int(window_start + window - now) + 1)


async def rate_limit_llm(request: Request) -> None:
    """FastAPI dependency for routes that call the LLM backend."""
    if _has_valid_admin_token(request):
        return

    now = time.time()
    ip = client_ip(request)
    hits = _per_client[ip]
    while hits and hits[0] <= now - _HOUR:
        hits.popleft()
    while _global and _global[0] <= now - _DAY:
        _global.popleft()

    per_minute = _env_int("AI_RATE_LIMIT_PER_MINUTE", 6)
    per_hour = _env_int("AI_RATE_LIMIT_PER_HOUR", 40)
    daily = _env_int("AI_DAILY_LIMIT", 500)

    recent = [t for t in hits if t > now - _MINUTE]
    if len(recent) >= per_minute:
        raise HTTPException(
            status_code=429,
            detail="Too many AI requests. Please wait a minute and try again.",
            headers={"Retry-After": str(_retry_after(recent[0], _MINUTE, now))},
        )
    if len(hits) >= per_hour:
        raise HTTPException(
            status_code=429,
            detail="Hourly AI request limit reached. Please try again later.",
            headers={"Retry-After": str(_retry_after(hits[0], _HOUR, now))},
        )
    if len(_global) >= daily:
        raise HTTPException(
            status_code=429,
            detail="The AI assistant has reached its daily limit. Please try again tomorrow.",
            headers={"Retry-After": str(_retry_after(_global[0], _DAY, now))},
        )

    hits.append(now)
    _global.append(now)
    # Drop idle clients so the table doesn't grow without bound.
    if len(_per_client) > 10000:
        for key in [k for k, v in _per_client.items() if not v or v[-1] <= now - _HOUR]:
            del _per_client[key]


_log_per_client: dict = defaultdict(deque)  # ip -> timestamps of log writes in the last minute
_log_global: deque = deque()  # timestamps of all log writes in the last 24h


async def rate_limit_log_writes(request: Request) -> None:
    """FastAPI dependency for the public query-log write routes."""
    if _has_valid_admin_token(request):
        return

    now = time.time()
    hits = _log_per_client[client_ip(request)]
    while hits and hits[0] <= now - _MINUTE:
        hits.popleft()
    while _log_global and _log_global[0] <= now - _DAY:
        _log_global.popleft()

    if len(hits) >= _env_int("AI_LOG_WRITES_PER_MINUTE", 20):
        raise HTTPException(
            status_code=429,
            detail="Too many log writes. Please wait a minute.",
            headers={"Retry-After": str(_retry_after(hits[0], _MINUTE, now))},
        )
    if len(_log_global) >= _env_int("AI_LOG_WRITES_PER_DAY", 2000):
        raise HTTPException(
            status_code=429,
            detail="The query log has reached its daily limit.",
            headers={"Retry-After": str(_retry_after(_log_global[0], _DAY, now))},
        )

    hits.append(now)
    _log_global.append(now)
    if len(_log_per_client) > 10000:
        for key in [k for k, v in _log_per_client.items() if not v or v[-1] <= now - _MINUTE]:
            del _log_per_client[key]
