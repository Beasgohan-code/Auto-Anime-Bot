"""Sliding-window rate limiter (per-key).

Used to cap per-user search fan-outs (~130 providers per search), and
available for any other per-key budget.  Denied attempts do NOT consume
or extend the window — hammering never escalates the block.  ``limit=0``
disables the check.
"""
from __future__ import annotations

import threading
import time

import config

#: Default per-user searches per minute (env SEARCH_RATE_LIMIT; 0 = off).
DEFAULT_SEARCH_LIMIT = max(0, int(config.SEARCH_RATE_LIMIT))

_HITS: dict[str, list[float]] = {}
_LOCK = threading.Lock()
_now = time.monotonic


def allow(key: str, limit: int | None = None, window: float = 60.0,
          *, now=None) -> tuple[bool, float]:
    """One attempt against ``key``'s sliding window.

    Returns ``(allowed, retry_after_seconds)`` — ``retry_after`` is 0.0
    for allowed attempts, otherwise how long until the next attempt can
    pass.  ``limit=0`` (or negative) disables the limiter.
    """
    if limit is None:
        limit = DEFAULT_SEARCH_LIMIT
    limit = int(limit)
    if limit <= 0:
        return True, 0.0
    clock = _now if now is None else now
    t = clock()
    with _LOCK:
        hits = _HITS.setdefault(str(key), [])
        cutoff = t - window
        while hits and hits[0] <= cutoff:
            hits.pop(0)
        if len(hits) >= limit:
            return False, max(0.0, window - (t - hits[0]))
        hits.append(t)
        return True, 0.0


def reset() -> None:
    """Clear all windows (tests / admin reset)."""
    with _LOCK:
        _HITS.clear()
