# Upstream reference - video source registry
#
# Extracted from an upstream reference implementation (GPL-3.0, see LICENSES/NOTICE) —
# the upstream project
# this bot's manhua scrapers came from.  Kept as a separate package so the
# video vendors (anime + adult sites) are discoverable next to the manhua
# vendors in `sources/scrapers/`.
#
# A "video source" is any site that exposes searchable episodes with a
# playable page URL.  Stream extraction is delegated to the engine layer
# (autoanime/services/engines.py), so a source only has to answer:
#
#   search(query)      -> [ {id, title, url, cover, src, adult} ]
#   get_series(sid)    -> {id, title, url, cover, episodes: [...], adult}
#   get_episode(url)   -> {title, page_url, stream_url|None, headers}

from sources.video.base import VideoScraper

from sources.video.hentai import (
    HAnimeTVWebs,
    HentaiCityWebs,
    HentaiOceanWebs,
    HentaiShWebs,
    HentaverseWebs,
    MyHentaiMovieWebs,
    OnlyHentaiStuffWebs,
    WatchHentaiWebs,
    HStreamWebs,
    OppaiStreamWebs,
)

from sources.video.anime import (
    AllAnimeWebs,
    GogoAnimeWebs,
    AnimePaheWebs,
    AnimeKaiWebs,
)

# Order matters only for display.
VIDEO_SOURCES = [
    # Normal anime
    AllAnimeWebs,
    AnimePaheWebs,
    GogoAnimeWebs,
    AnimeKaiWebs,
    # Adult (hidden unless /adult on)
    HAnimeTVWebs,
    HentaiCityWebs,
    HentaiOceanWebs,
    HentaiShWebs,
    HentaverseWebs,
    MyHentaiMovieWebs,
    OnlyHentaiStuffWebs,
    WatchHentaiWebs,
    HStreamWebs,
    OppaiStreamWebs,
]


def video_vendors(include_adult: bool = False) -> list[dict]:
    """Vendor rows for the /vendors panel.

    Returns [{id, name, url, kind, adult}] — one row per registered video
    vendor.  `kind` is "anime" or "adult".
    """
    rows = []
    for cls in VIDEO_SOURCES:
        adult = bool(getattr(cls, "adult", False))
        if adult and not include_adult:
            continue
        # the base URL lives on the instance (each vendor points somewhere
        # different), so build one — the HTTP session is shared, not per call
        try:
            url = getattr(cls(), "url", "") or ""
        except Exception:  # noqa: BLE001
            url = ""
        rows.append({
            "id": (getattr(cls, "sf", "") or cls.__name__).lower(),
            "name": getattr(cls, "name", cls.__name__),
            "url": url,
            "kind": "adult" if adult else "anime",
            "adult": adult,
        })
    return rows


__all__ = ["VideoScraper", "VIDEO_SOURCES", "video_vendors"] + [c.__name__ for c in VIDEO_SOURCES]
