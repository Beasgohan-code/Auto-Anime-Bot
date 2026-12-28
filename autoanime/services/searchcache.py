"""Shared short-TTL search-result cache + per-provider search stats.

A search fans out to ~130 providers; repeated queries (typo fix, second
tap, detail lookups) must not re-hit all of them.  The cache stores the
RAW provider rows (before dedup/ranking) keyed per provider + site
selection, with a short TTL.  Failures and timeouts are never cached —
a provider answering "down" is not the same as "no results".
"""
from __future__ import annotations

import time
from collections import OrderedDict

import config

_CACHE: "OrderedDict[tuple, tuple[float, list[dict]]]" = OrderedDict()
_now = time.monotonic


def cache_key(provider_id: str, query: str,
              site_keys: list[str] | None) -> tuple:
    return (provider_id, str(query or "").strip().lower(),
            tuple(sorted(site_keys)) if site_keys is not None else None)


def cache_get(key: tuple) -> list[dict] | None:
    ttl = max(0, int(config.ANIME_SEARCH_CACHE_TTL))
    if ttl <= 0:
        return None
    entry = _CACHE.get(key)
    if entry is None:
        return None
    stamp, rows = entry
    if _now() - stamp > ttl:
        _CACHE.pop(key, None)
        return None
    _CACHE.move_to_end(key)
    return [dict(r) for r in rows]


def cache_put(key: tuple, rows: list[dict]) -> None:
    ttl = max(0, int(config.ANIME_SEARCH_CACHE_TTL))
    if ttl <= 0:
        return
    try:
        cap = max(1, int(config.ANIME_SEARCH_CACHE_MAX))
    except (TypeError, ValueError):
        cap = 256
    _CACHE[key] = (_now(), [dict(r) for r in rows])
    _CACHE.move_to_end(key)
    while len(_CACHE) > cap:
        _CACHE.popitem(last=False)


_STATS: dict[str, dict] = {}


def note_stats(provider_id: str, *, cache_hit: bool = False,
               hits: int = 0, ok: bool = True, ms: float = 0.0) -> None:
    row = _STATS.setdefault(provider_id, {"searches": 0, "cache_hits": 0,
                                          "failures": 0, "last_hits": 0,
                                          "last_ms": 0})
    if cache_hit:
        row["cache_hits"] += 1
        return
    row["searches"] += 1
    if not ok:
        row["failures"] += 1
    row["last_hits"] = int(hits)
    row["last_ms"] = int(ms * 1000)


def search_stats() -> dict[str, dict]:
    """Live per-provider search stats (copy): searches, cache_hits,
    failures, last_hits, last_ms."""
    return {pid: dict(row) for pid, row in _STATS.items()}


def reset_search_stats() -> None:
    _STATS.clear()


def search_stats_line() -> str:
    """One compact line for the owner panel; empty when nothing ran yet."""
    totals = {
        "searches": sum(r["searches"] for r in _STATS.values()),
        "cache_hits": sum(r["cache_hits"] for r in _STATS.values()),
        "failures": sum(r["failures"] for r in _STATS.values()),
    }
    parts = []
    if totals["searches"]:
        parts.append(f"🔎 {totals['searches']} searches")
    if totals["cache_hits"]:
        parts.append(f"⚡ {totals['cache_hits']} cached")
    if totals["failures"]:
        parts.append(f"⚠️ {totals['failures']} failed")
    return " · ".join(parts)
