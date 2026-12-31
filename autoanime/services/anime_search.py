"""Anime source registry + unified search/episodes (AnimeDL multi-source engine).

Two families of providers live behind one interface:

* the legacy in-process resolvers (``hianime``, ``anikoto``, ``animesalt``,
  ``animegg``, ``aniwave``) that speak the ``BaseProvider`` contract, and
* the **arena catalogue** (``anime_sources.arena_sites``) — a per-site
  adapter registry with health tracking — exposed as one provider (``arena``)
  plus optional dedicated per-site providers.

Public ids are always ``<provider>:<source-id>`` — exactly one namespace.
Older favourites were stored with the namespace applied twice
(``hianime:hianime:slug-123``); :func:`strip_provider_prefix` removes every
repetition so those rows keep working.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import OrderedDict

import config
from anime_sources import search_provider
from anime_sources.base import SOURCE_NAMES, get_provider

log = logging.getLogger("autoanime.anime")

# Live, in-process providers that passed the pass-3 health check
# (search -> episodes -> resolve streams). animegg was re-enabled in pass 3:
# its host answers and resolves 12 episodes / 4 streams again.
ANIME_SOURCES = [
    "hianime", "anikoto", "animesalt", "animegg", "aniwave",
    "animeheaven",
]

# Registered but adult-gated: only searched when ANIME_ADULT_SOURCES is on.
ADULT_ANIME_SOURCES = [
    "hstream2", "h4free", "hverse", "hmamatv", "hgasm2",
    "hanime1", "hentaiworld", "hentaibros", "hentaisea", "hentaimoon",
    "hentaimama",
]

# The arena catalogue is exposed as ONE extra provider plus dedicated site
# providers for the healthy sites that pass the full search -> resolve path.
ARENA_PROVIDER = "arena"

# Persisted setting names (owner toggles + per-user site selection).
SETTING_DISABLED_SITES = "arena_sites_disabled"
SETTING_HEALTH = "arena_health"
USER_SETTING_SITES = "anime_sites"


# ---------------------------------------------------------------------------
# Ids
# ---------------------------------------------------------------------------
def strip_provider_prefix(provider_id: str, anime_id: str) -> str:
    """Remove the provider namespace from a public id.

    Strips *every* repetition so legacy rows stored as
    ``"hianime:hianime:slug-123"`` still resolve to ``"slug-123"``.
    """
    raw = str(anime_id or "")
    prefix = f"{provider_id}:"
    while raw.startswith(prefix):
        raw = raw[len(prefix):]
    return raw


def normalize_id(provider_id: str, raw_id: str) -> str:
    """Public id for a provider-local id (``provider:source-id``)."""
    text = str(raw_id or "")
    prefix = f"{provider_id}:"
    if not text.startswith(prefix):
        text = prefix + text
    return text


# ---------------------------------------------------------------------------
# Source listing
# ---------------------------------------------------------------------------
def arena_site_count() -> int:
    try:
        from anime_sources import arena_sites
        return len(arena_sites.SITES)
    except Exception:  # noqa: BLE001
        return 0


def searchable_site_count() -> int:
    """How many catalogue sites are searchable right now (the universe)."""
    try:
        return len(_searchable_universe())
    except Exception:  # noqa: BLE001
        return arena_site_count()


def arena_site_rows(include_adult: bool | None = None) -> list[dict]:
    """Every arena site as a row: {id, name, label, adult, health, latency}."""
    try:
        from anime_sources import arena_sites
    except Exception as exc:  # noqa: BLE001
        log.warning("arena sites unavailable: %s", exc)
        return []
    adult = config.ANIME_ADULT_SOURCES if include_adult is None else include_adult
    labels = arena_site_labels()
    rows = []
    for site in arena_sites.all_sites(adult=adult):
        rows.append({
            "id": site.key,
            "name": site.name,
            "label": labels.get(site.key, site.name),
            "adult": site.adult,
            "health": arena_sites.health_state(site.key),
            "latency": arena_sites.latency_ms(site.key),
        })
    rows.sort(key=lambda r: (r["adult"], r["health"] != "good", r["name"].lower()))
    return rows


def adult_site_keys() -> set[str]:
    """ONLY the adult arena site keys (for 18 badges on live boards).

    NOTE: ``all_sites(adult=True)`` *includes* adult sites among all
    sites — the flag is an upper bound, not a filter — so this reads the
    catalogue directly and keeps ``s.adult`` sites only.
    """
    try:
        from anime_sources import arena_sites
    except Exception:  # noqa: BLE001
        return set()
    return {s.key for s in arena_sites.SITES.values() if s.adult}


def arena_display_names() -> dict[str, str]:
    """site_key -> display name for every arena site (labels first)."""
    try:
        from anime_sources import arena_sites
    except Exception:  # noqa: BLE001
        return {}
    labels = arena_site_labels()
    return {s.key: labels.get(s.key, s.name) for s in arena_sites.SITES.values()}


def arena_site_labels() -> dict[str, str]:
    """Display names, disambiguated when two sites share one name."""
    try:
        from anime_sources import arena_sites
    except Exception:  # noqa: BLE001
        return {}
    counts: dict[str, int] = {}
    for site in arena_sites.SITES.values():
        counts[site.name] = counts.get(site.name, 0) + 1
    return {
        site.key: (f"{site.name} ({site.key})" if counts[site.name] > 1 else site.name)
        for site in arena_sites.SITES.values()
    }


def available_anime_sources() -> list[tuple[str, str]]:
    out = []
    active = list(ANIME_SOURCES)
    if config.ANIME_ADULT_SOURCES or getattr(config, "ANIME_ARENA_ADULT", False):
        active += ADULT_ANIME_SOURCES
    for sid in active:
        name = SOURCE_NAMES.get(sid, sid.title())
        if " " in name and not name.split(" ", 1)[0].isascii():
            name = name.split(" ", 1)[1]
        out.append((sid, name))
    if config.ANIMEDL_CONSUMET_URL:
        out.append(("consumet", "Consumet"))
    if config.ANIMEDL_ANIWATCH_URL:
        out.append(("aniwatchapi", "Aniwatch API"))
    out.append((ARENA_PROVIDER, "Anime Sites"))
    return out


def provider_display(provider_id: str) -> str:
    for sid, name in available_anime_sources():
        if sid == provider_id:
            return name
    return provider_id.title()


def site_of_id(provider_id: str, anime_id: str) -> str:
    """Site key of an arena id (``arena:9anime:https://…`` -> ``9anime``)."""
    if provider_id != ARENA_PROVIDER:
        return ""
    raw = strip_provider_prefix(provider_id, anime_id)
    return raw.split(":", 1)[0] if ":" in raw else ""


def source_label(result: dict) -> str:
    """Human label for the source of one search hit."""
    result = result or {}
    provider = result.get("provider") or ""
    if provider == ARENA_PROVIDER:
        name = result.get("source_name") or ""
        if name:
            return name
        site = site_of_id(provider, result.get("id") or "")
        if site:
            return arena_site_labels().get(site, site)
        return "Anime Sites"
    return provider_display(provider)


# ---------------------------------------------------------------------------
# Site selection (user picks + owner toggles + env pin)
# ---------------------------------------------------------------------------
def _parse_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(data, list):
        return []
    return [str(x) for x in data if str(x)]


def _parse_selection(raw: str | None) -> tuple[str, list[str]]:
    """Decode a stored selection -> (mode, keys).

    ``mode`` is ``all`` (every site), ``none`` (no arena site at all) or
    ``custom`` (exactly the stored keys).  Older rows stored a plain list of
    keys — an empty list there meant "all".
    """
    if not raw:
        return "all", []
    try:
        data = json.loads(raw)
    except Exception:  # noqa: BLE001
        return "all", []
    if isinstance(data, list):
        return ("all", []) if not data else ("custom", [str(x) for x in data])
    if isinstance(data, dict):
        mode = str(data.get("mode") or "all")
        if mode not in ("all", "none", "custom"):
            mode = "all"
        return mode, [str(x) for x in (data.get("keys") or [])]
    return "all", []


async def disabled_site_keys() -> list[str]:
    """Sites the owner switched off (owner panel toggle)."""
    try:
        from autoanime import db as db_module
        raw = await db_module.db.get_setting(SETTING_DISABLED_SITES, "") or ""
    except Exception:  # noqa: BLE001
        return []
    return _parse_list(raw)


async def set_disabled_site_keys(keys: list[str]) -> None:
    try:
        from autoanime import db as db_module
        await db_module.db.set_setting(SETTING_DISABLED_SITES, json.dumps(sorted(set(keys))))
    except Exception as exc:  # noqa: BLE001
        log.warning("could not persist disabled sites: %s", exc)


async def user_selection(user_id: int | None) -> tuple[str, list[str]]:
    """The user's own selection: (mode, keys)."""
    if user_id is None:
        return "all", []
    try:
        from autoanime import db as db_module
        raw = await db_module.db.get_user_setting(user_id, USER_SETTING_SITES, "") or ""
    except Exception:  # noqa: BLE001
        raw = ""
    return _parse_selection(raw)


def _searchable_universe() -> list[str]:
    """The ONE canonical site universe (adult policy applied exactly here)."""
    from anime_sources import arena_sites
    adult = bool(getattr(config, "ANIME_ARENA_ADULT", False) or config.ANIME_ADULT_SOURCES)
    return [s.key for s in arena_sites.all_sites(adult=adult)]


async def resolve_site_selection(user_id: int | None) -> tuple[list[str], int, int]:
    """The ONE canonical selection — every counter and UI surface reads this.

    Returns ``(site_keys, searchable_total, effective_count)`` where
    ``site_keys`` are the arena keys this user's next search will query.
    In order: the user's own selection → the ``ANIME_SITES`` env pin →
    the owner's disabled list → the adult-policy universe.  Stale keys
    (sites removed from the catalogue, adult sites with the policy off)
    are pruned here, so neither stale DB settings nor crafted callbacks
    can ever select a site outside the universe.
    """
    universe = _searchable_universe()
    universe_set = set(universe)
    mode, stored = await user_selection(user_id)
    disabled = set(await disabled_site_keys())
    allowed = set(config.ANIME_SITES) if config.ANIME_SITES else None

    if mode == "none":
        return [], len(universe), 0
    keys = list(universe) if mode == "all" else list(stored)
    if allowed is not None:
        keys = [k for k in keys if k in allowed]
    if disabled:
        keys = [k for k in keys if k not in disabled]
    keys = [k for k in keys if k in universe_set]
    seen: set[str] = set()
    ordered = []
    for k in keys:
        if k not in seen:
            seen.add(k)
            ordered.append(k)
    return ordered, len(universe), len(ordered)


async def user_site_keys(user_id: int | None) -> list[str]:
    """Effective site keys for this user (see ``resolve_site_selection``)."""
    keys, _total, _effective = await resolve_site_selection(user_id)
    return keys


async def effective_site_count(user_id: int | None) -> int:
    """How many catalogue sites this user's next search really covers.

    Cannot diverge from ``user_site_keys`` — both delegate to
    ``resolve_site_selection``.
    """
    _keys, _total, effective = await resolve_site_selection(user_id)
    return effective


async def set_user_site_selection(user_id: int, mode: str, keys: list[str] | None = None) -> None:
    """Persist a user's site selection (mode: all | none | custom)."""
    if mode not in ("all", "none", "custom"):
        mode = "custom"
    payload = {"mode": mode, "keys": sorted(set(keys or []))}
    try:
        from autoanime import db as db_module
        await db_module.db.set_user_setting(user_id, USER_SETTING_SITES, json.dumps(payload))
    except Exception as exc:  # noqa: BLE001
        log.warning("could not persist site selection: %s", exc)


async def set_user_site_keys(user_id: int, keys: list[str]) -> None:
    """Persist a user's site selection as an explicit key list."""
    await set_user_site_selection(user_id, "custom", keys)


async def toggle_user_site(user_id: int, key: str) -> list[str]:
    """Flip one site in the user's selection; returns the new selection."""
    from anime_sources import arena_sites

    mode, stored = await user_selection(user_id)
    if mode == "all":
        current = list(arena_sites.SITES)
    elif mode == "none":
        current = []
    else:
        current = list(stored)
    if key in current:
        current = [k for k in current if k != key]
    else:
        current = sorted(set(current) | {key})
    await set_user_site_selection(user_id, "custom", current)
    return current


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------
async def _arena_search(query: str, site_keys: list[str] | None = None) -> list[dict]:
    """Search the vendored site catalogue."""
    from anime_sources.arena import ArenaSource

    provider = ArenaSource()
    rows = await provider.rows_async(query, keys=site_keys)
    out = []
    for row in rows:
        out.append({
            "title": row["title"],
            "id": normalize_id(ARENA_PROVIDER, row["id"]),
            "type": row.get("source") or row["site_key"],
            "source_name": row.get("source") or row["site_key"],
            "site_key": row.get("site_key") or "",
            "cover": row.get("cover") or "",
            "provider": ARENA_PROVIDER,
        })
    return out


# ---------------------------------------------------------------------------
# Shared search-result cache + per-provider search stats
# (implementation lives in autoanime/services/searchcache.py and is
# shared with the manga search; names are re-exported for callers/tests)
from autoanime.services import searchcache as _searchcache

_CACHE = _searchcache._CACHE          # same object — tests may clear it
_now = _searchcache._now              # tests patch searchcache._now
_cache_key = _searchcache.cache_key
_cache_get = _searchcache.cache_get
_cache_put = _searchcache.cache_put
search_stats = _searchcache.search_stats
reset_search_stats = _searchcache.reset_search_stats
search_stats_line = _searchcache.search_stats_line


# ---------------------------------------------------------------------------
# Circuit breaker + adaptive per-provider timeout
# ---------------------------------------------------------------------------
_BREAKER: dict[str, dict] = {}
_BREAKER_THRESHOLD = 2
_BREAKER_COOLDOWN = 60.0


def reset_breakers() -> None:
    _BREAKER.clear()


def breaker_open(provider_id: str) -> bool:
    st = _BREAKER.get(provider_id)
    if not st or not st.get("down_until"):
        return False
    if _searchcache._now() >= st["down_until"]:
        st["down_until"] = 0.0
        st["fails"] = 0
        return False
    return True


def _note_provider_result(provider_id: str, ok: bool) -> None:
    if provider_id == ARENA_PROVIDER:
        return
    st = _BREAKER.setdefault(provider_id, {"fails": 0, "down_until": 0.0})
    if ok:
        st["fails"] = 0
        st["down_until"] = 0.0
    else:
        st["fails"] = int(st.get("fails", 0)) + 1
        if st["fails"] >= _BREAKER_THRESHOLD:
            st["down_until"] = _searchcache._now() + _BREAKER_COOLDOWN


def _provider_timeout(provider_id: str) -> float:
    """Adaptive timeout: shrink for fast providers, grow a little for slow ones."""
    base = float(config.ANIME_SEARCH_TIMEOUT)
    row = _searchcache.search_stats().get(provider_id)
    if not row or not row.get("last_ms"):
        return base
    last_s = row["last_ms"] / 1000.0
    if last_s <= 1.0:
        return max(2.0, base * 0.75)
    if last_s >= base * 0.8:
        return min(base * 1.5, base + 4.0)
    return base


async def _fetch_provider(provider_id: str, query: str,
                          site_keys: list[str] | None = None) -> tuple[list[dict], bool]:
    """Raw provider fetch -> (rows, ok).  ok=False on timeout/failure —
    those outcomes are never cached."""
    if provider_id == ARENA_PROVIDER:
        try:
            rows = await asyncio.wait_for(
                _arena_search(query, site_keys),
                timeout=max(config.ANIME_SEARCH_TIMEOUT,
                            config.ANIME_SEARCH_DEADLINE + 15),
            )
            return rows, True
        except asyncio.TimeoutError:
            log.info("arena search timeout")
            return [], False
        except Exception as exc:  # noqa: BLE001
            log.info("arena search failed: %s", exc)
            return [], False
    try:
        rows = await asyncio.wait_for(
            asyncio.to_thread(search_provider, provider_id, query),
            timeout=_provider_timeout(provider_id),
        )
        return rows, True
    except asyncio.TimeoutError:
        log.info("anime search timeout on %s", provider_id)
        return [], False
    except Exception as exc:  # noqa: BLE001
        log.info("anime search failed on %s: %s", provider_id, exc)
        return [], False


async def _search_one(provider_id: str, query: str,
                      site_keys: list[str] | None = None) -> list[dict]:
    """One provider search: cache-aware wrapper around
    :func:`_fetch_provider`."""
    sc = _searchcache
    key = sc.cache_key(provider_id, query, site_keys)
    cached = sc.cache_get(key)
    if cached is not None:
        sc.note_stats(provider_id, cache_hit=True)
        return cached
    if breaker_open(provider_id):
        sc.note_stats(provider_id, hits=0, ok=False, ms=0.0)
        return []
    started = sc._now()
    rows, ok = await _fetch_provider(provider_id, query, site_keys)
    if ok:
        sc.cache_put(key, rows)
    _note_provider_result(provider_id, ok)
    sc.note_stats(provider_id, hits=len(rows), ok=ok, ms=sc._now() - started)
    return rows


def _title_key(text: str) -> str:
    """Normalisation key so the same anime found on many sites groups together."""
    value = " ".join(str(text or "").lower().split())
    value = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", value)   # (Dub), [1080p], (2023)
    value = re.sub(r"\b(19|20)\d{2}\b", " ", value)        # bare years
    value = re.sub(r"[^a-z0-9]+", " ", value)
    skip = {"dub", "sub", "subbed", "dubbed", "raw", "remux",
            "uncensored", "censored", "hd", "fhd"}
    return " ".join(t for t in value.split() if t not in skip).strip()


def _match_score(query_key: str, title_key: str) -> float:
    if not query_key or not title_key:
        return 0.0
    if title_key == query_key:
        return 1.0
    if title_key.startswith(query_key):
        return 0.85
    if query_key in title_key:
        return 0.65
    q_words, k_words = set(query_key.split()), set(title_key.split())
    if not q_words:
        return 0.0
    return len(q_words & k_words) / len(q_words | k_words)


async def search_anime(query: str, source: str = "all", limit: int | None = None,
                       site_keys: list[str] | None = None, *,
                       progress_cb=None) -> list[dict]:
    """Search one or all providers. Returns [{title, id, provider, type}].

    ``progress_cb(provider_id, count)`` fires exactly once per provider
    as it answers (count = raw hits, 0 = no results / failed) so the UI
    can show a live per-source board. Callback failures are swallowed —
    they must never break a search.
    Public ids are ``<provider>:<source-id>`` — the provider namespace
    appears exactly once, no matter how the provider reported its own id.
    """
    query = str(query or "").strip()
    if not query:
        return []
    limit = limit or config.MAX_RESULTS
    # ``source`` may be one provider id, a comma-separated list of ids, or
    # "all" (fan out over every registered provider + the arena catalogue).
    all_providers = [s for s, _ in available_anime_sources()]
    if source and source != "all":
        wanted = [part.strip() for part in str(source).split(",") if part.strip()]
        providers = [pid for pid in wanted if pid in all_providers] or [source]
    else:
        providers = all_providers

    async def tracked(pid: str):
        # site_keys are ARENA keys — legacy providers are searched unfiltered.
        # Every provider is bounded by the shared search deadline (+2s slack)
        # so one slow site can never hold the whole fan-out.
        budget = max(5.0, float(config.ANIME_SEARCH_DEADLINE) + 6.0)
        try:
            res = await asyncio.wait_for(
                _search_one(pid, query, site_keys if pid == ARENA_PROVIDER else None),
                timeout=budget,
            )
        except asyncio.TimeoutError:
            res = []
        if progress_cb is not None:
            try:
                progress_cb(pid, len(res or []), res or [])
            except Exception:  # noqa: BLE001
                pass
        return res

    tracked_tasks = [tracked(pid) for pid in providers]
    chunks = await asyncio.gather(*tracked_tasks, return_exceptions=True)

    results, seen = [], set()
    for pid, chunk in zip(providers, chunks):
        if isinstance(chunk, Exception):
            continue
        for r in chunk or []:
            raw_id = str(r.get("id") or "")
            if not raw_id:
                continue
            public_id = normalize_id(pid, raw_id)
            key = (r.get("provider", pid), public_id)
            if key in seen:
                continue
            seen.add(key)
            results.append({
                "title": r.get("title") or "Unknown",
                "id": public_id,
                "provider": pid,
                "type": r.get("type") or pid,
                "source_name": r.get("source_name") or "",
                "site_key": r.get("site_key") or "",
                "cover": r.get("cover") or "",
            })

    # Cross-source grouping: the same show usually appears on many sites.
    # Keep every hit (each site is a separate playable source) but attach the
    # group's source list so the UI can show badges / "also on N sites".
    groups: dict[str, list[dict]] = {}
    for row in results:
        groups.setdefault(_title_key(row["title"]), []).append(row)
    for key, members in groups.items():
        if len(members) < 2:
            for row in members:
                row.setdefault("sources", [{
                    "provider": row["provider"],
                    "source_name": row.get("source_name") or provider_display(row["provider"]),
                    "id": row["id"],
                }])
                row["source_count"] = 1
            continue
        seen_src: set[tuple[str, str]] = set()
        src_list = []
        for row in members:
            src_key = (row["provider"], row.get("source_name") or "")
            if src_key in seen_src:
                continue
            seen_src.add(src_key)
            src_list.append({
                "provider": row["provider"],
                "source_name": row.get("source_name") or provider_display(row["provider"]),
                "id": row["id"],
            })
        for row in members:
            row["sources"] = list(src_list)
            row["source_count"] = len(src_list)

    # Best match first — the arena catalogue contributes many near-duplicates
    # and the legacy providers a handful, so ordering by relevance keeps the
    # first page useful instead of "whatever answered first".
    query_key = _title_key(query)
    ranked = sorted(
        enumerate(results),
        key=lambda pair: (-_match_score(query_key, _title_key(pair[1]["title"])), pair[0]),
    )
    return [row for _, row in ranked][:limit]


# ---------------------------------------------------------------------------
# Health persistence (the catalogue remembers which sites answered)
# ---------------------------------------------------------------------------
async def load_health() -> int:
    """Restore the arena catalogue's health state after a restart."""
    try:
        from anime_sources import arena_sites
        from autoanime import db as db_module
        raw = await db_module.db.get_setting(SETTING_HEALTH, "") or ""
        data = json.loads(raw) if raw else {}
        arena_sites.import_health(data if isinstance(data, dict) else {})
        return len(data) if isinstance(data, dict) else 0
    except Exception as exc:  # noqa: BLE001
        log.info("arena health restore failed: %s", exc)
        return 0


async def save_health() -> None:
    """Persist the arena catalogue's health state."""
    try:
        from anime_sources import arena_sites
        from autoanime import db as db_module
        await db_module.db.set_setting(SETTING_HEALTH,
                                       json.dumps(arena_sites.export_health()))
    except Exception as exc:  # noqa: BLE001
        log.info("arena health save failed: %s", exc)


async def get_episodes(provider_id: str, anime_id: str) -> list[dict]:
    """List episodes for one provider anime -> [{number, url, title}]."""
    raw_id = strip_provider_prefix(provider_id, anime_id)

    def work():
        provider = get_provider(provider_id)
        eps = provider.episodes(raw_id)
        return [
            {"number": str(e.number), "url": e.url, "title": e.title or f"Episode {e.number}"}
            for e in eps
        ]

    eps = None
    last_exc: Exception | None = None
    for attempt in (1, 2):
        try:
            eps = await asyncio.wait_for(asyncio.to_thread(work), timeout=45)
            last_exc = None
            break
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt == 1:
                log.info("episode list retry %s/%s: %s", provider_id, raw_id, exc)
                await asyncio.sleep(0.5)
    if last_exc is not None or eps is None:
        log.warning("episode list failed %s/%s: %s", provider_id, raw_id, last_exc)
        return []
    try:
        eps.sort(key=lambda e: float(e["number"]))
    except ValueError:
        pass
    return eps
