"""Dedicated anime providers backed by verified arena sites and tube scrapers.

The arena catalogue exposes many sites behind one provider.  Healthy sites
that pass the full search -> episodes -> resolve path are also exposed as
standalone providers (direct source selection, per-source badges), and the
adult tube scrapers double as video providers through a thin adapter.
"""

from __future__ import annotations

from anime_sources.arena import ArenaSource
from anime_sources.base import BaseProvider, Episode, ResolvedEpisode, SearchResult, Stream


class _ArenaSiteProvider(ArenaSource):
    """One arena catalogue site exposed as a standalone provider."""

    site_key: str = ""
    id: str = ""
    name: str = ""
    adult: bool = False

    def __init__(self):
        super().__init__(adult=self.adult, site_keys=[self.site_key])


class AnimeHeavenProvider(_ArenaSiteProvider):
    site_key = "aheaven"
    id = "animeheaven"
    name = "AnimeHeaven"


class HStream2Provider(_ArenaSiteProvider):
    site_key = "hstream2"
    id = "hstream2"
    name = "HStream"
    adult = True


class H4FreeProvider(_ArenaSiteProvider):
    site_key = "h4free"
    id = "h4free"
    name = "Hentai4Free"
    adult = True


class HVerseProvider(_ArenaSiteProvider):
    site_key = "hverse"
    id = "hverse"
    name = "HentaiVerse"
    adult = True


class HMamaTvProvider(_ArenaSiteProvider):
    site_key = "hmamatv"
    id = "hmamatv"
    name = "HentaiMama TV"
    adult = True


class HGasm2Provider(_ArenaSiteProvider):
    site_key = "hgasm2"
    id = "hgasm2"
    name = "HentaiGasm 2"
    adult = True


class TubeBackedProvider(BaseProvider):
    """Expose a live tube scraper through the anime provider interface."""

    tube_id: str = ""
    id: str = ""
    name: str = ""
    adult: bool = True

    def _source(self):
        from tube_sources import get_tube_source
        return get_tube_source(self.tube_id)

    def search(self, query: str) -> list:
        rows = self._source().search(query, limit=12)
        return [SearchResult(id=r.url, title=r.title, provider=self.id,
                             type="Video") for r in rows]

    def episodes(self, anime_id: str) -> list:
        title = str(anime_id).rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
        return [Episode(number="1", url=str(anime_id), title=title or self.name)]

    def resolve(self, url: str) -> ResolvedEpisode:
        res = self._source().resolve(str(url))
        headers = dict(getattr(res, "headers", {}) or {})
        quality = "auto"
        if getattr(res, "ext", "") == "m3u8":
            quality = "auto"
        return ResolvedEpisode(
            title=getattr(res, "title", "") or self.name,
            ep_num="1",
            streams=[Stream(url=res.stream_url, quality=quality, audio="sub",
                            headers=headers)],
        )


class Hanime1Provider(TubeBackedProvider):
    tube_id = "hanime1"
    id = "hanime1"
    name = "Hanime1"


class HentaiWorldProvider(TubeBackedProvider):
    tube_id = "hentaiworld"
    id = "hentaiworld"
    name = "HentaiWorld"


class HentaiBrosProvider(TubeBackedProvider):
    tube_id = "hentaibros"
    id = "hentaibros"
    name = "HentaiBros"


class HentaiSeaProvider(TubeBackedProvider):
    tube_id = "hentaisea"
    id = "hentaisea"
    name = "HentaiSea"


class HentaiMoonProvider(TubeBackedProvider):
    tube_id = "hentaimoon"
    id = "hentaimoon"
    name = "HentaiMoon"


class HentaiMamaProvider(TubeBackedProvider):
    tube_id = "hentaimama"
    id = "hentaimama"
    name = "HentaiMama"


SITE_PROVIDERS = {
    cls.id: cls for cls in (
        AnimeHeavenProvider, HStream2Provider, H4FreeProvider, HVerseProvider,
        HMamaTvProvider, HGasm2Provider,
        Hanime1Provider, HentaiWorldProvider, HentaiBrosProvider,
        HentaiSeaProvider, HentaiMoonProvider, HentaiMamaProvider,
    )
}
