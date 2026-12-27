# ============================================================================
#  AnimeDL — Arena site adapter
#  --------------------------------------------------------------------------
#  The Manhua-Bot "arena" branch ships a catalogue of 146 anime sites (96 SFW
#  + 50 adult) with per-site search / series / stream adapters, health
#  tracking and parallel search.  Those modules live in this package as
#  ``anime_sources.arena_sites`` (catalogue) and ``anime_sources.arena_extractors``
#  (embed-player extraction).
#
#  This module is the bridge: it exposes that catalogue through the local
#  ``BaseProvider`` contract so the Telegram layer, the job pipeline and the
#  downloader can treat every arena site exactly like the legacy in-process
#  providers (hianime, allanime, animegg …).
#
#  Episode URLs are self-describing so a queued job survives a restart:
#
#      arena://<site-key>/<episode-number>/<base64url-json>
#
#  where the payload carries the episode page URL, the site hash (some
#  adapters need it), the series title and the site display name.
# ============================================================================

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import threading
from urllib.parse import urljoin, urlsplit

from anime_sources.base import (
    BaseProvider, Episode, ResolvedEpisode, SearchResult, SourceError,
)

log = logging.getLogger(__name__)

SCHEME = "arena://"
PROVIDER_ID = "arena"
PROVIDER_NAME = "Anime Sites"

# Search deadline for the whole catalogue fan-out (seconds).
def _deadline() -> float:
    try:
        import config
        return float(config.ANIME_SEARCH_DEADLINE)
    except Exception:  # noqa: BLE001
        return 12.0

_MEDIA_EXTS = (".m3u8", ".mp4", ".webm", ".mkv", ".mov", ".flv")
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
_QUALITY_IN_URL = re.compile(r"(?:^|[/_\-.])(\d{3,4})p(?:[/_\-.]|$)")
_QUALITY_PLAIN = re.compile(r"(?:^|[/_\-.])(\d{3,4})(?:[/_\-.]|$)")


# ---------------------------------------------------------------------------
# Episode-URL codec
# ---------------------------------------------------------------------------
def _b64e(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def _b64d(text: str) -> str:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad).decode("utf-8", "replace")


def build_episode_url(site_key: str, ep_num: str, ep_url: str, hash_: str = "",
                       title: str = "", site_name: str = "") -> str:
    """Encode one episode into a self-describing ``arena://`` URL."""
    payload = json.dumps(
        {"u": ep_url or "", "h": hash_ or "", "t": title or "", "s": site_name or ""},
        separators=(",", ":"), ensure_ascii=False,
    )
    return f"{SCHEME}{site_key}/{ep_num}/{_b64e(payload)}"


def parse_episode_url(url: str) -> dict:
    """Decode an ``arena://`` URL -> {site, ep, url, hash, title, site_name}."""
    text = str(url or "")
    if not text.startswith(SCHEME):
        raise SourceError(f"Arena: not an arena episode URL: {text[:60]}")
    parts = text[len(SCHEME):].split("/", 2)
    if len(parts) < 3 or not parts[0] or not parts[1]:
        raise SourceError(f"Arena: malformed episode URL: {text[:60]}")
    site_key, ep_num, blob = parts
    try:
        data = json.loads(_b64d(blob))
    except Exception as exc:  # noqa: BLE001
        raise SourceError(f"Arena: unreadable episode payload ({exc})") from exc
    if not isinstance(data, dict):
        raise SourceError("Arena: episode payload is not an object")
    return {
        "site": site_key,
        "ep": ep_num,
        "url": str(data.get("u") or ""),
        "hash": str(data.get("h") or ""),
        "title": str(data.get("t") or ""),
        "site_name": str(data.get("s") or ""),
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _run_sync(coro):
    """Run a coroutine from synchronous code.

    The provider contract is synchronous (the downloader runs in a worker
    thread), but the arena catalogue is async.  When no loop is running we
    simply drive one; when we are already inside a loop (a caller that used
    the async API by mistake) the coroutine is handed to a helper thread so
    the caller never dead-locks on a nested ``run_until_complete``.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    box: dict = {}

    def _runner() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001
            box["error"] = exc

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _is_media(url: str) -> bool:
    path = urlsplit(url or "").path.lower()
    return path.endswith(_MEDIA_EXTS)


def _quality_of(url: str) -> str:
    """Best-effort quality label for a media URL ("720", "1080", "auto")."""
    text = url or ""
    m = _QUALITY_IN_URL.search(text) or _QUALITY_PLAIN.search(text)
    if m:
        value = m.group(1)
        if value.isdigit() and 100 <= int(value) <= 4320:
            return value
    return "auto"


def _expand_m3u8(url: str, referer: str = "") -> list[tuple[str, str]]:
    """Read a master playlist and return its [(quality, variant-url)].

    Best effort: a host that needs a special Referer simply yields nothing
    and the caller keeps the master playlist as a single "auto" stream.
    """
    try:
        import requests

        headers = {"User-Agent": _UA}
        if referer:
            headers["Referer"] = referer
        resp = requests.get(url, headers=headers, timeout=(5, 12))
        if getattr(resp, "status_code", 0) != 200:
            return []
        lines = [ln.strip() for ln in resp.text.splitlines()]
        out: list[tuple[str, str]] = []
        for i, line in enumerate(lines):
            if not line.startswith("#EXT-X-STREAM-INF"):
                continue
            m = re.search(r"RESOLUTION=\d+x(\d+)", line)
            target = lines[i + 1] if i + 1 < len(lines) else ""
            if not m or not target or target.startswith("#"):
                continue
            out.append((m.group(1), urljoin(url, target)))
        return out
    except Exception as exc:  # noqa: BLE001
        log.debug("m3u8 expand failed for %s: %r", url[:80], exc)
        return []


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------
class ArenaSource(BaseProvider):
    """The 146-site arena catalogue behind the standard provider interface."""

    id = PROVIDER_ID
    name = PROVIDER_NAME

    def __init__(self, adult: bool | None = None, site_keys: list[str] | None = None):
        import config

        self.adult = config.ANIME_ADULT_SOURCES if adult is None else bool(adult)
        self.site_keys = list(site_keys) if site_keys else None

    # -- search ------------------------------------------------------------
    def search(self, query: str) -> list:
        return [
            SearchResult(id=row["id"], title=row["title"], provider=self.id,
                         type=row.get("source") or "")
            for row in self.rows(query)
        ]

    def rows(self, query: str) -> list[dict]:
        """Search the catalogue (sync wrapper around :meth:`rows_async`)."""
        return _run_sync(self.rows_async(query))

    async def rows_async(self, query: str, keys: list[str] | None = None) -> list[dict]:
        """Search every enabled site in parallel -> normalised rows."""
        from anime_sources import arena_sites

        wanted = keys if keys is not None else self.site_keys
        if wanted is not None and not wanted:
            # an explicit empty selection means "no sites", not "all sites"
            return []
        raw = await arena_sites.search_all(
            query, adult=self.adult, keys=wanted, deadline=_deadline(),
        )
        out: list[dict] = []
        seen: set[str] = set()
        for row in raw or []:
            if not isinstance(row, dict):
                continue
            rid = str(row.get("id") or "")
            title = str(row.get("title") or "").strip()
            if not rid or ":" not in rid or not title:
                continue
            if rid in seen:
                continue
            seen.add(rid)
            site_key = rid.split(":", 1)[0]
            out.append({
                "id": rid,
                "title": title,
                "source": str(row.get("source") or site_key),
                "site_key": site_key,
                "cover": str(row.get("cover") or ""),
                "url": str(row.get("url") or ""),
            })
        return out

    # -- episodes ----------------------------------------------------------
    def episodes(self, anime_id: str) -> list:
        return _run_sync(self.episodes_async(anime_id))

    async def episodes_async(self, anime_id: str) -> list:
        """List a series' episodes as ``arena://`` URLs."""
        from anime_sources import arena_sites

        sid = str(anime_id or "").strip()
        if not sid:
            raise SourceError("Arena: empty series id")
        info = await arena_sites.series_for(sid)
        if not info:
            raise SourceError(f"Arena: no series data for {sid}")
        site_key = sid.split(":", 1)[0] if ":" in sid else sid
        site = arena_sites.SITES.get(site_key)
        site_name = site.name if site else site_key
        title = str(info.get("title") or "").strip()
        episodes: list[Episode] = []
        for raw in info.get("episodes") or []:
            if not isinstance(raw, dict):
                continue
            num = str(raw.get("num") or "").strip()
            ep_url = str(raw.get("url") or "").strip()
            if not num or not ep_url:
                continue
            episodes.append(Episode(
                number=num,
                url=build_episode_url(site_key, num, ep_url,
                                      str(raw.get("hash") or ""), title, site_name),
                title=str(raw.get("title") or f"Episode {num}"),
                data_id=site_key,
            ))
        if not episodes:
            raise SourceError(f"Arena: {sid} lists no episodes")
        return episodes

    # -- resolve -----------------------------------------------------------
    def resolve(self, url: str, mode: str = "sub") -> ResolvedEpisode:
        return _run_sync(self.resolve_async(url, mode))

    async def resolve_async(self, url: str, mode: str = "sub") -> ResolvedEpisode:
        """Turn an ``arena://`` episode URL into direct stream URLs."""
        from anime_sources import arena_extractors, arena_sites

        info = parse_episode_url(url)
        site = arena_sites.SITES.get(info["site"])
        ep_url = info.get("url") or ""
        referer = ep_url

        found: list[str] = []
        if site is not None and getattr(site, "sources", None) is not None:
            try:
                found = await asyncio.to_thread(site.sources, ep_url, info.get("hash") or "")
            except Exception as exc:  # noqa: BLE001
                log.info("arena sources failed for %s: %r", info["site"], exc)
                found = []
        if not found and ep_url:
            # The site has no dedicated source adapter — scrape the episode
            # page for media URLs ourselves (same helper the catalogue uses).
            try:
                found = await asyncio.to_thread(_scrape_page, ep_url)
            except Exception as exc:  # noqa: BLE001
                log.info("arena page scrape failed for %s: %r", ep_url[:80], exc)
                found = []
        if not found:
            raise SourceError(f"Arena: no stream found for {info['site']} ep {info['ep']}")

        # Resolve embed players (MegaCloud / GogoPlay) into direct media.
        try:
            found = arena_extractors.deepen(found, referer)
        except Exception as exc:  # noqa: BLE001
            log.info("arena deepen failed for %s: %r", info["site"], exc)

        streams = self._streams(found, referer)
        if not streams:
            raise SourceError(f"Arena: {info['site']} ep {info['ep']} gave no playable stream")

        title = info.get("title") or ""
        if not title:
            title = (site.name if site else info["site"])
        return ResolvedEpisode(
            title=title,
            ep_num=info.get("ep") or "1",
            season="1",
            streams=streams,
            subtitles=[],
        )

    # -- stream shaping ----------------------------------------------------
    def _streams(self, urls: list[str], referer: str) -> list[dict]:
        """Turn harvested URLs into the downloader's stream dicts."""
        from anime_sources import arena_extractors

        streams: list[dict] = []
        seen: set[str] = set()

        def _add(quality: str, url: str) -> None:
            if not url or url in seen:
                return
            seen.add(url)
            streams.append({"quality": quality, "url": url, "audio": "sub", "headers": {}})

        media = [u for u in urls if isinstance(u, str) and u.startswith("http")]
        embeds = [u for u in media if not _is_media(u)]

        for url in media:
            if not _is_media(url):
                continue
            path = urlsplit(url).path.lower()
            if path.endswith(".m3u8"):
                variants = _expand_m3u8(url, referer)
                if variants:
                    for quality, variant in variants:
                        _add(quality, variant)
                    continue
            _add(_quality_of(url), url)

        # An embed we could not deepen may still resolve on its own.
        for url in embeds[:4]:
            try:
                for stream in arena_extractors.resolve_embed(url, referer):
                    if stream and _is_media(stream):
                        _add(_quality_of(stream), stream)
            except Exception:  # noqa: BLE001
                continue

        def _sort(stream: dict) -> tuple[int, int]:
            quality = str(stream.get("quality") or "auto")
            return (0 if quality.isdigit() else 1, -int(quality) if quality.isdigit() else 0)

        streams.sort(key=_sort)
        return streams


def _scrape_page(url: str) -> list[str]:
    """Harvest media/embed URLs from an episode page (catalogue helper)."""
    from anime_sources import arena_sites

    resp = arena_sites._get(url)  # noqa: SLF001 — vendored module helper
    if resp is None or getattr(resp, "status_code", 0) != 200:
        return []
    return arena_sites._streams_from_html(resp.text, url)  # noqa: SLF001


__all__ = [
    "ArenaSource", "PROVIDER_ID", "PROVIDER_NAME", "SCHEME",
    "build_episode_url", "parse_episode_url",
]
