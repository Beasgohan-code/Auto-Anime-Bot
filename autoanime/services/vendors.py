"""Vendor registry — every content source the bot can pull from.

Four families, all reachable from one panel:

  anime   in-process resolvers (``anime_sources``) that resolve an episode
          down to a direct stream URL (hianime, allanime, animegg, aniwave…)
  manhua  chapter scrapers (``sources/scrapers``) that hand back page images
  video   vendors vendored from Beasgohan-code/Manhua-Bot (``sources/video``):
          sites with searchable episodes and a playable page URL
  tube    adult video-tube sites (``tube_sources``)

The registry is read-only metadata — it powers the ``/vendors`` panel and the
owner overview, it never resolves anything itself.
"""

from __future__ import annotations

import logging

import config

log = logging.getLogger("autoanime.vendors")

KIND_LABELS = {
    "anime": "🎬 Anime",
    "anime_site": "🏙️ Anime sites",
    "manhua": "📚 Manhua",
    "video": "🎞️ Video",
    "tube": "🔞 Tube",
}


def _anime_rows() -> list[dict]:
    from autoanime.services.anime_search import available_anime_sources

    rows = []
    for sid, name in available_anime_sources():
        rows.append({
            "kind": "anime", "id": sid, "name": name, "url": "",
            "note": "in-process resolver",
        })
    return rows


def _anime_site_rows(include_adult: bool) -> list[dict]:
    """The vendored arena catalogue — one row per anime site."""
    from autoanime.services.anime_search import arena_site_rows

    rows = []
    for site in arena_site_rows(include_adult=include_adult):
        rows.append({
            "kind": "anime_site", "id": site["id"], "name": site["label"], "url": "",
            "note": "adult" if site.get("adult") else "site",
        })
    return rows


def _manhua_rows(include_adult: bool) -> list[dict]:
    from autoanime.services import manga as manga_service

    rows = []
    for entry in manga_service.list_manga_sources(include_adult=include_adult):
        rows.append({
            "kind": "manhua", "id": entry["id"], "name": entry["name"], "url": "",
            "note": "adult" if entry["adult"] else "",
        })
    return rows


def _video_rows(include_adult: bool) -> list[dict]:
    try:
        from sources.video import video_vendors
    except Exception as exc:  # noqa: BLE001
        log.warning("video vendors unavailable: %s", exc)
        return []
    rows = []
    for entry in video_vendors(include_adult=include_adult):
        rows.append({
            "kind": "video", "id": entry["id"], "name": entry["name"],
            "url": entry["url"], "note": "video vendor",
        })
    return rows


def _tube_rows() -> list[dict]:
    from autoanime.services import tube as tube_service

    if not config.TUBE_ENABLED:
        return []
    rows = []
    for entry in tube_service.list_tube_sources():
        rows.append({
            "kind": "tube", "id": entry.get("id", ""), "name": entry.get("name", ""),
            "url": entry.get("url", ""), "note": "yt-dlp",
        })
    return rows


def vendor_rows(include_adult: bool | None = None) -> list[dict]:
    """Every registered vendor as a row: {kind, id, name, url, note}."""
    if include_adult is None:
        include_adult = config.MANGA_ADULT_SOURCES
    rows: list[dict] = []
    for getter in (_anime_rows, lambda: _anime_site_rows(include_adult),
                   lambda: _manhua_rows(include_adult),
                   lambda: _video_rows(include_adult), _tube_rows):
        try:
            rows.extend(getter())
        except Exception as exc:  # noqa: BLE001
            log.warning("vendor list failed: %s", exc)
    return rows


def vendor_counts(include_adult: bool | None = None) -> dict[str, int]:
    """How many vendors of each kind are registered."""
    counts = {"anime": 0, "anime_site": 0, "manhua": 0, "video": 0, "tube": 0}
    for row in vendor_rows(include_adult=include_adult):
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
    return counts


def vendor_summary(include_adult: bool | None = None) -> str:
    """One-line summary used in the owner panel and /stats."""
    counts = vendor_counts(include_adult=include_adult)
    return " · ".join(f"{KIND_LABELS.get(k, k)} {v}" for k, v in counts.items() if v)
