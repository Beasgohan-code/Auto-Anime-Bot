"""Upstream video vendors — search → series → episode → yt-dlp.

The vendors themselves live in ``sources/video/`` (vendored from
an upstream reference — see ``LICENSES/NOTICE``).  They only have to answer three questions:

    search(query)     -> [{id, title, url, cover, src, adult}]
    get_series(sid)   -> {id, title, url, cover, episodes: [...]}
    get_episode(url)  -> {title, page_url, stream_url|None, headers}

Stream extraction is delegated to yt-dlp through the tube service, so a new
vendor is a small HTML parser instead of a bespoke player-decryption
routine.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import config
from sources.video import VIDEO_SOURCES, VideoScraper, video_vendors

log = logging.getLogger("autoanime.video")

_REGISTRY: dict[str, dict] | None = None


def _registry() -> dict[str, dict]:
    """The video vendors, keyed by their source id."""
    global _REGISTRY
    if _REGISTRY is not None:
        return _REGISTRY
    reg: dict[str, dict] = {}
    for cls in VIDEO_SOURCES:
        sf = (getattr(cls, "sf", "") or cls.__name__).lower()
        reg[sf] = {
            "id": sf,
            "name": getattr(cls, "name", cls.__name__),
            "cls": cls,
            "instance": None,
            "adult": bool(getattr(cls, "adult", False)),
        }
    _REGISTRY = reg
    return reg


def list_video_sources(include_adult: bool | None = None) -> list[dict]:
    """Every registered video vendor."""
    if include_adult is None:
        include_adult = bool(getattr(config, "VIDEO_ADULT_SOURCES", True))
    return [
        {"id": e["id"], "name": e["name"], "adult": e["adult"]}
        for e in _registry().values()
        if include_adult or not e["adult"]
    ]


def source_name(source_id: str) -> str:
    entry = _registry().get(source_id)
    return entry["name"] if entry else source_id


def get_vendor(source_id: str) -> VideoScraper:
    """The (cached) scraper instance of one vendor."""
    entry = _registry().get(source_id)
    if not entry:
        raise KeyError(f"unknown video source: {source_id}")
    if entry["instance"] is None:
        entry["instance"] = entry["cls"]()
    return entry["instance"]


def vendor_rows(include_adult: bool | None = None) -> list[dict]:
    """Vendor metadata for the /vendors panel."""
    if include_adult is None:
        include_adult = bool(getattr(config, "VIDEO_ADULT_SOURCES", True))
    return video_vendors(include_adult=include_adult)


async def search_video(query: str, sources: list[str] | None = None,
                       include_adult: bool | None = None, limit: int = 30) -> list[dict]:
    """Search every (or the given) video vendor; returns flat results."""
    query = str(query or "").strip()
    if not query:
        return []
    if include_adult is None:
        include_adult = bool(getattr(config, "VIDEO_ADULT_SOURCES", True))
    ids = [s["id"] for s in list_video_sources(include_adult=include_adult)]
    if sources:
        ids = [s for s in ids if s in sources]
    sem = asyncio.Semaphore(8)

    async def guarded(sid: str) -> list[dict]:
        async with sem:
            vendor = get_vendor(sid)
            try:
                found = await asyncio.wait_for(
                    vendor.search(query), timeout=config.MANGA_SEARCH_TIMEOUT)
            except Exception as exc:  # noqa: BLE001
                log.debug("video search %s failed: %s", sid, exc)
                return []
            out = []
            for item in found or []:
                if not isinstance(item, dict):
                    continue
                url = item.get("url") or ""
                if not url:
                    continue
                out.append({
                    "source": sid,
                    "source_name": source_name(sid),
                    "id": item.get("id") or url.rstrip("/").split("/")[-1],
                    "title": str(item.get("title") or "Unknown").strip(),
                    "url": url,
                    "cover": item.get("cover") or "",
                    "adult": bool(item.get("adult") or _registry()[sid]["adult"]),
                })
            return out

    chunks = await asyncio.gather(*(guarded(sid) for sid in ids), return_exceptions=True)
    results, seen = [], set()
    for chunk in chunks:
        if isinstance(chunk, Exception):
            continue
        for row in chunk:
            key = (row["source"], row["url"])
            if key in seen:
                continue
            seen.add(key)
            results.append(row)
            if len(results) >= limit:
                return results
    return results


async def resolve_series(source_id: str, sid: str) -> dict | None:
    """One series with its episode list."""
    vendor = get_vendor(source_id)
    try:
        data = await asyncio.wait_for(vendor.get_series(sid), timeout=60)
    except Exception as exc:  # noqa: BLE001
        log.info("video get_series failed %s: %s", source_id, exc)
        return None
    if not data:
        return None
    episodes = []
    for ep in data.get("episodes") or []:
        if not isinstance(ep, dict):
            continue
        url = ep.get("url") or ""
        if not url:
            continue
        episodes.append({
            "title": str(ep.get("title") or "Episode"),
            "url": url,
            "num": str(ep.get("num") or ""),
        })
    return {
        "id": data.get("id") or sid,
        "title": data.get("title") or "Unknown",
        "url": data.get("url") or "",
        "cover": data.get("cover") or "",
        "episodes": episodes,
        "source": source_id,
    }


async def resolve_episode(source_id: str, url: str) -> dict | None:
    """One episode: the page URL and the headers yt-dlp needs."""
    vendor = get_vendor(source_id)
    try:
        data = await asyncio.wait_for(vendor.get_episode(url), timeout=60)
    except Exception as exc:  # noqa: BLE001
        log.info("video get_episode failed %s: %s", source_id, exc)
        return None
    if not data:
        return None
    return {
        "title": data.get("title") or "",
        "page_url": data.get("page_url") or url,
        "stream_url": data.get("stream_url"),
        "headers": data.get("headers") or {},
    }


def download_video(url: str, workdir, progress_q=None, *, headers: dict | None = None,
                   title: str = "", job_id: str | None = None) -> dict:
    """Download a video page with yt-dlp (reuses the tube pipeline).

    Returns {"ok": bool, "file": path, "engine": str, "error": str}.
    """
    from autoanime.services import tube as tube_service
    from tube_sources import ResolvedStream

    page_url = url if str(url).startswith("http") else url
    resolved = ResolvedStream(
        title=title or "video",
        stream_url=page_url,
        page_url=page_url,
        source="video",
        ext="mp4",
        headers=dict(headers or {}),
        kind="ytdlp",
    )
    return tube_service.download_tube(page_url, workdir, progress_q, resolved=resolved,
                                      job_id=job_id)


def find_video(workdir: Path) -> str | None:
    """The largest video file in a work directory."""
    from autoanime.services.tube import VIDEO_EXTS

    files = [p for p in Path(workdir).rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
    if not files:
        return None
    files.sort(key=lambda p: p.stat().st_size, reverse=True)
    return str(files[0])


__all__ = [
    "download_video", "find_video", "get_vendor", "list_video_sources",
    "resolve_episode", "resolve_series", "search_video", "source_name", "vendor_rows",
]
